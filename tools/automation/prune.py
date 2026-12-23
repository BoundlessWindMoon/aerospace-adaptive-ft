"""Remove redundant local ABFT alarms under an explicit task fault model."""

import argparse
import json
from pathlib import Path
import shlex
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
from closed_loop.protect import compile_regions, protect
from coimpact.synthesize import Unsupported, cell, synthesize
from infer import dependence, isl, parse, task

MODELS = ("cell", "row", "column", "line", "unknown")


def separated(h, policy, single_line):
    """Find a source that can collide in every available projection."""
    pairs = h.range_product(h).flatten_range()

    def where(condition):
        return pairs.intersect_range(isl.Set("{[i,j,u,v]:" + condition + "}")).domain()

    if policy == "by_j":
        bad = where("j=v and i!=u")
    elif policy == "by_i":
        bad = where("i=u and j!=v")
    elif policy == "both":
        bad = where("j=v and i!=u").intersect(where("i=u and j!=v"))
        # The refined two-axis classifier also reasons about possible lines.
        if single_line:
            bad = bad.union(where("i!=u and j!=v"))
    else:
        return False, "unsupported projection"
    return (True, "") if bad.is_empty() else (False, str(bad.sample_point()))


def certify(expr, info, model):
    """A certificate covers errors in delivery, not equality of alarm streams.

    The dense expression checker verifies same-cell self updates and requires
    every cross-buffer use to see a completed word. Thus one faulty scalar
    store (including an intermediate accumulation) can change at most its
    own last version before crossing a buffer boundary.
    """
    if model not in MODELS:
        raise ValueError("unknown fault model")
    sources = info["sources"] + info["entry_inputs"]
    dst = info["output"]
    plan = synthesize(expr, sources, [dst])

    def refuse(reason):
        return dict(model=model, eligible=[], evidence={}, reason=reason)

    if model == "unknown":
        return refuse("unbounded scope, retain all local checks")
    if info["activation"] or len(plan.shapes[dst]) != 2:
        return refuse("requires a dense numeric matrix delivery")
    if (
        plan.policy != info["policy"]
        or plan.backup != info["checker_backup"]
        or plan.snapshots != info["checker_snapshots"]
    ):
        return refuse("checker contract mismatch")
    damaged = set(plan.written) | set(info["entry_inputs"])
    if not (damaged & set(plan.inputs)) <= set(plan.backup):
        return refuse("reference depends on a potentially damaged version")

    parents = {i: set() for i in plan.shapes}
    for record in expr.splitlines():
        if record.startswith("store\t"):
            _, _, _, target, *reads = record.split("\t")
            d, axes = cell(target)
            for access in reads:
                a, indices = cell(access)
                if a == d:
                    if axes != indices:
                        return refuse("non-local recurrence")
                else:
                    parents[d].add(a)
    relation = dependence(parse(expr)[0])
    evidence = {}
    blocked = set()
    for slot in sorted(damaged):
        h = task(relation, [slot], [dst])
        if h.is_empty():
            blocked.add(slot)
            evidence[slot] = {"reason": "no proven path to delivery"}
            continue
        shapes = {"cell": h}
        # Group cells sharing a single disturbance BEFORE taking the product.
        # A row or column disturbance is one event, not many independent flips.
        if slot in plan.written:
            if model in ("row", "line"):
                shapes["row"] = isl.Map("{[s,i] -> [s,i,j]}").apply_range(h)
            if model in ("column", "line"):
                shapes["column"] = isl.Map("{[s,j] -> [s,i,j]}").apply_range(h)
        evidence[slot] = {}
        for unit, impact in shapes.items():
            safe, example = separated(impact, plan.policy, plan.single_line)
            evidence[slot][unit] = dict(covered=safe, collision=example)
            if not safe:
                blocked.add(slot)
    # An uncovered event may also affect a later check's operands. Keep
    # every check reachable from it, even if its own output is separable.
    while True:
        more = {i for i, ancestors in parents.items() if ancestors & blocked} - blocked
        if not more:
            break
        blocked |= more
    return dict(
        model=model,
        policy=plan.policy,
        single_line=plan.single_line,
        eligible=sorted(set(plan.written) - blocked),
        trusted_operands=sorted(set(plan.shapes) - plan.written - blocked),
        blocked=sorted(blocked),
        written=sorted(plan.written),
        parents={i: sorted(v) for i, v in parents.items()},
        evidence=evidence,
        reason="",
    )


def compile_pruner(folder):
    flags = lambda *args: shlex.split(subprocess.check_output(["llvm-config-15", *args], text=True))
    exe = folder / "prune"
    subprocess.run(
        [
            "clang++-15",
            *flags("--cxxflags"),
            "-std=c++17",
            "-O1",
            HERE / "Prune.cpp",
            *flags("--ldflags", "--libs", "core", "irreader", "analysis", "--system-libs"),
            "-o",
            exe,
        ],
        check=True,
    )
    return exe


def transform(exe, d, entry, certificate, *, name="pruned.ll", probe=False):
    slots = [
        *certificate["eligible"],
        *["r" + str(i) for i in certificate.get("trusted_operands", [])],
    ]
    out = subprocess.check_output(
        [
            exe.resolve(),
            "adaptive.ll",
            entry,
            name,
            "probe" if probe else "clean",
            *map(str, slots),
        ],
        cwd=d,
        text=True,
    )
    return [line.split("\t") for line in out.splitlines()]


def link(d, build, module, library, probe=False):
    extra = ["probe.c"] if probe else []
    exports = "probe.map" if probe else "exports.map"
    subprocess.run(
        [
            "clang-15",
            "-O3",
            "-ffp-contract=off",
            "-shared",
            "-fPIC",
            "-I",
            ROOT / "experiments/coimpact",
            "guard.c",
            module,
            "replay.ll",
            *extra,
            "-I",
            ROOT / "include",
            build.resolve() / "libatft_rt.a",
            "-lm",
            "-Wl,-z,defs,--version-script=" + exports,
            "-o",
            library,
        ],
        check=True,
        cwd=d,
    )


def generate(source, entry, d, build, model, *, tools=None, **kwargs):
    if tools is None:
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            return generate(
                source,
                entry,
                d,
                build,
                model,
                tools=(compile_regions(Path(tmp)), compile_pruner(Path(tmp))),
                **kwargs
            )
    regions, pruner = tools
    info = protect(source, entry, d, adaptive_build=build, exe=regions, **kwargs)
    expr = (d / "expressions.txt").read_text()
    try:
        cert = certify(expr, info, model)
    except (Unsupported, isl.Error) as exc:
        cert = dict(model=model, eligible=[], reason=str(exc))
    actions = transform(pruner, d, entry, cert)
    cert.update(function=entry, actions=actions)
    (d / "coverage.json").write_text(json.dumps(cert, indent=2) + "\n")
    if any(a[0] == "drop" for a in actions):
        link(d, build, "pruned.ll", "pruned.so")
    else:
        import shutil

        shutil.copyfile(d / "protected.so", d / "pruned.so")
    return info, cert


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("--entry", required=True)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--adaptive-build", required=True, type=Path)
    cli.add_argument("--model", choices=MODELS, default="unknown")
    cli.add_argument("--output")
    cli.add_argument("--input", action="append", default=[])
    cli.add_argument("--test-hooks", action="store_true")
    args = cli.parse_args()
    try:
        _, proof = generate(
            args.source,
            args.entry,
            args.out,
            args.adaptive_build,
            args.model,
            inputs=args.input,
            output=args.output,
            test_hooks=args.test_hooks,
        )
    except (Unsupported, RuntimeError, subprocess.CalledProcessError, OSError, ValueError) as e:
        cli.exit(2, str(e) + "\n")
    print(json.dumps(proof, indent=2))


if __name__ == "__main__":
    main()
