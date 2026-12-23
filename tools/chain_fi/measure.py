"""Profile, match, draw events and replay each in a clean fork."""
import csv
import hashlib
import os
from pathlib import Path
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from compile_study import call, jobs

def write(file, data, columns=None):
    with file.open("w") as f:
        w = csv.DictWriter(f, columns or list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows(data)

def read(file):
    with file.open() as f:
        return list(csv.DictReader(f))

def args_for(job, cfg, proto, mode):
    p, _, t, a = job
    reg = proto["region"]
    spec, = [s for s in reg["cases"] if s["name"] == p.parent.name.rsplit("_",1)[0]]
    exe = mode if mode in ("clean","space") else "fi"
    return ["./"+exe, *map(str, [int(t==2), spec["width"], *reg["held"], int(a==0),
                                  reg["alpha"], reg["beta"], spec["tolerance"], mode, cfg["watchdog_ms"]])]

def profile(dest, cfg, proto):
    def run(job):
        for mode in ("space", "profile"):
            p = job[0]
            call(p, *args_for(job,cfg,proto,mode), output=mode+".csv")
    with ThreadPoolExecutor(cfg["workers"]) as pool:
        list(pool.map(run, jobs(dest,cfg,proto)))

# Static site matching is deliberately conservative. No nearest-neighbour
# matching of partially overlapping streams. Drop ambiguous duplicates.
class Exposure:
    def __init__(self, p, cfg, samples):
        self.p = p
        self.sites = {int(r["id"]): r for r in read(p/"sites.csv")}
        self.count = defaultdict(int)
        self.total = defaultdict(int)
        self.data = defaultdict(list)
        hist = defaultdict(list)
        self.breakdown = defaultdict(int)
        with (p/"profile.csv").open() as f:
            for r in csv.DictReader(f):
                sample,force,phase,site,n = (int(r[k]) for k in ("sample","force","phase","site","n"))
                m = self.sites[site]
                c = m["category"]
                self.total[sample,force] += n
                if force and phase < (2 if p.name in ("legacy","repeat") else 1):
                    continue
                if c not in cfg["categories"]:
                    continue
                mode = "recovery" if force else "version"
                self.data[mode,c,sample].append((phase, site, n))
                self.breakdown[mode,c,phase,m["role"]] += n
                if force == phase == 0 and m["pairable"] == "1":
                    hist[site].append((sample,n,r["signature"]))
                    self.count[site,sample] = n
        groups = defaultdict(list)
        for site, trace in hist.items():
            s = self.sites[site]
            fn = s["function"].split("_",1)[1]
            key = (s["category"],fn,s["op"],int(s["bits"]),tuple(trace))
            groups[key].append(site)
        self.mapping = {k:v[0] for k,v in groups.items() if len(v)==1}
        for s in samples:
            if self.total[s,0] == 0:
                raise ValueError(f"No execution at {p}/{s}")

def plan_case(case, paths, cfg, proto):
    samples = range(*proto["region"]["held"])
    exp = [Exposure(p,cfg,samples) for p in paths]
    # For shared draws use a common ordering of the matched kernels, not site IDs.
    keys = sorted(set.intersection(*(set(e.mapping) for e in exp)))
    matched = []
    for i,key in enumerate(keys):
        c, fn, op, bits, trace = key
        matched.append(dict(group=i,category=c,kernel=fn,op=op,bits=bits,
                            count=sum(n for _,n,_ in trace),
                            **{e.p.name:e.mapping[key] for e in exp}))
        for e in exp:
            for s,n,_ in trace:
                e.data["shared",c,s].append((0,e.mapping[key],n))
    if matched:
        write(paths[0].parent/"matches.csv",matched)
    plans = []
    for e in exp:
        p = e.p
        events,coverage = [],[]
        for mode in cfg["trials"]:
            for cat in cfg["categories"]:
                draws = cfg["trials"][mode]
                force = int(mode=="recovery")
                pools = {}
                ns = []
                for sample in samples:
                    entries = e.data[mode,cat,sample]
                    if entries:
                        ph,st,n = np.array(entries).T
                        prefix = n.cumsum()
                        pools[sample]=(ph,st,prefix)
                        ns.append(int(prefix[-1]))
                if not pools:
                    draws=0
                # Shared primary locations get identical random numbers across implementations.
                label = f"{cfg['seed']}/{case}/{mode}/{cat}"
                if mode!="shared":
                    label+="/"+p.name
                rng = np.random.default_rng(int.from_bytes(hashlib.sha256(label.encode()).digest()[:8],"big"))
                coverage.append(dict(mode=mode,category=cat,inputs=len(ns),dynamic=sum(ns),
                                     min=min(ns,default=0),max=max(ns,default=0),draws=draws))
                for t in range(draws):
                    sample=int(rng.choice(list(pools)))
                    ph,st,prefix=pools[sample]
                    z=int(rng.integers(prefix[-1]))
                    k=int(np.searchsorted(prefix,z,side="right"))
                    visit=z+1-(int(prefix[k-1]) if k else 0)
                    site=int(st[k])
                    bit=int(rng.integers(int(e.sites[site]["bits"])))
                    events.append(dict(id=len(events),mode=mode,category=cat,trial=t,sample=sample,
                                       phase=int(ph[k]),site=site,visit=visit,bit=bit,
                                       limit=e.total[sample,force]*cfg["step_multiplier"]))
        write(p/"coverage.csv",coverage)
        write(p/"draws.csv",events)
        write(p/"exposure.csv",[dict(mode=m,category=c,phase=q,role=f,n=n)
                                for (m,c,q,f),n in sorted(e.breakdown.items())])
        plans.append((p,len(events)))
    return plans

def plan(dest,cfg,proto):
    for case in cfg["cases"]:
        paths = [j[0] for j in jobs(dest,cfg,proto) if j[0].parent.name==case]
        plan_case(case,paths,cfg,proto)
        print(case, [(r["category"],r["inputs"],r["dynamic"]) for r in read(paths[0]/"coverage.csv")
                     if r["mode"]=="shared"], flush=True)

def inject(dest,cfg,proto):
    def run(job):
        p=job[0]
        def row(r):
            return " ".join([r["id"],r["sample"],str(int(r["mode"]=="recovery")),
                             r["phase"],r["site"],r["visit"],r["bit"],r["limit"]])
        draws=read(p/"draws.csv")
        data="\n".join(map(row,draws))+"\n"
        with (p/"outcomes.csv").open("w") as out, (p/"errors.log").open("w") as err:
            ret=subprocess.run(args_for(job,cfg,proto,"inject"),cwd=p,text=True,input=data,
                               stdout=out,stderr=err)
        if ret.returncode or len(read(p/"outcomes.csv"))!=len(draws):
            raise ValueError(f"{p} failed {ret.returncode} {(p/'errors.log').read_text()[-400:]}")
        print(p.relative_to(dest),len(draws),"injections",flush=True)
    with ThreadPoolExecutor(cfg["workers"]) as pool:
        list(pool.map(run, jobs(dest,cfg,proto)))

def timing(dest,cfg,proto):
    # The parent pins each process before any warm-up, then alternates the
    # measured policy and path order. No injection callback is in clean.o.
    opt=cfg["timing"]
    before=os.sched_getaffinity(0)
    os.sched_setaffinity(0,{opt["cpu"]})
    try:
        for case in cfg["cases"]:
            children={}
            rows=defaultdict(list)
            try:
                paths=[]
                for job in jobs(dest,cfg,proto):
                    p=job[0]
                    if p.parent.name!=case: continue
                    children[p]=subprocess.Popen(args_for(job,cfg,proto,"clean"),cwd=p,text=True,
                                                 stdin=subprocess.PIPE,stdout=subprocess.PIPE)
                    paths.extend([(p,0)] if p.name=="native" else [(p,0),(p,1)])
                rng=np.random.default_rng(cfg["seed"])
                rng.shuffle(paths)
                a,b=proto["region"]["held"]
                n=(b-a)*opt["cycles"]
                for rnd in range(-opt["warmup"],opt["rounds"]):
                    start=int(rng.integers(b-a))
                    for order,(p,force) in enumerate(paths):
                        proc=children[p]
                        proc.stdin.write(f"{force} {n} {start}\n")
                        proc.stdin.flush()
                        for j in range(n):
                            sample,ns,flags=map(int,proc.stdout.readline().split())
                            if sample!=a+(start+j)%(b-a) or ns<=0:
                                raise ValueError(f"Timing order mismatch at {p}")
                            if rnd>=0:
                                rows[p].append(dict(round=rnd,order=order,force=force,call=j,
                                                    sample=sample,ns=ns,flags=flags))
                    paths=paths[1:]+paths[:1]
                for p, data in rows.items():
                    write(p/"times.csv",data)
                print(case,"timed",flush=True)
            finally:
                for proc in children.values():
                    proc.stdin.close()
                    if proc.wait():
                        raise RuntimeError("Timing executable failed")
    finally:
        os.sched_setaffinity(0,before)

