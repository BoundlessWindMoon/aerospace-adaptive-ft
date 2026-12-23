"""Use the same ABFT pass, generator, ReLU lowering, inputs and reference as RQ4."""
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "experiments/closed_loop"))
for d in (ROOT / "build/coimpact_static/py/lib").glob("python*/site-packages"):
    if d.parent.name == "python%d.%d" % sys.version_info[:2]:
        sys.path.append(str(d))

import yaml
import build
from experiment import Bench, TASKS, ABI_ACTIONS

if __name__ == "__main__":
    dest = Path(sys.argv[1]).resolve()
    cfg = yaml.safe_load((dest/"protocol.yaml").read_text())
    options = yaml.safe_load((dest/"study.yaml").read_text())
    cfgs = {}
    for spec in cfg["region"]["cases"]:
        for task in spec["tasks"]:
            case = spec["name"] + "_" + task
            if case in options["cases"]:
                cfgs[case] = (task, spec)
    if set(cfgs) != set(options["cases"]):
        raise ValueError("Unknown case")
    for pred in sorted(set(s["predicated"] for t, s in cfgs.values())):
        folder = dest / ("select" if pred else "standard")
        build.BUILD = folder
        build.build(predicated=pred, protocol=True)
        for case, (task, s) in cfgs.items():
            if s["predicated"] != pred:
                continue
            p = dest / case
            p.mkdir()
            policies = cfg["region"]["workloads"][task]["policies"]
            settings = dict(s, seed=cfg["seed"], policies=policies,
                            alpha=cfg["region"]["alpha"], beta=cfg["region"]["beta"])
            b = Bench(TASKS.index(task), s["width"], folder, options=settings)
            b.verify()
            with (p / "input.bin").open("wb") as f:
                for a in (b.x, b.cw, b.fw, b.gold):
                    if a is not None:
                        a.tofile(f)
            print(case, [ABI_ACTIONS.index(a) for a in policies], flush=True)

