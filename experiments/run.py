#!/usr/bin/env python3
"""Run isolated thesis experiments. Only 'run' creates a measurement directory."""
import argparse
import datetime as dt
import importlib.metadata as md
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

from protocol.config import ROOT, DEFAULT, SCHEMA, resolve, digest, key, require

RUNS = ROOT / "build/thesis"
DEPS = ("polybench-c", "kissfft", "obpmark", "coast", "llvm-loop-perforation")


def write(path, x):
    path.write_text(json.dumps(x, indent=2, sort_keys=True, allow_nan=False) + "\n")


def get(cmd, cwd=ROOT):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    return p.stdout.strip() if p.returncode == 0 else ""


def sources(root):
    files = [root / "CMakeLists.txt"]
    for name in ["experiments", "benchmarks", "passes", "runtime", "include", "harness"]:
        files.extend(
            p
            for p in (root / name).rglob("*")
            if p.is_file()
            and p.suffix in (".c", ".h", ".cpp", ".cc", ".hpp", ".py", ".inc", ".yaml", ".sh")
        )
    return {str(p.relative_to(root)): digest(p) for p in sorted(files)}


def inputs(cfg):
    jobs = cfg["stages"]
    src = []
    if "orbit" in jobs:
        src.append("results/rq9_orbit_timeseries.csv")
    if "cnn" in jobs or "spectral" in jobs:
        src.append("build/domain_data/Indian_pines_corrected.mat")
    if "spectral" in jobs:
        src.extend(["build/domain_data/Indian_pines_gt.mat", cfg["spectral"]["weights"]])
    return src


def plan(cfg):
    w = cfg["workloads"]
    return dict(
        suite=cfg["suite"],
        stages=cfg["stages"],
        cpu=cfg["runtime"]["cpu"],
        inputs=inputs(cfg),
        contracts=sum(map(len, w["contracts"].values())),
        jobs=[j["id"] for j in cfg["jobs"]],
        statistics=cfg["statistics"],
        region_events_per_action=2 * cfg["region"]["events_per_split"],
        config_sha256=key(cfg),
    )


def copy_file(rel, ws):
    (ws / rel).parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / rel, ws / rel)


def prepare(folder, cfg, path):
    ws = folder / "workspace"
    ws.mkdir()
    shutil.copy2(path, folder / "input.yaml")
    write(folder / "resolved.json", cfg)
    write(folder / "plan.json", plan(cfg))
    source = sources(ROOT)
    for rel in source:
        copy_file(rel, ws)
    for rel in inputs(cfg):
        require((ROOT / rel).is_file(), f"Missing input {rel}. See experiments/protocol/README.md")
        copy_file(rel, ws)
    (ws / "build").mkdir(exist_ok=True)
    (ws / "results").mkdir(exist_ok=True)
    (ws / "third_party").mkdir()
    deps = {}
    for name in DEPS:
        tree = ROOT / "third_party" / name
        require(tree.is_dir(), f"Missing {tree}. See experiments/README.md")
        deps[name] = dict(
            revision=get(["git", "rev-parse", "HEAD"], tree),
            dirty=bool(get(["git", "status", "--porcelain"], tree)),
        )
        # Copy the actual sources, not Git metadata or prior build products.
        target = ws / "third_party" / name
        shutil.copytree(
            tree, target, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.o", "*.a", "*.so")
        )
        deps[name]["files"] = {
            str(f.relative_to(target)): digest(f) for f in target.rglob("*") if f.is_file()
        }
    env = os.environ.copy()
    for k in list(env):
        if k.startswith("ATFT_") or k in (
            "PYTHONOPTIMIZE",
            "PYTHONPATH",
            "PYTHONHOME",
            "CFLAGS",
            "CXXFLAGS",
            "LDFLAGS",
        ):
            env.pop(k)
    env.update(
        TMPDIR=str(ws / "build"),
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
        OMP_NUM_THREADS="1",
        OPENBLAS_NUM_THREADS="1",
        MKL_NUM_THREADS="1",
    )
    if set(cfg["stages"]) & {"structure", "numeric", "matrix", "cnn"}:
        for site in (ROOT / "build/coimpact_static/py/lib").glob("python*/site-packages"):
            if site.parent.name == "python" + str(sys.version_info.major) + "." + str(
                sys.version_info.minor
            ):
                env["PYTHONPATH"] = str(site)
        subprocess.run([sys.executable, "-c", "import islpy"], env=env, cwd=ws, check=True)
    tools = {}
    for t in [
        "clang-15",
        "clang++-15",
        "opt-15",
        "llvm-config-15",
        "llvm-extract-15",
        "cmake",
        "make",
    ]:
        require(shutil.which(t), f"Missing tool {t}")
        tools[t] = get([t, "--version"]).splitlines()[0]
    packages = {p: md.version(p) for p in ("numpy", "scipy", "PyYAML", "jsonschema")}
    if set(cfg["stages"]) & {"structure", "numeric", "matrix", "cnn"}:
        packages["islpy"] = subprocess.check_output(
            [sys.executable, "-c", "import islpy;print(islpy.__version__)"],
            env=env,
            cwd=ws,
            text=True,
        ).strip()
    write(
        folder / "provenance.json",
        dict(
            sources=source,
            inputs={f: digest(ws / f) for f in inputs(cfg)},
            dependencies=deps,
            tools=tools,
            packages=packages,
            python=sys.version,
            platform=platform.platform(),
            processor=next(
                (
                    x.split(":")[-1].strip()
                    for x in Path("/proc/cpuinfo").read_text().splitlines()
                    if x.startswith("model name")
                ),
                "unknown",
            ),
            git=get(["git", "rev-parse", "HEAD"]),
            dirty=bool(get(["git", "status", "--porcelain"])),
        ),
    )
    return env


def collect_files(folder):
    return {
        str(p.relative_to(folder)): digest(p)
        for p in sorted(folder.rglob("*"))
        if p.is_file()
        and p.parent != folder / "workspace"
        and (
            p.parts[len(folder.parts)] in ("data", "logs")
            or p.name
            in ("provenance.json", "resolved.json", "input.yaml", "plan.json", "status.json")
        )
    }


def execute(folder, cfg, path):
    folder.mkdir(parents=True, exist_ok=False)
    print("Run directory", folder, flush=True)
    status = {s: dict(state="pending") for s in cfg["stages"]}
    write(folder / "status.json", status)
    (folder / "logs").mkdir()
    (folder / "data").mkdir()
    env = prepare(folder, cfg, path)
    for name, info in status.items():
        print(f"[{name}] started", flush=True)
        start = time.monotonic()
        cmd = [sys.executable, "-u", "-B", "experiments/protocol/worker.py", name]
        info.update(state="running", command=cmd)
        write(folder / "status.json", status)
        log = folder / "logs" / (name + ".txt")
        with log.open("w") as f:
            proc = subprocess.Popen(
                cmd,
                cwd=folder / "workspace",
                stdout=f,
                stderr=subprocess.STDOUT,
                env=env,
                start_new_session=True,
            )
            try:
                rc = proc.wait(timeout=cfg["runtime"]["timeout_s"])
            except BaseException:
                import signal

                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait()
                info.update(state="aborted")
                write(folder / "status.json", status)
                raise
        info.update(
            state="complete" if rc == 0 else "failed",
            exit=rc,
            seconds=round(time.monotonic() - start, 3),
        )
        write(folder / "status.json", status)
        if rc:
            raise RuntimeError(f"{name} failed, see {log}\n" + log.read_text()[-2300:])
        print(f"[{name}] {info['seconds']} s", flush=True)
    write(folder / "manifest.json", dict(files=collect_files(folder)))


def check(folder, cfg, strict=False):
    read = lambda name: json.loads((folder / name).read_text())
    manifest = read("manifest.json")
    require(manifest["files"] == collect_files(folder), "run files missing, added or modified")
    require(read("plan.json") == plan(cfg), "plan mismatch")
    require(
        all(v["state"] == "complete" for v in read("status.json").values()), "incomplete execution"
    )
    prov = read("provenance.json")
    ws = folder / "workspace"
    require(sources(ws) == prov["sources"], "snapshot source mismatch")
    for name, dep in prov["dependencies"].items():
        path = ws / "third_party" / name
        require(
            {str(p.relative_to(path)): digest(p) for p in path.rglob("*") if p.is_file()}
            == dep["files"],
            f"{name} changed",
        )
    for rel, sha in prov["inputs"].items():
        require(digest(ws / rel) == sha, f"input mismatch {rel}")
    current = sources(ROOT)
    changed = [
        f
        for f in sorted(set(current) | set(prov["sources"]))
        if current.get(f) != prov["sources"].get(f)
    ]
    if changed:
        msg = f"Current checkout differs from frozen sources in {len(changed)} files: {changed[:6]}"
        require(not strict, msg)
        print("NOTICE", msg)
    from protocol.verify import verify

    verify(folder, cfg)
    print("Verified", folder, flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=("plan", "run", "verify", "report", "schema"))
    p.add_argument("--config", type=Path, default=DEFAULT)
    p.add_argument("--suite")
    p.add_argument(
        "--out", type=Path, help="new directory for run, existing directory for verify/report"
    )
    p.add_argument("--strict-source", action="store_true")
    a = p.parse_args()
    require(__debug__, "Do not run experiments with Python -O")
    if a.action == "schema":
        print(json.dumps(SCHEMA, indent=2))
        return
    suite = a.suite or "smoke"
    folder = a.out.resolve() if a.out else None
    if a.action in ("plan", "run"):
        cfg = resolve(a.config, suite)
        if a.action == "plan":
            print(json.dumps(plan(cfg), indent=2))
            return
        stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        folder = folder or RUNS / (suite + "-" + stamp)
        require(
            not any(
                folder.is_relative_to(ROOT / k)
                for k in (
                    "experiments",
                    "benchmarks",
                    "third_party",
                    "passes",
                    "harness",
                    "include",
                    "runtime",
                )
            ),
            "output directory cannot be nested inside the copied source tree",
        )
        execute(folder, cfg, a.config)
    else:
        if folder is None:
            folder = Path((RUNS / (suite + ".latest")).read_text().strip())
        cfg = json.loads((folder / "resolved.json").read_text())
        require(not a.suite or cfg["suite"] == a.suite, "wrong suite")
    check(folder, cfg, a.strict_source)
    if a.action in ("report", "run"):
        from protocol.report import render

        render(folder, cfg)
    if a.action == "run" and not a.out:
        RUNS.mkdir(parents=True, exist_ok=True)
        (RUNS / (suite + ".latest")).write_text(str(folder) + "\n")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, subprocess.SubprocessError) as e:
        sys.exit(str(e))
