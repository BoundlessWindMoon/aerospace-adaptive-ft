"""Reconstruct denominators and paired outcomes from exported records, without LLVM."""

from collections import Counter, defaultdict
import csv
import gzip
import itertools
import json
import math
from pathlib import Path
from statistics import median
import subprocess
import sys

import yaml
from design import HERE, ROOT, check, digest, inputs, locked, population, render
from programs import layout


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f))


def named(rows, key):
    result = {r[key]: r for r in rows}
    check(len(result) == len(rows), "duplicate " + key)
    return result


def verify_formulas(folder, cfg):
    check((folder / "contracts.c").read_text() == render(cfg), "unexpected kernel")
    expected = set()
    for family, spec in cfg["formulas"].items():
        count = len(dict.fromkeys("".join(layout(spec).values())))
        for dims in cfg["validation"]["dimensions"]:
            shape = "x".join(map(str, dims[:count]))
            expected.update((family, shape, k) for k in cfg["forms"])
    digests = defaultdict(set)
    for r in read(folder / "equivalence.csv"):
        key = (r["family"], r["shape"])
        check((*key, r["form"]) in expected, "unexpected equivalence case")
        expected.remove((*key, r["form"]))
        check(0 <= float(r["max_abs_error"]) < 1e-10, "NumPy disagreement")
        digests[key].add(r["sha"])
    check(
        not expected and all(len(x) == 1 for x in digests.values()),
        "formula coverage or equivalence",
    )


def proof_actions(proof, params, model):
    check(proof["model"] == model, "wrong fault model")
    eligible = set(proof["eligible"])
    if "written" in proof:
        written = set(proof["written"])
        evidence = proof["evidence"]
        check(written <= set(map(int, evidence)), "missing coverage")
        blocked = set()
        for i, terms in evidence.items():
            if "reason" in terms:
                blocked.add(int(i))
                continue
            check(
                "cell" in terms
                and (model != "column" or int(i) not in written or "column" in terms),
                "missing event model",
            )
            for t in terms.values():
                check(t["covered"] == (not t["collision"]), "inconsistent witness")
                if not t["covered"]:
                    blocked.add(int(i))
        while True:
            extra = {
                int(i)
                for i, parents in proof["parents"].items()
                if blocked.intersection(parents)
            } - blocked
            if not extra:
                break
            blocked.update(extra)
        check(
            blocked == set(proof["blocked"]) and written - blocked == eligible,
            "incorrect propagation",
        )
    else:
        check(not eligible, "missing certificate")
    check(
        all(
            a[0] in ("keep", "drop") and (a[0] != "drop" or int(a[1]) in eligible)
            for a in proof["actions"]
        ),
        "unjustified removal",
    )
    return tuple(
        " ".join(sorted(params[int(a[1])] for a in proof["actions"] if a[0] == s))
        for s in ("drop", "keep")
    )


def cases(folder, cfg):
    rows = named(read(folder / "cohorts.csv"), "entry")
    plans = json.loads((folder / "plans.json").read_text())
    active = set()
    totals = defaultdict(Counter)
    decisions = defaultdict(set)
    for group, family, form, entry, _ in population(cfg):
        check(entry in rows, "population mismatch")
        r = rows[entry]
        check(
            (r["cohort"], r["family"], r["form"]) == (group, family, form),
            "population mismatch",
        )
        mode = r["mode"]
        check(
            mode
            in (
                ("reject", "static")
                if group == "previous"
                else ("reject", "unsupported", "adaptive", "projection")
            ),
            "unexpected cohort result",
        )
        counts = totals[group]
        counts["n"] += 1
        counts[mode] += 1
        counts["analyzed"] += bool(r["policy"])
        check((mode == "reject") == (not r["policy"]), "missing policy")
        if mode in ("reject", "unsupported"):
            check(r["reason"], "missing rejection")
        if mode not in ("adaptive", "projection"):
            continue
        active.add(entry)
        counts["executed"] += 1
        rec = plans[entry]
        info = rec["info"]
        params = info["params"]
        check(
            info["function"] == entry and info["policy"] == r["policy"],
            "inconsistent plan",
        )
        check(
            info["event_slots"]
            == info["sources"] + [info["output"]] + info["entry_inputs"],
            "event model",
        )
        check(
            bool(info.get("adaptive")) == bool(rec["fi_tags"]) == (mode == "adaptive"),
            "backend mismatch",
        )
        for key, tag in [("clean", ""), ("fi", "fi_")]:
            proof = rec[key]
            if mode == "adaptive":
                check(
                    proof_actions(proof, params, "cell")
                    == (r[tag + "drop"], r[tag + "keep"]),
                    "inconsistent action",
                )
            else:
                check(
                    not proof["actions"]
                    and not r[tag + "drop"]
                    and not r[tag + "keep"],
                    "projection pruning",
                )
        counts["fi_decision_changes"] += (r["drop"], r["keep"]) != (
            r["fi_drop"],
            r["fi_keep"],
        )
        counts["with_drop"] += bool(r["drop"])
        counts["drops"] += len(r["drop"].split())
        counts["keeps"] += len(r["keep"].split())
        if group == "formula":
            decisions[family].add(
                (
                    mode,
                    r["policy"],
                    r["drop"],
                    r["keep"],
                    tuple(info["checker_snapshots"]),
                    tuple(info["checker_backup"]),
                )
            )
    check(
        len(rows) == len(population(cfg)) and set(plans) == active,
        "missing or extra plan",
    )
    totals["formula"]["families"] = len(decisions)
    totals["formula"]["inconsistent"] = sum(len(x) > 1 for x in decisions.values())
    return rows, plans, totals


def trace_counts(trace):
    c = Counter(trace)
    check(all(k < 16 and k % 4 < 3 for k in c), "invalid event code")
    return dict(
        trials=len(trace),
        passed=sum(c[i] for i in (0, 4, 8, 12)),
        alarm=sum(c[i] for i in (1, 5, 9, 13)),
        review=sum(c[i] for i in (2, 6, 10, 14)),
        bad=sum(n for i, n in c.items() if i & 4),
        raw_bad=sum(n for i, n in c.items() if i & 8),
        retries_within=sum(n for i, n in c.items() if i < 8 and i % 4),
    )


def events(folder, cfg, plans, rows, totals):
    trace = gzip.decompress((folder / "traces.gz").read_bytes())
    it = iter(read(folder / "events.csv"))
    offset = 0
    for entry, rec in plans.items():
        info = rec["info"]
        counts = totals[rows[entry]["cohort"]]
        number = 0
        for dims in cfg["validation"]["dimensions"]:
            sizes = iter(dims)
            args = [
                next(sizes) if t == "int" else None
                for t in info["signature"].split(",")
            ]
            shape = "x".join(str(i) for i in args if i is not None)
            for dist in cfg["validation"]["distributions"]:
                for site, i in enumerate(info["event_slots"]):
                    r = next(it, None)
                    check(
                        r
                        and (
                            r["function"],
                            r["shape"],
                            r["distribution"],
                            r["buffer"],
                            int(r["site"]),
                            r["trace"],
                        )
                        == (
                            entry,
                            shape,
                            dist,
                            info["params"][i],
                            site,
                            f"{entry}-{number:03d}.bin",
                        ),
                        "event coordinate",
                    )
                    n = 64 * math.prod(
                        args[int(key[1:])] for key in info["shapes"][str(i)]
                    )
                    block = trace[offset : offset + n]
                    vals = trace_counts(block)
                    check(
                        len(block) == n
                        and all(int(r[k]) == v for k, v in vals.items()),
                        "incorrect event counts",
                    )
                    check(
                        r["clean"] in ("0", "1", "2")
                        and vals["bad"] <= int(r["changed"]) <= n,
                        "control",
                    )
                    counts.update(vals)
                    if site == 0:
                        counts["controls"] += 1
                        counts["clean_retries"] += int(r["clean"] != "0")
                    counts["new_bad"] += sum(4 <= v < 8 for v in block)
                    number += 1
                    offset += n
    check(next(it, None) is None and offset == len(trace), "leftover event data")


def challenge(folder, cfg):
    opt = cfg["selective"]
    result = {}
    with gzip.open(folder / "column.csv.gz", "rt") as f:
        records = csv.DictReader(f)
        for entry in opt["kernels"]:
            rec = json.loads((folder / (entry + ".json")).read_text())
            names, slots, proofs = rec["params"], rec["sites"], rec["proofs"]
            drop, keep = proof_actions(proofs["selective"], names, opt["model"])
            check(drop and keep, "not a partial removal")
            check(
                slots == proofs["blind"]["eligible"] and not proofs["full"]["eligible"],
                "incorrect baseline",
            )
            for arm, proof in proofs.items():
                check(
                    sorted(int(r[1]) for r in proof["actions"]) == sorted(slots),
                    "unpaired check sites",
                )
                check(
                    all(
                        r[0] == ("drop" if int(r[1]) in proof["eligible"] else "keep")
                        for r in proof["actions"]
                    ),
                    "arm mismatch",
                )
            stats = Counter()
            detail = Counter()
            for n, seed, dist, slot in itertools.product(
                opt["sizes"], opt["seeds"], opt["inputs"], slots
            ):
                for i, j in itertools.combinations(range(n), 2):
                    for col, sign in itertools.product(range(n), opt["perturbations"]):
                        r = next(records, None)
                        expected = (entry, n, seed, dist, names[slot], i, j, col, sign)
                        check(
                            r
                            and tuple(
                                r[k]
                                for k in (
                                    "entry",
                                    "n",
                                    "seed",
                                    "dist",
                                    "buffer",
                                    "first",
                                    "second",
                                    "column",
                                    "sign",
                                )
                            )
                            == tuple(map(str, expected)),
                            "missing, repeated or unpaired event",
                        )
                        stats[dist] += 1
                        stats["trials"] += 1
                        for arm in ("full", "selective", "blind"):
                            code = int(r[arm])
                            check(code in (0, 1, 2, 4), "invalid challenge result")
                            stats[arm + "_bad"] += code == 4
                            stats[arm + "_" + dist] += code == 4
                            stats[arm + "_retry"] += code in (1, 2)
                            if code == 4:
                                detail["/".join([arm, dist, names[slot], sign])] += 1
                        stats["added"] += r["selective"] == "4" and r["full"] != "4"
                        stats["status_diff"] += r["full"] != r["selective"]
            result[entry] = dict(drop=drop, keep=keep, **stats, detail=detail)
        check(next(records, None) is None, "unexpected challenge event")
    return result


def timing(folder, cfg, plans, rows):
    rt = cfg["timing"]
    records = iter(read(folder / "timing.csv"))
    group_costs = defaultdict(list)
    by_entry = {}
    for stage, entries, arms in [
        ("validation", list(plans), ["native", "guard"]),
        (
            "selective",
            cfg["selective"]["kernels"],
            ["native", "full", "selective", "blind"],
        ),
    ]:
        for entry in entries:
            cells = []
            for cpu, n in itertools.product(rt["cpus"], cfg[stage]["cost_sizes"]):
                pairs = defaultdict(list)
                for rnd in range(rt["rounds"]):
                    trial = {}
                    for pos in range(len(arms)):
                        r = next(records, None)
                        check(
                            r
                            and (
                                r["entry"],
                                r["stage"],
                                int(r["cpu"]),
                                int(r["n"]),
                                int(r["round"]),
                                int(r["position"]),
                            )
                            == (entry, stage, cpu, n, rnd, pos),
                            "timing coordinate",
                        )
                        ns = float(r["ns"])
                        check(
                            r["arm"] in arms
                            and r["arm"] not in trial
                            and math.isfinite(ns)
                            and ns > 0,
                            "invalid timing",
                        )
                        trial[r["arm"]] = ns
                    for name in arms[1:]:
                        pairs[name].append(trial[name] / trial["native"])
                    if stage == "selective":
                        pairs["savings"].append(
                            100 * (1 - trial["selective"] / trial["full"])
                        )
                        pairs["premium"].append(
                            100 * (trial["selective"] / trial["blind"] - 1)
                        )
                cell = {k: median(v) for k, v in pairs.items()}
                cells.append(dict(n=n, cpu=cpu, **cell))
                if stage == "validation":
                    group_costs[rows[entry]["cohort"]].append(cell["guard"])
            if stage == "selective":
                group_costs[stage].extend(c["savings"] for c in cells)
            by_entry[stage + "/" + entry] = cells
    check(next(records, None) is None, "unexpected timing row")
    costs = {
        k: dict(n=len(v), low=min(v), median=median(v), high=max(v))
        for k, v in group_costs.items()
    }
    return by_entry, costs


def summarize(folder):
    folder = Path(folder)
    meta = json.loads((folder / "manifest.json").read_text())
    baseline = locked()
    cfg = yaml.safe_load((folder / "protocol.yaml").read_text())
    check(
        meta["frozen"] == digest(HERE / "frozen.json")
        and meta["sources"] == inputs(cfg),
        "source drift",
    )
    check(
        meta["binary_match"] == (meta["binaries"] == baseline["binaries"]),
        "binary provenance",
    )
    check(
        meta["config"] == digest(folder / "protocol.yaml")
        and meta["design_match"] == (meta["config"] == digest(HERE / "protocol.yaml")),
        "design provenance",
    )
    files = {
        "cohorts.csv",
        "contracts.c",
        "events.csv",
        "traces.gz",
        "column.csv.gz",
        "plans.json",
        "protocol.yaml",
        "timing.csv",
        "equivalence.csv",
    } | {n + ".json" for n in cfg["selective"]["kernels"]}
    check(
        set(meta["results"]) == files
        and all(digest(folder / k) == v for k, v in meta["results"].items()),
        "archive integrity",
    )
    verify_formulas(folder, cfg)
    rows, plans, totals = cases(folder, cfg)
    events(folder, cfg, plans, rows, totals)
    column = challenge(folder, cfg)
    cells, costs = timing(folder, cfg, plans, rows)
    for name, d in column.items():
        grouped = cells["selective/" + name]
        d.update(
            {
                k: median(c[k] for c in grouped)
                for k in ("full", "selective", "blind", "savings", "premium")
            }
        )
        d["faster"] = sum(c["savings"] > 0 for c in grouped)
    return dict(
        design_match=meta["design_match"],
        binary_match=meta["binary_match"],
        cohorts=totals,
        column=column,
        costs=costs,
    )


def review_previous():
    commands = [
        ["tools/validation/compare.py", "--check"],
        ["tools/transparent/verify.py"],
        ["tools/transparent/verify_fallback.py"],
        ["tools/transparent/verify_effects.py"],
        ["tools/transparent/verify_system.py"],
        ["tools/transparent/verify_refine.py"],
        ["tools/transparent/verify_refine.py", "--out", "results/transparent-refine-wide"],
        ["tools/measured_workspace.py"],
        ["tools/compare_thesis.py", "--check", "results/thesis_comparison.csv"],
        ["tools/chain_fi/compare.py", "--check"],
        [
            "tools/thesis_evidence.py",
            "verify",
            "--out",
            "results/automation/rq4",
            "--strict-source",
        ],
        ["tools/automation/verify.py", "--rq4", "results/automation/rq4"],
        ["tools/automation/verify_pruning.py"],
        ["tools/chapter5.py", "--check"],
    ]
    for cmd in commands:
        subprocess.run([sys.executable, "-B", *cmd], cwd=ROOT, check=True)
