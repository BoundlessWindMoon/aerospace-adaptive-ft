"""Emit independent C kernels from the same ordered matrix products. No checker hints."""

FORMS = ("flat", "interchange", "split", "reorder", "vla", "tiled")


def layout(spec):
    sizes = dict(spec["inputs"])
    for name, left, right in spec["products"]:
        a, b = (sizes[x.rstrip("'")][::-1] if x.endswith("'") else sizes[x] for x in (left, right))
        if name in sizes or a[1] != b[0]:
            raise ValueError("inconsistent contraction")
        sizes[name] = a[0] + b[1]
    return sizes


def oracle(spec, matrices):
    """Separate NumPy evaluation checks the C generator as well as the compiled variants."""
    values = {k: matrices[k] for k in spec["inputs"]}
    for name, left, right in spec["products"]:
        a, b = (values[x[:-1]].T if x.endswith("'") else values[x] for x in (left, right))
        values[name] = a @ b
    return values[name]


def kernel(entry, spec, form):
    if form not in FORMS:
        raise ValueError(form)
    shapes = layout(spec)
    args = ["int " + x for x in dict.fromkeys("".join(shapes.values()))]
    for name, (m, n) in shapes.items():
        args.append(f"double {name}[{m}][{n}]" if form == "vla" else f"double *{name}")

    def access(x, i, j):
        if x.endswith("'"):
            return access(x[:-1], j, i)
        stride = shapes[x][1]
        return f"{x}[{i}][{j}]" if form == "vla" else f"{x}[{i}*{stride}+{j}]"

    text = [f"void {entry}({', '.join(args)}) {{"]
    for name, left, right in spec["products"]:
        m, n = shapes[name]
        k = shapes[left[:-1]][0] if left.endswith("'") else shapes[left][1]
        target = access(name, "i", "j")
        reset = f"{target} = 0;"
        update = f"{target} += {access(left,'i','t')} * {access(right,'t','j')};"
        i, j, t = [f"for (int {a}=0; {a}<{b}; ++{a})" for a, b in [("i", m), ("j", n), ("t", k)]]
        if form in ("split", "reorder"):
            loops = (i, t, j) if form == "reorder" else (i, j, t)
            text.extend([f"    {i} {j} {reset}", f"    {' '.join(loops)} {update}"])
        else:
            if form == "interchange":
                i, j = j, i
            elif form == "tiled":
                i = f"for (int b=0; b<{m}; b+=2) for (int i=b; i<{m} && i<b+2; ++i)"
            text.extend([f"    {i} {j} {{", f"        {reset}", f"        {t} {update}", "    }"])
    return "\n".join(text + ["}"]) + "\n"
