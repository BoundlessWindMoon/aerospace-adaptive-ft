"""Infer a parametric relation from source cells to delivered cells.

Input: symbolic stores from Access.cpp. This module neither links nor runs the
target. Cells mean the value just after the final write, or entry if unwritten.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/coimpact_static"
for site in (BUILD / "py/lib").glob("python*/site-packages"):
    sys.path.insert(0, str(site))
import islpy as isl


class Unsupported(Exception):
    pass


def merge(maps, empty):
    result = empty
    for m in maps:
        result = result.union(m)
    return result.coalesce()


def parse(text, fixed=None):
    entries = []
    strides = {}
    names = None
    for raw in text.splitlines():
        tag, *args = raw.split("\t")
        if tag == "function":
            if names is not None:
                raise Unsupported("one function at a time")
            names = args[1:]
        if tag == "stride":
            strides[int(args[0])] = args[1]
        if tag == "store":
            time, condition, *access = args
            entries.append((time.split(","), condition, access))
    if not entries:
        raise Unsupported("no stores")
    depth = max(len(t) for t, _, _ in entries)
    head = "[" + ",".join(names) + "] -> "
    cond = [f"1<={p}<=1000000" for p in names]
    for k, v in (fixed or {}).items():
        if k not in names:
            raise Unsupported("unknown parameter")
        cond.append(f"{k}={int(v)}")
    context = isl.Set(head + "{ : " + (" and ".join(cond) or "1=1") + " }")
    if context.is_empty():
        raise Unsupported("empty parameter domain")
    # In a row-major object [r,c] has a unique physical address when c is
    # within stride. Allocation extent and disjoint bases are ABI assumptions.
    legal = []
    for slot, s in strides.items():
        valid = "i=0" if s == "vector" else f"j<{s}"
        legal.append(f"[{slot},i,j]: i>=0 and j>=0 and {valid}")
    valid = isl.Set(head + "{ " + ";".join(legal) + " }")
    result = []
    for time, condition, access in entries:
        t = ",".join(time + ["0"] * (depth - len(time)))
        maps = []
        for cell in access:
            relation = isl.Map(head + "{ [" + t + "] -> " + cell + " : " + condition + " }")
            relation = relation.intersect_params(context)
            if not relation.range().is_subset(valid):
                raise Unsupported("invalid index range")
            maps.append(relation)
        result.append(maps)
    return result, strides


def dependence(entries):
    """Read the latest earlier write, then propagate through the version graph."""
    empty = isl.Map.empty(entries[0][0].get_space())
    writes = merge((s[0] for s in entries), empty)
    if not writes.is_single_valued():
        raise Unsupported("ambiguous schedule")
    earlier = isl.Map.lex_gt(writes.domain().get_space())
    empty_edge = isl.Map.empty(earlier.get_space())
    final = writes.reverse().lexmax()
    initial = empty.reverse()
    links = empty_edge
    loops = empty_edge
    for dst, *reads in entries:
        self_edges = empty_edge
        for read in reads:
            prev = read.apply_range(writes.reverse()).intersect(earlier).lexmax()
            # Only never-written words can be sources at entry in this model.
            initial = initial.union(read.reverse().subtract_domain(writes.range()))
            edge = prev.reverse()
            within = edge.intersect_domain(dst.domain())
            self_edges = self_edges.union(within)
            links = links.union(edge.subtract(within))
        if not self_edges.is_empty():
            # Summarize recurrence in a single scalar store, e.g. a dot product.
            closure, exact = self_edges.coalesce().transitive_closure()
            if not exact:
                raise Unsupported("inexact recurrence closure")
            loops = loops.union(closure)
    step = links.coalesce()
    loops = loops.coalesce()
    reach = final.union(initial).coalesce()
    # Close paths between statements. No approximation if a fixed point
    # cannot be proved in the prescribed number of steps.
    for _ in range(len(entries) + 2):
        reach = reach.union(reach.apply_range(loops)).coalesce()
        more = reach.apply_range(step)
        if more.is_subset(reach):
            return reach.apply_range(final.reverse()).coalesce()
        reach = reach.union(more).coalesce()
    raise Unsupported("unresolved inter-statement recurrence")


def task(all_cells, src, dst):
    source = isl.Set("{ " + ";".join(f"[{s},i,j]" for s in src) + " }")
    # The output buffer number acts as the first axis for multiple vectors.
    project = isl.Map("{ " + ";".join(f"[{d},i,j] -> [i+{t},j]" for t, d in enumerate(dst)) + " }")
    h = all_cells.intersect_domain(source)
    if len(dst) > 1 and not h.range().intersect(project.domain()).is_subset(isl.Set("{[d,0,j]}")):
        raise Unsupported("expected vector outputs for a multi-output task")
    return h.apply_range(project).coalesce()


def choose(h):
    # A collision needs two distinct outputs of the SAME source.
    pairs = (
        h.range_product(h)
        .flatten_range()
        .intersect_range(isl.Set("{[i,j,u,v]: i!=u or j!=v}"))
        .coalesce()
    )
    if pairs.is_empty():
        return "one"

    def clashes(test):
        return pairs.intersect_range(isl.Set("{[i,j,u,v]: " + test + "}")).domain()

    col = clashes("j=v")
    row = clashes("i=u")
    if col.is_empty():
        return "by_j"
    if row.is_empty():
        return "by_i"
    if col.intersect(row).is_empty():
        return "both"
    for g in range(2, 9):
        for b in range(g):
            if clashes(f"(i-u+{b}*(j-v)) % {g} = 0").is_empty():
                return f"(i+{b}j)%{g}"
    return "keep"
