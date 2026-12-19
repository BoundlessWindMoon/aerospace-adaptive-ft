"""Freeze choices from paired_summary before testing new seeds on other cores."""
import csv
import os
import random
import subprocess
from statistics import median

from generate import BUILD, HERE, TILES
from paired import WIDTH, kernel, load, save

MODES=('native','dmr','runtime','abft')
NAMES=('same_registers','same_elements','selected')
CPUS=(1,2,52)


def freeze():
    table = BUILD / 'paired_summary.csv'
    with (table if table.is_file() else HERE / table.name).open() as src:
        rows=list(csv.DictReader(src))
    choices={}
    for w in WIDTH:
        candidates=[u for u in rows if int(u['bits'])==w]
        assert len(candidates)==len(TILES)
        for m in MODES:
            best=min(candidates,key=lambda x:float(x[m]))
            choices['selected',w,m]=(int(best['r']),int(best['t']))
            choices['same_registers',w,m]=(2,4)
            choices['same_elements',w,m]=(2,4 if w==256 else 2)
    save('choices',[dict(setting=s,bits=w,mode=m,r=r,t=t) for (s,w,m),(r,t) in choices.items()])
    return choices


def audit_code():
    rows=[]
    for w in WIDTH:
        for r,t in TILES:
            for impl,d,probe in [('native',1,0),('shadow',2,2),('dmr',2,0)]:
                symbol=('n_' if w==256 else '')+f'k_{r}_{t}_{d}_{probe}'
                asm=subprocess.check_output(['objdump','-d','--disassemble='+symbol,BUILD/'bench.so'],text=True)
                fm=[s for s in asm.splitlines() if 'vfmadd231pd' in s]
                acc={s.split(',')[-1].strip() for s in fm}
                comparisons=asm.count('vcmpneqpd')
                assert len(fm)==len(acc)==r*t*d
                assert all(a.startswith('%ymm' if w==256 else '%zmm') for a in acc)
                assert comparisons==(r*t if impl=='dmr' else 0)
                assert asm.count('vbroadcastsd')==r and asm.count('vmovapd')==t+r*t
                rows.append(dict(bits=w,r=r,t=t,mode=impl,static_fma=len(fm),
                                 accumulators=len(acc),compares=comparisons))
    save('assembly',rows)


def test(lib,choices):
    rng=random.Random(55142)
    rows=[]
    # One measurement per distinct kernel in each round, reused across comparisons.
    keys=sorted({(w,m,*tile) for (_,w,m),tile in choices.items()})
    for cpu in CPUS:
        os.sched_setaffinity(0,{cpu})
        for block in range(8):
            seed=900+block
            lib.initialize(seed)
            for k in keys:
                w,m,r,t=k
                code=dict(runtime=2,abft=1).get(m,0)
                assert lib.check(kernel(lib,w,r,t,m),code,0)==0
                assert lib.check(kernel(lib,w,r,t,m,1),code,1)==int(m!='native')
            for rep in range(-3,11):
                results={}
                for w,m,r,t in rng.sample(keys,len(keys)):
                    v=lib.measure(kernel(lib,w,r,t,m),dict(runtime=3,abft=1).get(m,0),12)
                    assert v>0
                    results[w,m,r,t]=v/1000
                if rep>=0:
                    for setting in NAMES:
                        for w in WIDTH:
                            ts={m:results[(w,m,*choices[setting,w,m])] for m in MODES}
                            rows.append(dict(cpu=cpu,seed=seed,rep=rep,setting=setting,bits=w,**ts))
    save('confirmation',rows)
    return rows


def summarize(rows):
    summary=[]
    for s in NAMES:
        for w in WIDTH:
            data=[x for x in rows if x['setting']==s and x['bits']==w]
            blocks=[[x for x in data if x['cpu']==cpu and x['seed']==seed]
                    for cpu,seed in sorted({(x['cpu'],x['seed']) for x in data})]
            assert len(blocks)==24 and all(len(b)==11 for b in blocks)
            time={m:median(median(x[m] for x in b) for b in blocks) for m in MODES}
            record=dict(setting=s,bits=w,**time)
            for key in ['runtime','abft']:
                gap=[median(x['dmr']-x[key] for x in b) for b in blocks]
                record.update({key+'_median':median(gap),key+'_min':min(gap),key+'_max':max(gap),
                               key+'_dmr_wins':sum(g<0 for g in gap)})
            print(record)
            summary.append(record)
    save('confirmed',summary)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    for key in list(os.environ):
        if key.startswith("ATFT_"): del os.environ[key]
    choices=freeze()
    lib=load(paired=True)
    audit_code()
    summarize(test(lib,choices))
