"""What if the range gate directly trusts the final scores? Offline negative control."""
import csv

import numpy as np

from engine import save
from train import BUILD, K, REF, samples, infer

def score_only(model, data):
    w = model["w"].astype(np.int64)
    limits = abs(w[:,None,:] - w[None,:,:]).max(axis=2)*255
    limits -= np.arange(K)[:,None] <= np.arange(K)[None,:]
    out = []
    for split in ("cal", "held"):
        scores = infer(model, data[split][0])[-1]
        # Even when the corrupted logit is near INT_MIN, subtraction must be wide.
        scores = scores.astype(np.int64)
        true = scores.argmax(axis=1)
        flips = leaks = released = 0
        for c in range(K):
            for bit in range(32):
                bad = scores.copy()
                bad[:,c] = (bad[:,c].astype(np.uint32) ^ np.uint32(1 << bit)).view(np.int32)
                best = bad.argmax(axis=1)
                gaps = bad.max(axis=1,keepdims=True) - bad
                accept = (gaps > limits[best]).all(axis=1)
                flips += int((best != true).sum())
                leaks += int(((best != true) & accept).sum())
                released += int(accept.sum())
        out.append(dict(split=split, score_events=len(true)*K*32, changed=flips,
                        direct_accept=released, wrong_accept=leaks))
    return out


if __name__ == "__main__":
    results = score_only(dict(np.load(REF/"weights.npz")), samples())
    with (REF/"faults.csv").open() as f:
        reference = {r["split"]:int(r["wrong"]) for r in csv.DictReader(f)
                     if r["policy"] == "native" and r["site"] == "score"}
    for item in results:
        assert item["changed"] == reference[item["split"]]
        print(item)
    BUILD.mkdir(parents=True, exist_ok=True)
    save(BUILD/"ablation.csv", results)
