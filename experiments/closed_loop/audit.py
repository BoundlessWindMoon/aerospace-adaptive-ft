"""Read-only audit unless --export is passed. No compilation or injection."""

from pathlib import Path
import argparse
import csv
import json
from math import isclose

from experiment import (
    OUT,
    ACTIONS,
    FIELDS,
    SITES,
    TASKS,
    draw,
    cc,
    np,
    rc,
    save,
    freeze,
    reserve,
    upper,
    relative,
)


def load(out, name):
    with (out / (name + ".csv")).open() as f:
        return list(csv.DictReader(f))


def explain(data, records):
    # Independent reconstruction of every wrong classification accepted
    # by the 1% + logit projection control. These selected events are finite.
    tiles, cw, fw = rc.data()
    for idx in np.flatnonzero(data["test"][ACTIONS.index("projected"), :, 1]):
        tile, site, word, bit = map(int, data["held"][idx])
        assert site in (1, 2)
        x = np.pad(tiles[tile].reshape(16, 16), 1)
        patch = np.lib.stride_tricks.sliding_window_view(x, (3, 3)).reshape(256, 9).T.copy()

        def conv(p):
            return (cw.reshape(8, 9) @ p).copy()

        def scores(z):
            pool = np.maximum(z, 0).reshape(8, 8, 2, 8, 2).max(axis=(2, 4))
            return fw.reshape(10, 512) @ pool.ravel()

        z0 = conv(patch)
        z = z0.copy()
        buf = patch if site == 1 else z
        buf.view(np.uint64).flat[word] ^= np.uint64(1 << bit)
        if site == 1:
            z = conv(patch)
        a, b = scores(z0), scores(z)
        rel = float(np.linalg.norm(z - z0) / np.linalg.norm(z0))
        assert rel <= 0.01 and a.argmax() != b.argmax()
        assert data["test"][ACTIONS.index("task"), idx, 2] == 1
        assert data["test"][ACTIONS.index("task"), idx, 6] == 1
        records.append(
            dict(
                event=idx,
                tile=tile,
                site=SITES[2][site],
                word=word,
                bit=bit,
                conv_relative=rel,
                clean_class=a.argmax(),
                fault_class=b.argmax(),
                clean_gap=np.diff(np.sort(a)[-2:])[0],
                observed_gap=np.diff(np.sort(b)[-2:])[0],
                affected=int((z != z0).sum()),
            )
        )


def audit(out, export):
    meta = json.loads((out / "run.json").read_text())
    rates, seconds = cc.orbit_trace()
    cap = meta["cap"]
    assert cap == cc.CAP and len(rates) == meta["slots"] and seconds == meta["seconds_per_slot"]
    tables = {
        k: load(out, k)
        for k in ("faults", "actions", "plans", "slots", "timing", "paired", "budgets")
    }
    records = []
    summaries = []
    for kind, task in enumerate(TASKS):
        if meta.get("predicated") and task != "cnn":
            continue
        d = np.load(out / (task + ".npz"), allow_pickle=False)
        if meta.get("predicated"):
            previous = np.load(out.parent / "cnn.npz", allow_pickle=False)
            for field in d.files:
                assert np.array_equal(d[field], previous[field]), field

        def table(k):
            return [row for row in tables[k] if row["task"] == task]

        acts = list(d["actions"])
        assert tuple(d["fields"]) == FIELDS and tuple(acts) == ACTIONS[: 9 if kind == 2 else 6]
        size = meta["events_per_split"]
        train, held = d["train"], d["test"]
        seed = meta["seed"] + kind * 100
        for part, x, offset in (("cal", train, 1), ("held", held, 2)):
            assert np.array_equal(
                d[part], draw(kind, meta["width"], part, size, seed + offset, True)
            )
            assert x.shape == (len(acts), size, len(FIELDS)) and (x <= 1).all()
            assert np.all(x[:, :, 0] == x[:1, :, 0]) and np.all(x[:, :, 4] == x[:1, :, 4])
            assert np.array_equal(x[:, :, 1], x[:, :, 0] * (1 - x[:, :, 2]))
            assert (x[:, :, 3] <= x[:, :, 2]).all() and (x[:, :, 1] <= x[:, :, 0]).all()
            assert not x[1, :, 1].any()
            assert not x[8 if kind == 2 else 4, :, 1].any()
        sites = {v: k for k, v in SITES[kind].items()}
        mask = lambda site: d["held"][:, 1] == sites[site] if site != "all" else np.ones(size, bool)
        assert len(table("faults")) == 2 * (len(sites) + 1) * len(acts)
        for row in table("faults"):
            part = row["split"]
            x = (train if part == "cal" else held)[acts.index(row["action"])]
            if row["site"] != "all":
                x = x[d[part][:, 1] == sites[row["site"]]]
            assert int(row["n"]) == len(x)
            assert np.array_equal(x.sum(axis=0), [int(row[f]) for f in FIELDS])
        for row in table("paired"):
            i, j = acts.index(row["a"]), acts.index(row["b"])
            x, y = held[i, mask(row["site"])], held[j, mask(row["site"])]
            for k, key in ((1, "bad"), (2, "retry")):
                assert int(row["only_a_" + key]) == sum(x[:, k] > y[:, k])
                assert int(row["only_b_" + key]) == sum(x[:, k] < y[:, k])

        def times(part, plan):
            rows = sorted(
                (r for r in table("timing") if r["split"] == part and r["plan"] == plan),
                key=lambda r: int(r["trial"]),
            )
            assert [int(r["trial"]) for r in rows] == list(range(meta["trials"]))
            return np.array([int(r["elapsed_ns"]) / int(r["length"]) for r in rows])

        cost = {a: float(np.median(times("cal", a))) for a in acts}
        risk = {a: upper(int(x[:, 1].sum()), size) for a, x in zip(acts, train)}
        forecast = {a: reserve(q, size) for a, q in risk.items()}
        valid = {a: upper(int(x[:, 1].sum()), size) for a, x in zip(acts, held)}
        for i, row in enumerate(table("actions")):
            a = row["action"]
            assert a == acts[i] and float(row["cal_ns"]) == cost[a]
            assert float(row["cal_upper"]) == risk[a] and float(row["held_upper"]) == valid[a]
            assert int(row["held_bad"]) == held[i, :, 1].sum()
            assert int(row["held_retry"]) == held[i, :, 2].sum()
        prices = freeze(cost, risk, rates, cap)
        if not meta.get("pilot", True):
            prices.update(
                {
                    "reserve_" + p: v
                    for p, v in freeze(cost, forecast, rates, cap).items()
                    if p not in ("native", "repeat")
                }
            )
        slots = table("slots")
        assert [float(r["rate"]) for r in slots] == rates
        values = {}
        for row in table("plans"):
            p = row["plan"]
            assert np.array_equal(prices[p], prices[row["measured_as"]])
            values[p] = times("held", row["measured_as"])
            assert np.median(values[p]) == float(row["held_ns"])
        assert prices.keys() == values.keys()
        for row in table("plans"):
            p = row["plan"]
            prefix = "reserve_" if p.startswith("reserve_") else ""
            v = prices[p]
            assert np.array_equal(v, [acts.index(r[p]) for r in slots])
            for key in ("fixed", "binary", "original", "numeric", "projection"):
                assert relative(values[p], values[prefix + key]) == float(row["saved_vs_" + key])
            for split, prob in (("cal", risk), ("held", valid)):
                rate = np.array(rates) * np.array([prob[acts[j]] for j in v])
                assert int(row[split + "_over"]) == sum(rate > cap)
                assert isclose(float(row[split + "_peak"]), max(rate))
            point = np.array(rates) * held[:, :, 1].mean(axis=1)[v]
            if prefix:
                assert max(r * forecast[acts[j]] for r, j in zip(rates, v)) <= cap
            if p.endswith("joint"):
                print(
                    task,
                    p,
                    "held excess slots, point",
                    int(sum(point > cap)),
                    "upper",
                    row["held_over"],
                    "peak",
                    round(max(rate), 9),
                )
                for ref in ("fixed", "binary", "original", "numeric", "projection"):
                    savings = 100 * (1 - values[p] / values[prefix + ref])
                    summaries.append(
                        dict(
                            task=task,
                            plan=p,
                            baseline=prefix + ref,
                            median_pct=round(np.median(savings), 4),
                            q25_pct=round(np.quantile(savings, 0.25), 4),
                            q75_pct=round(np.quantile(savings, 0.75), 4),
                            wins=int(sum(savings > 0)),
                            trials=len(savings),
                            held_point_over=int(sum(point > cap)),
                        )
                    )
        if kind == 2:
            explain(d, records)
    print(len(records), "reconstructed wrong classes below the numeric threshold")
    if export:
        if records:
            save(out, "witnesses", records)
        save(out, "comparisons", summaries)
    else:
        for name, expected in (("witnesses", records), ("comparisons", summaries)):
            if expected:
                assert load(out, name) == [{k: str(v) for k, v in r.items()} for r in expected]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--export", action="store_true")
    args = parser.parse_args()
    audit(args.out, args.export)
