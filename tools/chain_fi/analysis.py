"""Read raw observations, check pairing and denominators, then tabulate all cases."""
from collections import Counter, defaultdict
from statistics import median
import numpy as np
from scipy.stats import beta

from compile_study import jobs
from measure import read, write


def require(ok, label):
    if not ok:
        raise ValueError(label)


def intervals(k, n, confidence):
    a = (1-confidence)/2
    return (0 if not k else float(beta.ppf(a,k,n-k+1)),
            1 if k==n else float(beta.isf(a,k+1,n-k)))


def performance(p, samples, cfg):
    tim = defaultdict(list)
    for r in read(p/"times.csv"):
        force,j = int(r["force"]), int(r["round"])
        slot = tim[force,j]
        flags = int(r["flags"])
        require(int(r["sample"]) in samples and int(r["ns"])>0 and int(r["call"])==len(slot),
                f"Invalid timing at {p}")
        require((not force and flags==(2 if p.name=="repeat" else 0)) or
                (force and flags==(7 if p.name in ("repeat","legacy") else 2)), f"Path mismatch {p} {flags}")
        slot.append((int(r["sample"]),int(r["ns"])))
    space=read(p/"space.csv")
    secs={r["section"]:int(r["bytes"]) for r in read(p/"sections.csv")}
    text=sum(v for k,v in secs.items() if k.startswith(".text"))
    data=sum(v for k,v in secs.items() if k.startswith((".data",".bss",".tdata",".tbss")))
    bins=range(1 if p.name=="native" else 2)
    rounds=cfg["timing"]["rounds"]
    require(text and len(tim)==len(bins)*rounds and len(space)==len(bins),f"Timing shape {p}")
    perf=[]
    for f in bins:
        ss,= [r for r in space if int(r["force"])==f]
        heap, stack, empty = (int(ss[k]) for k in ("heap_peak","stack_water","empty_water"))
        require(stack>empty and not any(int(ss[k])<0 for k in ss),p)
        values=[]
        per_round=[]
        for j in range(rounds):
            batch=tim[f,j]
            require(Counter(i for i,n in batch)==Counter({s:cfg["timing"]["cycles"] for s in samples}),p)
            values.extend(n for s,n in batch)
            per_round.append(median(n for s,n in batch))
        perf.append(dict(case=p.parent.name,policy=p.name,force=f,calls=len(values),
                         median_ns=median(per_round),p95_ns=round(float(np.percentile(values,95)),2),
                         text=text,static_rw=data,heap_peak=heap,stack_water=stack,empty_water=empty,
                         workspace_est=data+heap+stack-empty))
    return perf,tim


def summarize(dest,cfg,proto,out):
    samples=range(*proto["region"]["held"])
    agg, perf, group, role, coverage, err, paired, sites_failed = [],[],[],[],[],[],[],[]
    for case in cfg["cases"]:
        folder=dest/case
        paths=[j[0] for j in jobs(dest,cfg,proto) if j[0].parent==folder]
        first={}
        matching=read(folder/"matches.csv")
        for p in paths:
            a=p.name
            pr,tim=performance(p,samples,cfg)
            if a=="native":
                first[0]=[[s for s,t in tim[0,i]] for i in range(cfg["timing"]["rounds"])]
                base_mem=pr[0]["workspace_est"]
            for f,r in enumerate(pr):
                require(first[0]==[[s for s,t in tim[f,i]] for i in range(cfg["timing"]["rounds"])],p)
                r["extra_vs_native"]=r["workspace_est"]-base_mem
            perf.extend(pr)
            sites={r["id"]:r for r in read(p/"sites.csv")}
            draw, obs=read(p/"draws.csv"),read(p/"outcomes.csv")
            expected={(r["mode"],r["category"]):int(r["draws"]) for r in read(p/"coverage.csv")}
            require(len(draw)==len(obs)==sum(expected.values()),f"Missing trial in {p}")
            for row in read(p/"coverage.csv"):
                coverage.append(dict(case=case,policy=a,**row))
            pairs={r[a]:r["group"] for r in matching}
            counts=defaultdict(Counter)
            location=defaultdict(Counter)
            statuses=Counter()
            causes=Counter()
            matched=[]
            for i,(x,y) in enumerate(zip(draw,obs)):
                m,c=x["mode"],x["category"]
                site=sites[x["site"]]
                require(i==int(x["id"])==int(y["id"]) and y["hits"]=="1" and
                        site["category"]==c and 0<=int(x["bit"])<int(site["bits"]) and
                        int(x["sample"]) in samples, f"Hit mismatch at {p}/{i}")
                status=y["status"]
                due=status!="ok"
                statuses[m,c,status]+=1
                raw,bad,alarm,retry,third=(int(y[k]) for k in ("raw_bad","bad","alarm","retry","third"))
                require((due and (raw,bad,alarm,retry,third)==(-1,)*5) or
                        (not due and all(v in (0,1) for v in (raw,bad,alarm,retry,third))),p)
                failed=due or bool(bad)
                if failed:
                    causes[m,c,x["phase"],x["site"],status]+=1
                event=dict(n=1,due=int(due),bad=int(bad==1),failed=int(failed),
                           silent=int(not due and bad and not alarm and m!="recovery"),
                           warned_bad=int(not due and bad and (alarm or m=="recovery")),
                           raw_bad=int(raw==1),recovered=int(raw==1 and not bad and retry),
                           alarm=int(alarm==1),extra=int(retry==1),third=int(third==1),
                           benign_alarm=int(raw==0 and alarm and m!="recovery"))
                for k in (c,"all"):
                    counts[m,k].update(event)
                location[m,c,x["phase"],site["role"]].update(event)
                if m=="shared":
                    key=(c,x["trial"],x["sample"],pairs[x["site"]],x["visit"],x["bit"])
                    matched.append((key,int(failed),int(due),int(bad==1)))
            if a=="native":
                first["paired"]=matched
            require([k[0] for k in matched]==[k[0] for k in first["paired"]],f"Shared events differ {p}")
            first[a]=matched
            for ref in ("native","local","repeat","legacy","projected"):
                if ref==a: continue
                if ref not in first: continue
                for cat in [*cfg["categories"],"all"]:
                    cand_wins=ref_wins=n=0
                    for x,y in zip(matched,first[ref]):
                        if cat!="all" and x[0][0]!=cat: continue
                        n+=1
                        cand_wins+=x[1]<y[1]
                        ref_wins+=x[1]>y[1]
                    paired.append(dict(case=case,policy=a,base=ref,category=cat,n=n,
                                       fewer_failures=cand_wins,more_failures=ref_wins,both_same=n-cand_wins-ref_wins))
            for (m,c),want in expected.items():
                require(counts.get((m,c),{}).get("n",0)==want,p)
            for (m,c),v in counts.items():
                require(v["failed"]==v["due"]+v["bad"] and v["bad"]==v["silent"]+v["warned_bad"],p)
                row=dict(case=case,policy=a,mode=m,category=c,**v)
                if c=="all":
                    # Fixed-quota strata. Don't attach an i.i.d. binomial CI to the macro total.
                    agg.append(row)
                else:
                    for key in ("failed", "bad", "due"):
                        lo,hi=intervals(v[key],v["n"],cfg["confidence"])
                        row[key+"_lower"]=f"{lo:.9g}"
                        row[key+"_upper"]=f"{hi:.9g}"
                    group.append(row)
            for (m,c,q,f),v in location.items():
                role.append(dict(case=case,policy=a,mode=m,category=c,phase=q,role=f,**v))
            for (m,c,st),n in sorted(statuses.items()):
                err.append(dict(case=case,policy=a,mode=m,category=c,status=st,n=n))
            for (m,c,q,j,st),n in sorted(causes.items()):
                s=sites[j]
                sites_failed.append(dict(case=case,policy=a,mode=m,category=c,phase=q,site=j,
                                         role=s["role"],function=s["function"],op=s["op"],
                                         failure="wrong" if st=="ok" else st,n=n))
    out.mkdir(parents=True,exist_ok=True)
    for name,data in [("summary",agg),("strata",group),("cost",perf),("location",role),
                      ("status",err),("coverage",coverage),("paired",paired),("failures",sites_failed)]:
        write(out/(name+".csv"),data)
    print("Checked",sum(r["n"] for r in agg),"single-hit trials and",sum(r["calls"] for r in perf),"timings")
    return agg,perf

