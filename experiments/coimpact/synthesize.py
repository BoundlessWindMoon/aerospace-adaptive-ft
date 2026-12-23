"""Synthesize independent checksum predictions from dense FP64 store expressions.

IR inputs are Access.cpp --expressions records. No kernel names, dimensions
or source-code templates are needed here. Snapshot slots are entry values.
"""

from dataclasses import dataclass
from itertools import product
import re

from infer import Unsupported, choose, dependence, isl, parse, task


def require(pred, reason):
    if not pred:
        raise Unsupported(reason)


@dataclass(frozen=True)
class Term:
    # Products of scalars and ordered, optionally transposed buffer leaves.
    scalars: tuple
    chain: tuple

    def transpose(self):
        return Term(self.scalars, tuple((a, not t) for a, t in reversed(self.chain)))


def polynomial(expr):
    stack = []
    for token in expr.split():
        if token in ("add", "mul"):
            b, a = stack.pop(), stack.pop()
            # Do not distribute a product over SSA sums. A zero polynomial
            # could otherwise hide an overflowing intermediate.
            if token == "add":
                stack.append(a + b)
            else:
                require(len(a) == len(b) == 1, "non-monomial product")
                stack.append([a[0] + b[0]])
        elif token == "0":
            stack.append([])
        else:
            require(re.fullmatch("[sr][0-9]+", token), "non-polynomial operation")
            stack.append([(token,)])
    require(len(stack) == 1, "malformed expression")
    return stack[0]


def cell(token):
    a, i, j = token[1:-1].split(",")
    return int(a), (j,) if i == "0" else (i, j)


def orient(terms, axes, needed):
    if axes == needed:
        return terms
    require(axes[::-1] == needed, "incompatible contraction indices")
    return [t.transpose() for t in terms]


def monomial(tokens, loads, dst, target, contraction, values):
    scalars = tuple(int(x[1:]) for x in tokens if x.startswith("s"))
    factors = [loads[int(x[1:])] for x in tokens if x.startswith("r")]
    require(1 <= len(factors) <= 2, "expected one or two array factors")
    parts = []
    for slot, indices in factors:
        if slot == dst:
            require(indices == target and not contraction, "non-local recurrence")
        parts.append((values[slot], indices + ("unit",) * (2 - len(indices))))
    out = target + ("unit",) * (2 - len(target))
    if len(parts) == 1:
        require(not contraction, "missing reduction factor")
        return [Term(scalars + a.scalars, a.chain) for a in orient(*parts[0], out)]
    k = contraction or "unit"
    if not contraction:
        require(
            len(target) == 2 and all("unit" in axes for _, axes in parts), "not an outer product"
        )
    if out[0] not in parts[0][1]:
        parts.reverse()
    left = orient(*parts[0], (out[0], k))
    right = orient(*parts[1], (k, out[1]))
    return [
        Term(scalars + a.scalars + b.scalars, a.chain + b.chain) for a, b in product(left, right)
    ]


def expressions(text, entries, strides):
    stores = [s.split("\t")[1:] for s in text.splitlines() if s.startswith("store\t")]
    exprs = [s.split("\t")[1] for s in text.splitlines() if s.startswith("expr\t")]
    require(len(stores) == len(entries) == len(exprs) <= 12, "missing or oversized expressions")
    shapes, values, last, initial = {}, {}, {}, set()
    # A dense sequence of pointwise assignments / reductions is legal only
    # when every cross-buffer read sees the completed producer for that cell.
    writes = entries[0][0]
    for e in entries[1:]:
        writes = writes.union(e[0])
    final = writes.reverse().lexmax()
    earlier = isl.Map.lex_gt(writes.domain().get_space())
    for (time, cond, out, *reads), expr, (w, *uses) in zip(stores, exprs, entries):
        dims = {}
        for test in cond.split(" and "):
            m = re.fullmatch(r"0<=(i\d+)<(p\d+)", test)
            require(m, "not a rectangular full domain")
            dims[m[1]] = m[2]
        dst, target = cell(out)
        loads = [cell(t) for t in reads]
        for a, axes in [(dst, target)] + loads:
            require(len(set(axes)) == len(axes) and set(axes) <= set(dims), "offset or diagonal")
            shape = tuple(dims[k] for k in axes)
            require(shapes.setdefault(a, shape) == shape, "inconsistent buffer extent")
            require(strides[a] == ("vector" if len(shape) == 1 else shape[1]), "padded layout")
            values.setdefault(a, [Term((), ((a, False),))])
        if dst not in last and (dst, target) in loads:
            initial.add(dst)
        if dst in last:
            require(w.apply_range(last[dst]).is_subset(earlier), "interleaved writes")
        last[dst] = w.reverse().lexmax()
        for r, (src, indices) in zip(uses, loads):
            if src != dst:
                dependencies = r.apply_range(final)
                require(
                    dependencies.is_subset(earlier) and (dependencies.is_empty() or src in last),
                    "incomplete producer",
                )
        reductions = set(dims) - set(target)
        require(len(reductions) <= 1, "multiple reduction axes")
        k = next(iter(reductions), None)
        terms = polynomial(expr)
        result = []
        if k:
            # Each update must add a term to exactly one occurrence of itself.
            self_loads = [(f"r{i}",) for i, arg in enumerate(reads) if arg == out]
            require(len(self_loads) == 1 and terms.count(self_loads[0]) == 1, "not additive")
            terms.remove(self_loads[0])
            result.extend(values[dst])
        for tokens in terms:
            result.extend(monomial(tokens, loads, dst, target, k, values))
        require(
            len(result) <= 32 and all(len(t.scalars) + len(t.chain) <= 7 for t in result),
            "polynomial exceeds precision budget",
        )
        require(result or expr == "0", "empty nontrivial expression")
        values[dst] = result
    return shapes, values, set(last), initial


@dataclass
class Plan:
    policy: str
    shapes: dict
    values: dict
    snapshots: list
    outputs: list
    axes: tuple
    inputs: list
    scalars: list
    depth: int
    single_line: bool
    backup: list
    written: set
    signature: list

    def matrix(self, slot, trans=False):
        shape = self.shapes[slot]
        dims = shape + ("1",) * (2 - len(shape))
        return dims[::-1] if trans else dims

    def terms(self, out, axis):
        if axis == 1:
            return self.values[out]
        return [term.transpose() for term in self.values[out]]

    def reference(self, emit, terms, width):
        """Factor common right products. Share identical independent prefixes.

        (u A + v A) B + (u A + v A) C only needs the vector (u+v) A once.
        No cached value ever comes from the protected computation.
        """
        cache = {}

        def compute(items, dest, n):
            emit(f"    memset({dest},0,sizeof(double)*{n});")
            groups = {}
            for t in items:
                groups.setdefault((t.chain[-1], len(t.chain) > 1), []).append(t)
            for ((i, tr), reducible), group in groups.items():
                if not reducible or len(group) == 1:
                    for t in group:
                        w = "NULL"
                        for j, (slot, trans) in enumerate(t.chain):
                            m, k = self.matrix(slot)
                            emit(f"    project(buf[{j%2}],a[{slot}],{m},{k},{int(trans)},{w});")
                            w = f"buf[{j%2}]"
                        scale = "*".join([f"s{s}" for s in t.scalars] or ["1.0"])
                        emit(f"    for(int j=0;j<{n};++j) {dest}[j]+=({scale})*{w}[j];")
                    continue
                prefix = tuple(Term(t.scalars, t.chain[:-1]) for t in group)
                if prefix not in cache:
                    require(len(cache) < 16, "projection workspace budget")
                    name = f"prefix{len(cache)}"
                    cache[prefix] = name
                    emit(f"    double {name}[CAPACITY];")
                    compute(prefix, name, self.matrix(i, tr)[0])
                m, k = self.matrix(i)
                emit(f"    project(buf[0],a[{i}],{m},{k},{int(tr)},{cache[prefix]});")
                emit(f"    for(int j=0;j<{n};++j) {dest}[j]+=buf[0][j];")

        emit("    {")
        compute(terms, "ref", width)
        emit("    }")

    def c_code(self, name, refine=True, *, error_radius=False):
        # All a[slot] refer to pristine inputs. y[slot] refers to delivered
        # outputs. Entry snapshots are used for inputs at risk or overwritten.
        lines = []
        emit = lines.append
        emit(
            f"int {name}(const int *dim, const double *scalar, const double *const *a,"
            " const double *const *y, double tol" + (", double *radius" if error_radius else "") + ") {"
        )
        if error_radius:
            require(len(self.axes) == 1, "radius export requires a single separating projection")
            emit("  *radius=INFINITY;")
        emit("  (void)scalar; if (!(tol > 0 && tol <= 1)) return REVIEW;")
        emit("  double span=2;")
        for p in sorted({p for shape in self.shapes.values() for p in shape}):
            emit(f"  int {p}=dim[{p[1:]}]; if({p}<1 || {p}>CAPACITY) return REVIEW;")
            emit(f"  span=fmax(span,{p});")
        for s in self.scalars:
            emit(f"  double s{s}=scalar[{s}]; if(!valid_input(fabs(s{s}))) return REVIEW;")
        for i in self.inputs:
            length = "*".join(self.shapes[i])
            emit(f"  double h{i}=upper(a[{i}],{length}); if(!isfinite(h{i})) return REVIEW;")
        emit("  double buf[2][CAPACITY], ref[CAPACITY], obs[CAPACITY];")
        emit("  double ynorm2=0;")
        resolve = self.single_line and self.policy == "both"
        if resolve:
            emit("  Line lines[2];")
        else:
            emit("  double max_risk=0, max_error=0;")
        for out in self.outputs:
            length = "*".join(self.shapes[out])
            emit(f"  double l{out}=energy(y[{out}],{length},&ynorm2);")
            emit(f"  if(!isfinite(l{out})) return ALARM;")
        for axis in self.axes:
            emit("  { double r2=0, e2=0;")
            for out in self.outputs:
                m, n = self.matrix(out)
                size, width = self.matrix(out, axis == 2)
                emit(f"    project(obs,y[{out}],{m},{n},{int(axis==2)},NULL);")
                terms = self.terms(out, axis)
                self.reference(emit, terms, width)
                bounds = []
                for t in terms:
                    prev = size
                    factors = [f"fabs(s{i})" for i in t.scalars]
                    for i, tr in t.chain:
                        height, prev_col = self.matrix(i, tr)
                        require(prev == height, "matrix product shape mismatch")
                        prev = prev_col
                        factors += [f"h{i}", height]
                    require(prev == width, "projection length mismatch")
                    bounds.append("*".join(factors))
                line = f"&lines[{axis-1}]" if resolve else "NULL"
                emit(
                    f"    accumulate(obs,ref,{width},{size},l{out},"
                    f"{'+'.join(bounds)},span,{self.depth},&r2,&e2,{line});"
                )
            if not resolve:
                emit("    max_risk=fmax(max_risk,sqrt(r2)); max_error=fmax(max_error,sqrt(e2));")
            emit("  }")
        if resolve:
            out = self.outputs[0]
            m, n = self.matrix(out)
            emit(f"  return check_both(lines,lines+1,y[{out}],{m},{n},ynorm2,tol,{int(refine)});")
        else:
            if error_radius:
                emit("  if(isfinite(ynorm2)) *radius=(max_risk+max_error)*(1+0x1p-29)+0x1p-350;")
            emit("  return classify(max_risk,max_error,ynorm2,tol);")
        emit("}")
        return "\n".join(lines)


def synthesize(text, sources, outputs):
    entries, strides = parse(text)
    h = task(dependence(entries), sources, outputs)
    require(not h.is_empty() and not set(sources).intersection(outputs), "invalid task")
    policy = choose(h)
    shapes, values, written, initial = expressions(text, entries, strides)
    signature = next(
        line.split("\t")[1:] for line in text.splitlines() if line.startswith("signature\t")
    )
    require(all(i in shapes for i in sources + outputs), "unreferenced task slot")
    require(all(a in written and values[a] for a in outputs), "unwritten or empty output")
    if all(len(shapes[o]) == 1 for o in outputs):
        # Vectors are represented as n x 1 matrices. Each gets its own sum.
        require(policy in ("by_i", "one", "by_j"), "no separable vector check")
        if policy == "by_j":
            policy = "per_element"
        axes = (2,) if policy == "per_element" else (1,)
    else:
        require(
            len(outputs) == 1 and policy in ("by_i", "by_j", "both"), "no separable matrix check"
        )
        axes = {"by_i": (2,), "by_j": (1,), "both": (1, 2)}[policy]
    terms = [t for o in outputs for t in values[o]]
    inputs = sorted({i for t in terms for i, _ in t.chain})
    scalars = sorted({i for t in terms for i in t.scalars})
    snapshots = sorted(set(inputs) & (written | set(sources)))
    # Count arithmetic nodes in the original region to bound roundoff per
    # path. Limited grammar, at most 7 leaves per term, <= 32 terms.
    arithmetic = sum(
        s.split().count("add") + s.split().count("mul")
        for s in text.splitlines()
        if s.startswith("expr\t")
    )
    require(arithmetic <= 96, "region too large")
    # A stronger fact than 'both': all outputs of a given fault lie in
    # one row or one column. Only then can two significant residuals
    # identify the separating direction without knowing the faulty input.
    single_line = (
        h.range_product(h)
        .flatten_range()
        .intersect_range(isl.Set("{[i,j,u,v]: i!=u and j!=v}"))
        .is_empty()
    )
    backup = sorted(initial | (set(sources) - written) | set(snapshots))
    return Plan(
        policy,
        shapes,
        values,
        snapshots,
        outputs,
        axes,
        inputs,
        scalars,
        arithmetic,
        single_line,
        backup,
        written,
        signature,
    )


def wrapper(plan, kernel, checker, *, adaptive=False):
    """Emit a complete guarded call. Only the test build has an injection hook."""
    require(re.fullmatch("[A-Za-z_][A-Za-z_0-9]*", kernel), "invalid kernel name")
    types = ", ".join("double *" if arg == "ptr" else arg for arg in plan.signature)
    lines = []
    emit = lines.append
    emit(f"extern void {kernel}({types});")
    emit(f"extern void replay_{kernel}({types});")
    emit(f"int guard_{checker}(const int *dim, const double *scalar, double **obj, double tol) {{")
    emit("  if (!(tol > 0 && tol <= 1)) return -1;")
    args, again = [], []
    for i, kind in enumerate(plan.signature):
        if kind == "int":
            emit(f"  int p{i}=dim[{i}]; if(p{i}<1 || p{i}>CAPACITY) return -1;")
        value = {"int": f"p{i}", "ptr": f"obj[{i}]", "double": f"scalar[{i}]"}[kind]
        args.append(value)
        again.append(f"saved{i}" if i in plan.backup and i not in plan.written else value)
    sizes = {i: "*".join(plan.shapes[i]) for i in plan.backup}
    for i in sorted(plan.shapes):
        emit(f"  if(!obj[{i}]) return -1;")
    if sizes:
        words = "+".join(f"(size_t){n}" for n in sizes.values())
        emit(f"  double *copy=malloc(({words})*sizeof(double));")
        emit("  if(!copy) return -1;")
        start = "copy"
        for i, n in sizes.items():
            emit(f"  double *saved{i}={start};")
            emit(f"  memcpy(saved{i},obj[{i}],sizeof(double)*{n});")
            start = f"saved{i}+{n}"
    if adaptive:
        emit("  uint64_t flags=g_atft_abft.flagged;")
        emit("  atft_dmr_take_flag();")
    emit("#ifdef GEN_FAULT")
    emit("  inject_entry();")
    emit("#endif")
    emit(f"  {kernel}({', '.join(args)});")
    get = lambda i: f"saved{i}" if i in plan.backup else f"obj[{i}]"
    emit("  const double *inputs[]={" + ", ".join(f"[{i}]={get(i)}" for i in plan.inputs) + "};")
    emit("  const double *outputs[]={" + ", ".join(f"[{i}]=obj[{i}]" for i in plan.outputs) + "};")
    emit(f"  int code={checker}(dim,scalar,inputs,outputs,tol);")
    if adaptive:
        emit("  if(atft_dmr_take_flag() || g_atft_abft.flagged!=flags) code=ALARM;")
    emit("  if(code!=PASS) {")
    for i, n in sizes.items():
        if i in plan.written:
            emit(f"    memcpy(obj[{i}],saved{i},sizeof(double)*{n});")
    emit(f"    replay_{kernel}({', '.join(again)});")
    emit("  }")
    if sizes:
        emit("  free(copy);")
    emit("  return code;")
    emit("}")
    return "\n".join(lines)
