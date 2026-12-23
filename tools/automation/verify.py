"""Recount the two fixed-input automation runs and optionally compare original RQ4 events."""

import argparse
from collections import Counter
import csv
import gzip
from hashlib import sha256
import json
from pathlib import Path

import numpy as np
import yaml

ROOT = Path(__file__).resolve().parents[2]


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def read(path):
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def recount(folder, adaptive):
    manifest = json.loads((folder / "manifest.json").read_text())
    check(bool(manifest["adaptive_binaries"]) == adaptive, "wrong treatment")
    check(
        set(manifest["results"]) == {"plans.csv", "events.csv", "traces.gz", "study.yaml"}, "files"
    )
    for group, directory in [("results", folder), ("sources", ROOT)]:
        for name, sha in manifest[group].items():
            check(digest(directory / name) == sha, f"changed {name}")
    cfg = yaml.safe_load((folder / "study.yaml").read_text())
    plan = read(folder / "plans.csv")
    check(list(cfg["cases"]) == [r["function"] for r in plan], "incomplete program list")
    expected = set()
    for row in plan:
        if row["rejection"]:
            check(not row["policy"] and not row["adaptive"], "contradictory rejection")
            continue
        check(row["policy"] and bool(row["adaptive"]) == adaptive, "missing protection")
        sites = row["intermediate"].split() + [row["output"]] + row["entry_inputs"].split()
        for site, name in enumerate(sites):
            for dist in cfg["distributions"]:
                for dims in cfg["dimensions"]:
                    expected.add((row["function"], tuple(dims), dist, str(site), name))
    stream = gzip.decompress((folder / "traces.gz").read_bytes())
    keys = []
    total = Counter()
    pos = 0
    for row in read(folder / "events.csv"):
        key = (row["function"], row["distribution"], row["site"], row["buffer"])
        shape = tuple(map(int, row["shape"].split("x")))
        matches = [
            k
            for k in expected
            if k[0] == key[0] and k[2:] == key[1:] and k[1][: len(shape)] == shape
        ]
        check(len(matches) == 1, f"unknown or repeated group {key}")
        expected.remove(matches[0])
        n = int(row["trials"])
        check(n > 0 and n % 64 == 0, "missing bits")
        keys.append((key, shape, n))
        trace = stream[pos : pos + n]
        pos += n
        check(len(trace) == n and all(x < 16 and x & 3 != 3 for x in trace), "invalid event")
        counts = dict(
            passed=sum(x & 3 == 0 for x in trace),
            alarm=sum(x & 3 == 1 for x in trace),
            review=sum(x & 3 == 2 for x in trace),
            raw_bad=sum(bool(x & 8) for x in trace),
            bad=sum(bool(x & 4) for x in trace),
            retries_within=sum(not x & 8 and bool(x & 3) for x in trace),
        )
        check(all(int(row[name]) == v for name, v in counts.items()), "trace count mismatch")
        check(
            int(row["clean"]) == 0 and 0 <= int(row["changed"]) <= n, "clean check or changed count"
        )
        total.update(counts)
    check(not expected and pos == len(stream), "incomplete coverage")
    print(folder.name, len(keys), "groups", pos, "events", dict(total))
    return cfg, keys, stream


def compare_rq4(new):
    old = ROOT / "results/thesis"
    recorded = lambda d: json.loads((d / "manifest.json").read_text())["files"]
    known, current = recorded(old), recorded(new)
    region = lambda name: name.startswith(("data/matrix/", "data/cnn/")) and name.endswith(
        ("/held.npz", "/cal.npz")
    )
    names = [name for name in known if region(name)]
    check(
        len(names) == 16 and set(names) == {name for name in current if region(name)},
        "incomplete RQ4 cases",
    )
    n = runs = 0
    for name in names:
        check(
            known[name] == digest(old / name) and current[name] == digest(new / name),
            f"checksum {name}",
        )
        with np.load(old / name, allow_pickle=False) as a, np.load(
            new / name, allow_pickle=False
        ) as b:
            check(set(a) == set(b) == {"events", "actions", "fields", "stats"}, "missing fields")
            for key in a:
                check(
                    a[key].dtype == b[key].dtype and np.array_equal(a[key], b[key]),
                    f"diff {name} {key}",
                )
            n += len(a["events"])
            runs += len(a["events"]) * len(a["actions"])
    print(
        "Identical RQ4 event records",
        n,
        "events across cases and splits,",
        runs,
        "action executions",
    )


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--results", type=Path, default=ROOT / "results/automation")
    cli.add_argument(
        "--rq4", type=Path, help="also check a new RQ4 run against the frozen main study"
    )
    args = cli.parse_args()
    cfg, keys, a = recount(args.results / "projection", False)
    other, order, b = recount(args.results / "adaptive", True)
    check(cfg == other and keys == order and len(a) == len(b), "event frames differ")
    check(all(x & 8 == y & 8 for x, y in zip(a, b)), "unprotected control changed")
    print("Paired outcomes (projection, adaptive)", dict(Counter(zip(a, b))))
    if args.rq4:
        compare_rq4(args.rq4)


if __name__ == "__main__":
    main()
