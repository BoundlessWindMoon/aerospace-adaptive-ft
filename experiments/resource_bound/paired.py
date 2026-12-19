"""Within-round contrast of 256 vs 512 bit main/replica FMAs. One common checker."""
from study import load, save, STEPS, TILES, CHAINS, median, os, random

WIDTH=[256,512]
MODES=('native','dmr','abft','runtime','shadow')
def kernel(lib,w,r,t,m,e=0):
    name=('n_' if w==256 else '')+f'k_{r}_{t}_{1+int(m in ("dmr","shadow"))}_{2 if m=="shadow" else e}'
    return getattr(lib,name)


def audit(lib):
    rows=[]
    for seed in (193,17,27,107,3741):
        lib.initialize(seed)
        for r,t in TILES:
            for w in WIDTH:
                for m in MODES:
                    for e in ([0] if m=='shadow' else [0,1]):
                        got=lib.check(kernel(lib,w,r,t,m,e),dict(abft=1,runtime=2).get(m,0),e)
                        assert got==int(e and m!='native')
                        rows.append(dict(seed=seed,r=r,t=t,bits=w,mode=m,changed=e,alarm=got))
    save('paired_checks',rows)


def run(lib):
    rng=random.Random(11991)
    probes=[]
    rows=[]
    for trial in range(3):
        lib.initialize([193,17,107][trial])
        assert lib.check(lib.k_1_1_1_0,0,0)==0
        for rep in range(-4,21):
            for w in rng.sample(WIDTH,2):
                for c in rng.sample(CHAINS,len(CHAINS)):
                    f=getattr(lib,('n_' if w==256 else '')+f'f_{c}')
                    v=lib.probe(f,24000//c)
                    if rep>=0:
                        probes.append(dict(trial=trial,rep=rep,bits=w,chains=c,ns=v))
            for r,t in rng.sample(TILES,len(TILES)):
                vals={w:dict(trial=trial,rep=rep,r=r,t=t,bits=w,**dict.fromkeys(MODES,0)) for w in WIDTH}
                plan=[(w,m) for w in WIDTH for m in MODES]
                rng.shuffle(plan)
                for w,m in plan:
                    v=lib.measure(kernel(lib,w,r,t,m),dict(abft=1,runtime=3).get(m,0),8)
                    assert v>0
                    vals[w][m]=v/1000
                # Reference checks are common to both widths, measured once.
                post=lib.measure(lib.k_1_1_1_0,4,12)/1000
                fast=lib.measure(lib.k_1_1_1_0,2,32)/1000
                assert min(post,fast)>0
                if rep>=0:
                    for u in vals.values():
                        rows.append(dict(**u,post=post,fast=fast))
    save('paired_probes',probes)
    save('paired_rounds',rows)
    return probes,rows


def summarize(probes,rows):
    out=[]
    for w in WIDTH:
        step={c:median(x['ns'] for x in probes if x['chains']==c and x['bits']==w) for c in CHAINS}
        cost=step[24]/24
        work=STEPS*(512//w)/1000
        print(w,'ns/step',step,'FMA time',cost*work)
        for r,t in TILES:
            g=r*t
            block=[u for u in rows if (u['r'],u['t'],u['bits'])==(r,t,w)]
            assert len(block)==63
            mid={m:median(x[m] for x in block) for m in (*MODES,'post','fast')}
            delta=lambda a,b:median(x[a]-x[b] for x in block)
            wins=lambda b:sum(x['dmr']<x[b] for x in block)
            model=(max(step[1],2*g*cost)-max(step[1],g*cost))*work/g
            bound=max(0,2*cost*work-mid['native'])
            out.append(dict(bits=w,r=r,t=t,g=g,**mid,peak=cost*work,ideal_extra=model,
                            headroom_prediction=bound,dmr_extra=delta('dmr','native'),
                            shadow_extra=delta('shadow','native'),cmp_delta=delta('dmr','shadow'),
                            gap=delta('dmr','runtime'),wins=wins('runtime'),
                            fast_gap=delta('dmr','abft'),fast_wins=wins('abft')))
            print(r,t,*(round(v,2) for v in list(out[-1].values())[4:]))
    save('paired_summary',out)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    for key in list(os.environ):
        if key.startswith("ATFT_"): del os.environ[key]
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    lib=load(paired=True)
    audit(lib)
    summarize(*run(lib))
