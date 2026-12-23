#!/usr/bin/env python3
"""Run, archive or verify the same-chain dynamic instruction experiment."""
import argparse
import datetime
from hashlib import sha256
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile, ZIP_DEFLATED

import yaml

from compile_study import ROOT, HERE, jobs, compile_all, call, TASKS
from measure import profile, plan, timing, inject
from analysis import summarize, require
from report import report

RAW=("sites","profile","sections","space","times","outcomes","draws","coverage","exposure")
SUMMARY=("summary","strata","location","cost","paired","coverage","failures","status")


def digest(p):
    return sha256(p.read_bytes()).hexdigest()


def save(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False,indent=2,sort_keys=True)+"\n")


def config(d):
    cfg,proto=(yaml.safe_load((d/n).read_text()) for n in ("study.yaml","protocol.yaml"))
    require(set(cfg)=={"cases","protocol","seed","categories","trials","workers","watchdog_ms",
                       "step_multiplier","timing","confidence"}, "unknown or missing study parameters")
    require(cfg["cases"] and len(set(cfg["cases"]))==len(cfg["cases"]) and
            set(cfg["cases"])<=set(("matrix24_2mm","matrix24_3mm","original_cnn","select_cnn")),
            "use audited protocol cases")
    require(cfg["categories"]==["fp64","load","cmp"] and
            set(cfg["trials"])=={"version","shared","recovery"} and
            all(type(n)==int and n>0 for n in cfg["trials"].values()),"invalid strata or trial counts")
    t=cfg["timing"]
    require(set(t)=={"cpu","warmup","rounds","cycles"} and
            t["cpu"]>=0 and min(t["rounds"],t["cycles"],t["warmup"])>=1, "timing options")
    require(0<cfg["confidence"]<1 and 1<=cfg["workers"]<=32 and 1<=cfg["watchdog_ms"]<=60000 and
            1<=cfg["step_multiplier"]<=1000,"invalid study parameters")
    require(proto["region"]["held"]==[27,81] and all(
        proto["region"]["workloads"][k]["policies"][0]=="native" for k in TASKS),"region protocol")
    return cfg,proto


def sources():
    # The original frozen suite covers its own code tree. Keep this supplementary
    # study separate so that the reference archives remain directly verifiable.
    files = [ROOT/"CMakeLists.txt"]
    for folder in ("experiments","benchmarks","passes","runtime","include","harness"):
        files += [f for f in (ROOT/folder).rglob("*") if f.is_file() and
                  f.suffix in (".c",".h",".cpp",".cc",".hpp",".py",".inc",".yaml",".sh")]
    files += [HERE/n for n in ("chain.c","host.c","inject.cpp","compile_study.py","measure.py","prepare.py")]
    return {str(p.relative_to(ROOT)):digest(p) for p in files}


def environment(d,cfg,proto):
    measured={}
    for p,*_ in jobs(d,cfg,proto):
        for f in (p.parent/"input.bin",p/"clean.bc",p/"clean.o",p/"fi.bc",p/"fi.o",p/"space",p/"clean",p/"fi"):
            measured[str(f.relative_to(d))]=digest(f)
    cpu=next(line.split(":",1)[1].strip() for line in Path("/proc/cpuinfo").read_text().splitlines()
             if line.startswith("model name"))
    return dict(cpu=cpu,system=platform.platform(),python=platform.python_version(),
                versions={name:importlib.metadata.version(name) for name in ("numpy","scipy","PyYAML")},
                llvm={name:call(d,name,"--version").splitlines()[0] for name in
                      ("clang-15","opt-15","llc-15","llvm-link-15")},
                code=sources(),binaries_and_inputs=measured,
                scene_sha256=digest(ROOT/"build/domain_data/Indian_pines_corrected.mat")
                    if any(c.endswith("cnn") for c in cfg["cases"]) else None)


def members(d,cfg,proto):
    for c in cfg["cases"]:
        yield Path(c)/"matches.csv"
    for p,*_ in jobs(d,cfg,proto):
        for n in RAW:
            yield (p/(n+".csv")).relative_to(d)


def build_archive(d,out):
    cfg,proto=config(d)
    out.mkdir(parents=True,exist_ok=False)
    for n in ("study.yaml","protocol.yaml"):
        shutil.copyfile(d/n,out/n)
    save(out/"provenance.json",environment(d,cfg,proto))
    with ZipFile(out/"raw.zip","w",compression=ZIP_DEFLATED,compresslevel=6) as z:
        for name in members(d,cfg,proto):
            z.write(d/name,str(name))
    agg,perf=summarize(d,cfg,proto,out)
    (out/"report.md").write_text(report(cfg,agg,perf))
    save(out/"manifest.json",{p.name:digest(p) for p in out.iterdir()})


def verify(out,strict):
    manifest=json.loads((out/"manifest.json").read_text())
    require(manifest=={p.name:digest(p) for p in out.iterdir() if p.name!="manifest.json"},
            "archive file set or digest changed")
    cfg,proto=config(out)
    if strict:
        meta=json.loads((out/"provenance.json").read_text())
        require(meta["code"]==sources(),"source mismatch")
        require(digest(out/"protocol.yaml")==digest(ROOT/cfg["protocol"]),"parent protocol mismatch")
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        with ZipFile(out/"raw.zip") as z:
            require(sorted(z.namelist())==sorted(map(str,members(d,cfg,proto))),"wrong archive members")
            z.extractall(d)
        # Recompute the sample frames, exposure, matched locations and random draws.
        before={n:digest(d/n) for n in members(d,cfg,proto)}
        plan(d,cfg,proto)
        require(all(digest(d/n)==h for n,h in before.items()),"event plan changed")
        agg,perf=summarize(d,cfg,proto,d)
        for n in SUMMARY:
            name=n+".csv"
            require(digest(d/name)==digest(out/name),"summary changed "+name)
        require(report(cfg,agg,perf)==(out/"report.md").read_text(),"report changed")
    print("Verified",out)


def run(d,path):
    d.mkdir(parents=True,exist_ok=False)
    shutil.copyfile(path,d/"study.yaml")
    shutil.copyfile(ROOT/yaml.safe_load(path.read_text())["protocol"],d/"protocol.yaml")
    cfg,proto=config(d)
    require(cfg["timing"]["cpu"] in os.sched_getaffinity(0),"timing CPU unavailable, set timing.cpu")
    old=sources()
    subprocess.run([sys.executable,"-B",HERE/"prepare.py",d],cwd=ROOT,check=True)
    compile_all(d,cfg,proto)
    profile(d,cfg,proto)
    plan(d,cfg,proto)
    timing(d,cfg,proto)
    inject(d,cfg,proto)
    require(old==sources(),"sources changed during measurement")
    return d


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=("run","verify"))
    parser.add_argument("--config",type=Path,default=HERE/"study.yaml")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--strict-source",action="store_true")
    opt=parser.parse_args()
    if opt.command=="verify":
        verify((opt.out or ROOT/"results/thesis-chain").resolve(),opt.strict_source)
        return
    for k in tuple(os.environ):
        if k.startswith("ATFT_") or k in ("CFLAGS","CXXFLAGS","LDFLAGS","PYTHONPATH"):
            os.environ.pop(k)
    stamp=datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    d=ROOT/"build/chain_fi"/stamp
    out=(opt.out or d/"archive").resolve()
    if out.exists():
        raise FileExistsError(out)
    print("Run directory",d,flush=True)
    run(d,opt.config)
    build_archive(d,out)
    verify(out,True)


if __name__=="__main__":
    main()

