"""Train the spectral classifier. Only training pixels define the normalizer."""
import argparse
import hashlib
from pathlib import Path
from urllib.request import urlretrieve

import numpy as np
from scipy.io import loadmat

ROOT = Path(__file__).resolve().parents[2]
BUILD = ROOT / "build/decision_guard"
DATA = ROOT / "build/domain_data"
REF = ROOT / "results/decision_guard"
D, H, K = 200, 256, 16
SOURCES = {
    "corrected": ("https://raw.githubusercontent.com/ZhangQuan-hub/HyperspectralDatasets/main/",
                  "ec2f8808710919d566f70f0d4aa885aae1ddfd42b734aba71c5e12ca65450939"),
    "gt": ("https://raw.githubusercontent.com/gokriznastic/HybridSN/master/data/",
           "65c4687a8ab04f6da4789799bc3bc4f6e88bccac3ed6a2e6ae367e5e6b9e429c"),
}


def scene(key, fetch=False):
    base, expected = SOURCES[key]
    path = DATA / f"Indian_pines_{key}.mat"
    if fetch and not path.exists():
        DATA.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix('.part')
        urlretrieve(base + path.name, tmp)
        if hashlib.sha256(tmp.read_bytes()).hexdigest() != expected:
            raise ValueError(f"Unexpected download for {path}")
        tmp.replace(path)
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError(f"Missing or unexpected {path}. Run train.py --fetch")
    return loadmat(path)[path.stem.lower()]


def samples(fetch=False):
    y = scene("gt", fetch)
    r, c = np.nonzero(y)
    x = scene("corrected", fetch)[r, c, :].astype(np.float64)
    # First seed with every class represented in each partition (labels only).
    group = (r // 5) * 29 + c // 5
    fold = np.random.default_rng(121).permutation(29 * 29)[group] % 10
    train = x[fold < 6]
    features = np.rint(32 * (x - train.mean(0)) / train.std(0)).clip(-127, 127).astype(np.int8)
    labels = y[r, c].astype(np.int64) - 1
    out = {}
    for name, mask in zip(("train", "cal", "held"), (fold < 6, (fold >= 6) & (fold < 8), fold >= 8)):
        assert len(np.unique(labels[mask])) == K
        out[name] = (features[mask], labels[mask])
    return out


def train(data):
    import torch
    from torch import nn
    torch.set_num_threads(1)
    torch.manual_seed(2026)
    torch.use_deterministic_algorithms(True)
    x, y = map(torch.from_numpy, data["train"])
    x = x.float() / 32
    net = nn.Sequential(nn.Linear(D, H), nn.Hardtanh(0, 255/64), nn.Dropout(.15), nn.Linear(H, K))
    opt = torch.optim.AdamW(net.parameters(), lr=.003)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=120)
    for _ in range(120):
        for ix in torch.randperm(len(y)).split(128):
            loss = nn.functional.cross_entropy(net(x[ix]), y[ix])
            opt.zero_grad()
            loss.backward()
            opt.step()
        sched.step()
    a, b, w, v = (p.detach().numpy().astype(np.float64) for p in net.parameters())
    scale = 127 / abs(a).max()
    out_scale = 127 / abs(w).max()
    # Fixed-point multiplier converts the first dot (scale 32*scale) to 64 units.
    return dict(a=np.rint(a * scale).astype(np.int8), b=np.rint(b * 32 * scale).astype(np.int32),
                w=np.rint(w * out_scale).astype(np.int8),
                v=np.rint(v * 64 * out_scale).astype(np.int32),
                mult=np.int32(round(2**25 / scale)))


def infer(model, x):
    z = x.astype(np.int32) @ model['a'].T + model['b']
    h = ((z.astype(np.int64) * model['mult'] + 2**23) >> 24).clip(0, 255).astype(np.int32)
    return z, h, h @ model['w'].T + model['v']


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--fetch", action="store_true", help="Download missing data and verify both SHA-256 hashes")
    p.add_argument("--data-only", action="store_true")
    args = p.parse_args()
    dataset = samples(args.fetch)
    if not args.data_only:
        BUILD.mkdir(parents=True, exist_ok=True)
        model = train(dataset)
        np.savez(BUILD / "weights.npz", **model)
        for key in ("train", "cal"):
            X, Y = dataset[key]
            pred = infer(model, X)[-1].argmax(axis=1)
            print(key, len(X), "integer accuracy", np.mean(Y == pred))
