"""Recompute matched outcomes and timing ratios. No LLVM or third-party code required."""

import argparse
from collections import Counter, defaultdict
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import yaml

ROOT = Path(__file__).resolve().parents[2]


def require(ok, why):
    if not ok:
        raise ValueError(why)


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def verify(d):
    meta = json.loads((d / "manifest.json").read_text())
    cfg = yaml.safe_load((d / "pruning.yaml").read_text())
    base = ROOT / cfg["baseline"]
    require(digest(base / "manifest.json") == meta["baseline"], "baseline manifest")
    baseline = json.loads((base / "manifest.json").read_text())
    for m, folder in [(meta, d), (baseline, base)]:
        for item, sha in m["results"].items():
            require(digest(folder / item) == sha, f"archive mismatch {item}")
        for name, sha in m["sources"].items():
            require(digest(ROOT / name) == sha, f"source changed {name}")
    require(
        (meta["build"] == baseline["adaptive_binaries"]) == meta["baseline_binaries_match"],
        "binary identity",
    )
    require(
        set(meta["results"]) == {f.name for f in d.iterdir()} - {"manifest.json"},
        "unexpected files",
    )
    contract = yaml.safe_load((ROOT / cfg["contracts"]).read_text())
    require(contract == yaml.safe_load((base / "study.yaml").read_text()), "boundary contracts")
    actions = read(d / "actions.csv")
    active = {r["function"] for r in actions if r["model"] == cfg["model"] and r["drop"]}
    require(set(contract["cases"]) == {r["function"] for r in actions}, "missing case")
    for name in contract["cases"]:
        rows = [r for r in actions if r["function"] == name]
        if not (d / (name + ".json")).exists():
            require(
                len(rows) == 1 and rows[0]["reason"] and not rows[0]["drop"], "invalid fallback"
            )
            continue
        cert = json.loads((d / (name + ".json")).read_text())
        require([r["model"] for r in rows] == cfg["sensitivity"], "missing model")
        for row in rows:
            model = row["model"]
            decision = cert[model]
            drops = [int(a[1]) for a in decision["actions"] if a[0] == "drop"]
            require(
                len(drops) == len(row["drop"].split()) and set(drops) <= set(decision["eligible"]),
                "uncertified removal",
            )
            require(model != "unknown" or not drops, "unsafe default")
            for slot in drops:
                require(
                    all(v["covered"] for v in decision["evidence"][str(slot)].values()),
                    "missing separation",
                )
                require(
                    not set(decision["parents"][str(slot)]) & set(decision["blocked"]),
                    "uncovered ancestor",
                )

    before = read(base / "events.csv")
    after = read(d / "events.csv")
    old = gzip.decompress((base / "traces.gz").read_bytes())
    new = gzip.decompress((d / "traces.gz").read_bytes())
    require(len(old) == len(new) and len(before) == len(after), "different boundary frames")
    pos = 0
    for a, b in zip(before, after):
        require(
            all(
                a[k] == b[k]
                for k in ("function", "site", "shape", "distribution", "trials", "trace", "buffer")
            ),
            "unmatched event",
        )
        n = int(b["trials"])
        seg = new[pos : pos + n]
        require(
            len(seg) == n and n % 64 == 0 and n > 0 and all(x < 16 and x & 3 != 3 for x in seg),
            "invalid boundary trace",
        )
        for k, value in enumerate(("passed", "alarm", "review")):
            require(sum((x & 3) == k for x in seg) == int(b[value]), "boundary status")
        require(
            sum(bool(x & 4) for x in seg) == int(b["bad"])
            and sum(bool(x & 8) for x in seg) == int(b["raw_bad"]),
            "boundary delivery",
        )
        pos += n
    require(
        pos == len(new) and all((x & 8) == (y & 8) for x, y in zip(old, new)), "boundary control"
    )
    print(
        "Boundary pairs",
        len(new),
        "full errors",
        sum(bool(x & 4) for x in old),
        "cut errors",
        sum(bool(x & 4) for x in new),
        "status changes",
        sum(x != y for x, y in zip(old, new)),
    )

    totals = Counter()
    sites = read(d / "sites.csv")
    require(active == {r["function"] for r in sites}, "unpaired kernel")
    for name in sorted(active):
        data = gzip.decompress((d / (name + ".gz")).read_bytes())
        pos = 0
        seen = set()
        for r in sites:
            if r["function"] != name:
                continue
            require(r["site"] not in seen and r["op"] in ("load", "fadd", "fmul"), "site")
            seen.add(r["site"])
            n = int(r["trials"])
            chunk = data[pos : pos + n]
            pos += n
            require(n > 0 and n % 64 == 0 and len(chunk) == n, "site extent")
            c = Counter()
            for byte in chunk:
                a, b = divmod(byte, 16)
                require(a in (0, 1, 2, 4) and b in (0, 1, 2, 4), "invalid outcome or replay")
                c["trials"] += 1
                c["full_bad"] += a == 4
                c["cut_bad"] += b == 4
                c["full_retry"] += a in (1, 2)
                c["cut_retry"] += b in (1, 2)
                c["new_bad"] += a != 4 and b == 4
                c["avoided_retry"] += a in (1, 2) and b == 0
                c["added_retry"] += a == 0 and b in (1, 2)
            require(all(c[k] == int(r[k]) for k in c), "site counts")
            totals.update(c)
        require(pos == len(data), "unconsumed scalar events")
    print("Scalar pairs", dict(totals))
    test = json.loads((d / "cancellation.json").read_text())
    require(
        [(r["variant"], r["status"], r["delta"]) for r in test]
        == [
            ("full", 1, [0] * 4),
            ("cell_outside_model", 0, [1, -1, -1, 1]),
            ("column", 1, [0] * 4),
        ],
        "cancellation challenge changed",
    )
    pairs = defaultdict(dict)
    rt = cfg["timing"]
    for r in read(d / "timing.csv"):
        key = r["function"], int(r["n"])
        f, t = float(r["full_ns"]), float(r["cut_ns"])
        trial = int(r["round"])
        require(f > 0 and t > 0 and trial not in pairs[key], "invalid timing")
        pairs[key][trial] = 1 - t / f
    require(set(pairs) == {(s, n) for s in active for n in rt["sizes"]}, "timing grid")
    require(all(set(v) == set(range(rt["rounds"])) for v in pairs.values()), "missing timing round")
    ratios = {k: median(v.values()) for k, v in pairs.items()}
    print("CPU", meta["cpu"], "median paired savings %.2f%%" % (100 * median(ratios.values())))
    for name in sorted(active):
        print(name, " ".join(f"{n}: {ratios[name,n]*100:.2f}%" for n in rt["sizes"]))
    return ratios, {
        k: digest(d / k)
        for k in meta["results"]
        if k.endswith((".csv", ".gz")) and k != "timing.csv"
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="*")
    dirs = parser.parse_args().folders or [
        ROOT / "results/abft-pruning" / s for s in ("primary", "replica")
    ]
    runs = [verify(d) for d in dirs]
    require(all(archive == runs[0][1] for _, archive in runs), "different schedules or traces")
    print(
        "Positive on every run",
        sum(all(r[k] > 0 for r, _ in runs) for k in runs[0][0]),
        "/",
        len(runs[0][0]),
    )
