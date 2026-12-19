"""Clean execution and controlled accumulator error test, single-thread AVX-512."""
import ctypes as ct
import csv
import os
import random
from statistics import median
import subprocess
import sys
from generate import BUILD,HERE,M,N,K,TILES,CHAINS,generate

ROW="--pilot" not in sys.argv
OUT=BUILD if ROW else BUILD/"pilot"
STEPS=M*N*K//8
def save(name,rows):
    OUT.mkdir(parents=True, exist_ok=True)
    with (OUT/(name+'.csv')).open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]),lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def load(paired=False):
    generate(ROW,paired)
    root=HERE.parents[1]
    subprocess.run(['clang-15','-O3','-march=native','-ffp-contract=off','-fPIC','-I',root/'include',
                    '-c',root/'runtime/atft_runtime.c','-o','runtime.o'],cwd=BUILD,check=True)
    subprocess.run(['clang-15','-O3','-march=native','-ffp-contract=off','-Wall','-Werror','-shared','-fPIC',
                    '-I.', '-I',root/'include',HERE/'measure.c','tiles.S','runtime.o','-lm','-o','bench.so'],cwd=BUILD,check=True)
    lib=ct.CDLL(str(BUILD/'bench.so'))
    for name,args,out in [('initialize',[ct.c_uint],None),('measure',[ct.c_void_p,ct.c_int,ct.c_int],ct.c_double),
                          ('check',[ct.c_void_p,ct.c_int,ct.c_int],ct.c_int),
                          ('probe',[ct.c_void_p,ct.c_int],ct.c_double)]:
        f=getattr(lib,name)
        f.restype,f.argtypes=out,args
    return lib


def data(lib):
    samples=[]
    for seed in [17,27,107,3741]:
        lib.initialize(seed)
        for r,t in TILES:
            for name,copies,abft in [('native',1,0),('dmr',2,0),('abft',1,1)]+([('runtime',1,2)] if ROW else []):
                for e in (0,1):
                    detected=lib.check(getattr(lib,f'k_{r}_{t}_{copies}_{e}'),abft,e)
                    assert detected==int(name!='native' and e)
                    samples.append(dict(seed=seed,r=r,t=t,mode=name,changed=e,detected=detected))
    save('check',samples)
    lib.initialize(193)
    assert lib.check(lib.k_1_1_1_0,0,0)==0
    rng=random.Random(2712)
    probes=[]
    for rep in range(-5,31):
        for c in rng.sample(CHAINS,len(CHAINS)):
            val=lib.probe(getattr(lib,f'f_{c}'),18000//c)
            if rep>=0: probes.append(dict(rep=rep,chains=c,ns_per_step=val))
    save('probe',probes)
    rows=[]
    modes=['native','abft','dmr','verify']+(['runtime','post','shadow'] if ROW else [])
    for rep in range(-4,41):
        for r,t in rng.sample(TILES,len(TILES)):
            row=dict(rep=rep,r=r,t=t,native=0,abft=0,dmr=0,verify=0)
            if ROW: row.update(runtime=0,post=0,shadow=0)
            for mode in rng.sample(modes,len(modes)):
                f=getattr(lib,f'k_{r}_{t}_{1+(mode=="dmr")}_0')
                if mode=='shadow': f=getattr(lib,f'k_{r}_{t}_2_2')
                val=lib.measure(f,dict(abft=1,verify=2,runtime=3,post=4).get(mode,0),
                                100 if mode=='verify' else 12)
                assert val>0
                row[mode]=val/1000
            if rep>=0: rows.append(row)
    save('rounds',rows)
    return probes,rows


def summary(probes,rows):
    step={c:median(u['ns_per_step'] for u in probes if u['chains']==c) for c in CHAINS}
    print('ns/step',step)
    latency=step[1]
    cost=step[24]/24
    verify=median(u['verify'] for u in rows)
    out=[]
    for r,t in TILES:
        g=r*t
        data=[u for u in rows if (u['r'],u['t'])==(r,t)]
        pred=(max(latency,2*g*cost)-max(latency,g*cost))*STEPS/g/1000
        observed=(step[2*g]-step[g])*STEPS/g/1000
        med={m:median(u[m] for u in data) for m in ('native','dmr','abft','verify')}
        delta=lambda a,b:median(u[a]-u[b] for u in data)
        out.append(dict(r=r,t=t,g=g,**med,model=pred,calibrated=observed,verify_ref=verify,
                        dmr_extra=delta('dmr','native'),abft_extra=delta('abft','native'),
                        gap=delta('dmr','abft'),dmr_wins=sum(u['dmr']<u['abft'] for u in data)))
        if ROW:
            out[-1].update(shadow=median(u['shadow'] for u in data),
                           shadow_extra=delta('shadow','native'),compare_extra=delta('dmr','shadow'),
                           runtime=median(u['runtime'] for u in data),runtime_extra=delta('runtime','native'),
                           post=median(u['post'] for u in data),runtime_gap=delta('dmr','runtime'),
                           runtime_dmr_wins=sum(u['dmr']<u['runtime'] for u in data),
                           floor=max(0,2*STEPS*cost/1000-med['native']))
        print(r,t,*(round(x,3) for x in list(out[-1].values())[3:]))
    save('schedule',out)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Enable assertions')
    for key in list(os.environ):
        if key.startswith("ATFT_"): del os.environ[key]
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    summary(*data(load()))
