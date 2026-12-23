"""Execute a single stage inside a source snapshot; never touch earlier runs."""

import csv
import ctypes as ct
import json
import os
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
EXP = HERE.parent
ROOT = EXP.parent
sys.path.insert(1, str(EXP))
from protocol.config import require, digest


def write(path, rows):
    require(len(rows) > 0, f"Missing observations {path}")
    with path.open("w", newline="") as f:
        writer = csv.DictWriter(f, list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def stage_structure(cfg, out):
    sys.path.insert(0, str(EXP / "coimpact"))
    import static_study as st

    w = cfg["workloads"]
    st.BUILD.mkdir(exist_ok=True, parents=True)
    st.OUT.mkdir(exist_ok=True, parents=True)
    os.environ["TMPDIR"] = str(st.BUILD)
    require(set(w["contracts"]) <= set(st.KERNELS), "unknown kernel in contracts")
    st.compile_ir()
    st.analyze(w["contracts"])
    st.validate(
        [(tuple(s), cfg["seed"] + i) for i, s in enumerate(w["shapes"])],
        bits=range(64) if w["bit_positions"] == "all" else w["bit_positions"],
    )
    for path in st.OUT.glob("*.csv"):
        shutil.copy2(path, out / path.name)


def stage_numeric(cfg, out):
    sys.path.insert(0, str(EXP / "coimpact"))
    import generated as g
    import cost

    w = cfg["workloads"]
    require(set(w["contracts"]) <= set(g.KERNELS), "unknown kernel in contracts")
    g.BUILD.mkdir(parents=True, exist_ok=True)
    g.OUT.mkdir(parents=True, exist_ok=True)
    g.trace.fp.layout = g.layout
    g.trace.fp.KERNELS = g.KERNELS
    g.trace.fp.BUILD = g.trace.run.BUILD = g.BUILD
    os.environ["TMPDIR"] = str(g.BUILD)
    g.compile_access()
    native = g.trace.fp.compile_trace()
    plans = g.generate(g.BUILD / "ordered.ll", w["contracts"])
    shutil.copy2(g.OUT / "plans.csv", out / "plans.csv")
    shutil.copy2(g.BUILD / "generated.c", out / "generated.c")
    rows = []
    for dist in w["distributions"]:
        tests = g.validate(
            plans,
            native,
            cases=[(tuple(s), cfg["seed"] + i) for i, s in enumerate(w["shapes"])],
            bits=range(64) if w["bit_positions"] == "all" else w["bit_positions"],
            tolerances=w["tolerances"],
            distribution=dist,
        )
        rows.extend(dict(distribution=dist, **r) for r in tests)
    write(out / "validation.csv", rows)
    rt = cfg["runtime"]
    cost.main(
        sizes=w["cost_sizes"],
        rounds=rt["rounds"],
        warmup=rt["warmup"],
        tolerance=w["tolerances"][0],
        seed=cfg["seed"],
        argv=["--cpu", str(rt["cpu"])],
    )
    for path in ("cost.csv", "cost_raw.csv"):
        shutil.copy2(g.OUT / path, out / path)


def main():
    stage = sys.argv[1]
    cfg = json.loads((ROOT.parent / "resolved.json").read_text())
    require(ROOT.name == "workspace" and stage in cfg["stages"], "Only run via experiments/run.py")
    out = ROOT.parent / "data" / stage
    out.mkdir()
    if stage in ("structure", "numeric"):
        globals()["stage_" + stage](cfg, out)
    elif stage in ("matrix", "cnn", "orbit"):
        import region_jobs

        region_jobs.run(cfg, out, stage)
    else:
        import applications

        getattr(applications, stage)(cfg, out)


if __name__ == "__main__":
    main()
