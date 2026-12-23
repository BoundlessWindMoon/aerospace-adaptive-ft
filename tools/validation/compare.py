"""Check deterministic outcomes across builds. Compare timings without pooling events."""

import argparse
import csv
from io import StringIO
from pathlib import Path
from statistics import median
import yaml
import review
from design import ROOT, check


def measurements(folder):
    stats = review.summarize(folder)
    check(stats["design_match"] and stats["binary_match"], "not the frozen study")
    cfg = yaml.safe_load((folder / "protocol.yaml").read_text())
    rows, plans, _ = review.cases(folder, cfg)
    cells, _ = review.timing(folder, cfg, plans, rows)
    return cells


def compare(first, second):
    a, b = measurements(first), measurements(second)
    for name in sorted(first.iterdir()):
        if name.name not in ("timing.csv", "manifest.json"):
            check(
                name.read_bytes() == (second / name.name).read_bytes(),
                "non-timing difference " + name.name,
            )
    text = StringIO()
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["study", "entry", "cpu", "n", "metric", "primary", "repeat"])
    for k, entries in a.items():
        stage, entry = k.split("/")
        for x, y in zip(entries, b[k], strict=True):
            check((x["cpu"], x["n"]) == (y["cpu"], y["n"]), "inconsistent timing")
            metric = "savings" if stage == "selective" else "guard"
            writer.writerow(
                [stage, entry, x["cpu"], x["n"], metric, x[metric], y[metric]]
            )
    return text.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primary", type=Path, default=ROOT / "results/validation")
    parser.add_argument(
        "--repeat", type=Path, default=ROOT / "results/validation-repeat"
    )
    parser.add_argument(
        "--out", type=Path, default=ROOT / "results/validation_comparison.csv"
    )
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = compare(args.primary, args.repeat)
    if args.check:
        check(args.out.read_bytes() == data.encode(), "comparison changed")
    else:
        with args.out.open("x", newline="") as f:
            f.write(data)
    print("Identical non-timing data. Relative to full local checks, % saved:")
    pairs = [r for r in csv.DictReader(StringIO(data)) if r["metric"] == "savings"]
    for key in ("primary", "repeat"):
        ratios = [float(r[key]) for r in pairs]
        print(
            key,
            "median",
            median(ratios),
            "faster",
            sum(v > 0 for v in ratios),
            "of",
            len(pairs),
        )
    for key in ("r8mat_mtm", "r8vec_copy", "r8vec_add"):
        rows = [r for r in csv.DictReader(StringIO(data)) if r["entry"] == key]
        if rows:
            print(
                key,
                "relative to native",
                *(median(float(r[k]) for r in rows) for k in ("primary", "repeat"))
            )


if __name__ == "__main__":
    main()
