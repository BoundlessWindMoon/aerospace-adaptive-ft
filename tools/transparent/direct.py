"""Select independent replay when the dense checker still scans full-order data.

Only called after the projection frontend has proved rectangular full stores,
dense shapes, disjoint ABI ranges and a replayable expression for every sink.
"""


def choose(analysis, limit):
    info, text, _, merged = analysis
    # Count independent loop indices, not distinct dimension parameters.
    # A square domain i<n,j<n has degree two even with one scalar parameter.
    stores = [s.split("\t")[2] for s in text.splitlines() if s.startswith("store\t")]
    work = max(len(s.split(" and ")) for s in stores)
    scanned = set(merged.inputs) | set(merged.outputs) | set(info["compare_inputs"])
    scan = max(len(merged.shapes[i]) for i in scanned)
    # Same capacity as interface() / project.h. Retain the old plan when the
    # additional live space has not been proven to fit for *all* legal shapes.
    peak = 8 * sum(1024 ** len(shape) for shape in merged.shapes.values())
    use = scan >= work and peak <= limit
    return dict(
        store_degree=work,
        scan_degree=scan,
        workspace_bound=peak,
        workspace_limit=limit,
        method="exact" if use else "projection",
    )


CHECK = """
// The reference was computed by replaying the original FP64 instruction
// sequence. No projection error is needed. Reuse the delivery criterion and
// its conservative rounding margins independently on each mismatching sink.
__attribute__((noinline))
static int atft_residual(const double *live, const double *ref, size_t n, double tol) {
    double diff2 = 0, norm2 = 0;
    for (size_t i = 0; i < n; ++i) {
        double delta = live[i] - ref[i];
        diff2 += delta * delta;
        norm2 += live[i] * live[i];
    }
    if (!isfinite(diff2) || !isfinite(norm2)) return REVIEW;
    return classify(sqrt(diff2), 0, norm2, tol);
}
"""


def guard(plan, name, compared, adaptive):
    """One replay serves every sink. No output is consumed from the primary."""
    types = ", ".join("double *" if t == "ptr" else t for t in plan.signature)
    lines = [
        f"extern void replay_{name}({types});",
        "static int guard_delivery(const int *dim, const double *scalar, double **obj, double tol) {",
        "  if (!(tol>0 && tol<=1)) return -1;",
    ]
    args, shadow = [], []
    for i, t in enumerate(plan.signature):
        if t == "int":
            lines.append(f"  int p{i}=dim[{i}];")
        value = {"int": f"p{i}", "double": f"scalar[{i}]", "ptr": f"obj[{i}]"}[t]
        args.append(value)
        shadow.append(f"s{i}" if t == "ptr" else value)

    # interface() has checked dimensions, pointer overflow and overlap.
    # The snapshot includes every read-only argument and every accumulator.
    # Pure destinations get their own storage, with no read of uninitialized data.
    sizes = {i: "(size_t)" + "*".join(plan.shapes[i]) for i in sorted(plan.shapes)}
    total = " + ".join(sizes.values())
    lines += [
        f"  double *copy=malloc(sizeof(double)*({total}));",
        "  if(!copy) return -1;",
    ]
    start = "copy"
    for i, length in sizes.items():
        lines.append(f"  double *s{i}={start};")
        if i not in plan.written or i in plan.backup:
            lines.append(f"  memcpy(s{i},obj[{i}],sizeof(double)*{length});")
        start = f"s{i}+{length}"
    if adaptive:
        lines += ["  uint64_t flags=g_atft_abft.flagged;", "  atft_dmr_take_flag();"]
    lines += [
        f"  atft_body({', '.join(args)});",
        f"  replay_{name}({', '.join(shadow)});",
        "  int alarm=0;",
    ]
    if adaptive:
        lines.append("  alarm=atft_dmr_take_flag() || g_atft_abft.flagged!=flags;")
    for i in compared:
        lines.append(f"  alarm |= memcmp(obj[{i}],s{i},sizeof(double)*{sizes[i]})!=0;")
    for i in plan.outputs:
        lines += [
            f"  if(!alarm && memcmp(obj[{i}],s{i},sizeof(double)*{sizes[i]}))",
            f"    alarm=atft_residual(obj[{i}],s{i},{sizes[i]},tol);",
        ]
    lines.append("  if(alarm) {")
    for i in sorted(plan.written):
        lines.append(f"    memcpy(obj[{i}],s{i},sizeof(double)*{sizes[i]});")
    lines += ["  }", "  free(copy);", "  return alarm;", "}"]
    return "\n".join(lines)
