"""Compare paired signatures, excluding program execution and recovery."""

from statistics import median
import csv, random, subprocess
from study import HERE, BUILD, OUT, ct, write


def main():
    subprocess.run(
        ["clang-15", "-fPIC", "-shared", "-O3", "-march=native", HERE / "scan.c", "-o", "scan.so"],
        cwd=BUILD,
        check=True,
    )
    lib = ct.CDLL(str(BUILD / "scan.so"))
    lib.fold.restype = ct.c_uint64
    lib.trials.restype = ct.c_double
    rng = random.Random(217)
    rows = []
    with open(OUT / "budget.csv") as f:
        for row in csv.DictReader(f):
            if row["budget"] != "2":
                continue
            codes = list(map(int, row["labels"].split()))
            n = len(codes)
            labels = (ct.c_uint8 * n)(*codes)
            data = (ct.c_uint64 * n)(*[rng.getrandbits(64) for _ in codes])
            times = [[], []]
            for mode in (0, 1):
                clean = lib.fold(mode, n, data, labels)
                for pos in range(n):
                    for bit in range(64):
                        data[pos] ^= 1 << bit
                        assert lib.fold(mode, n, data, labels) ^ clean == (
                            codes[pos] if not mode else ((pos << 7) | 64 | bit)
                        )
                        data[pos] ^= 1 << bit
            for trial in range(21):
                for mode in rng.sample([0, 1], 2):
                    times[mode].append(lib.trials(mode, n, data, labels))
            a, b = times
            rows.append(
                dict(
                    kernel=row["kernel"],
                    shape=row["shape"],
                    source=row["source"],
                    output=row["output"],
                    words=n,
                    group_ns=round(median(a), 4),
                    bit_ns=round(median(b), 4),
                    ratio=round(median(x / y for x, y in zip(a, b)), 4),
                    **{f"group_{i}": round(v, 4) for i, v in enumerate(a)},
                    **{f"direct_{i}": round(v, 4) for i, v in enumerate(b)},
                )
            )
    write("scan", rows)


if __name__ == "__main__":
    main()
