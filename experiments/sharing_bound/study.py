"""Controlled shared-operand experiments. No physical faults or PMU assumptions."""
from collections import Counter
import csv
import os
import random
from statistics import median
import subprocess
from kernels import HERE, BUILD, K, SHAPES, ORDER, POLICIES, emit, build


def save(name,rows):
    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD/(name+'.csv')).open('w',newline='') as f:
        out=csv.DictWriter(f,fieldnames=rows[0],lineterminator='\n')
        out.writeheader()
        out.writerows(rows)


def assembly():
    rows=[]
    for shape in SHAPES:
        r,t,w=shape
        for policy,(a,b,tap) in POLICIES.items():
            symbol=emit(shape,policy,False)[0]
            code=subprocess.check_output(['objdump','-d','--disassemble='+symbol,BUILD/'share.so'],text=True)
            reads_a=code.count('vbroadcastsd')
            reads_b=sum('vmovapd' in s and '(%rdx)' in s for s in code.splitlines())
            fma=code.count('vfmadd231pd')
            checks=code.count('vcmpneqpd')
            taps=code.count('vpxorq')
            assert (reads_a,reads_b,checks,fma,taps)==(r*(1+a),t*(1+b),r*t,2*r*t,tap*(r*(1-a)+t*(1-b)))
            rows.append(dict(r=r,t=t,lanes=w,policy=policy,FMA=fma,compares=checks,
                             A_reads=reads_a,B_reads=reads_b,extra_reads=r*a+t*b,
                             extra_bytes=8*(r*a+t*w*b),taps=taps))
    save('assembly',rows)


def inject(lib):
    lib.init(0) # all ones removes masking; every sign change is observable
    rows=[]
    for shape in SHAPES:
        r,t,w=shape
        for mode,policy in enumerate(ORDER):
            a,b,tap=POLICIES[policy]
            symbol,_,sites=emit(shape,policy,True)
            fn=getattr(lib,symbol)
            assert lib.fault(fn,*shape,mode,0,-1,-1)==0
            tally={}
            for idx,(kind,block,d,reg) in enumerate(sites):
                for whole in ([False,True] if kind=='A' else [False]):
                    key=(kind+('_broadcast' if whole else '_lane'),d)
                    count=tally.setdefault(key,Counter())
                    independent=(kind=='C' or (a if kind=='A' else b))
                    expected=1 if independent or d else (2 if tap else 4)
                    for pos in range(4):
                        for rem in ([0] if kind=='C' else range(1,K+1)):
                            status=lib.fault(fn,*shape,-1-mode if whole else mode,pos,idx,rem)
                            assert status==expected,(shape,policy,key,idx,pos,rem,expected,status)
                            count[status]+=1
            if policy=='square':
                count=tally['A_transient',0]=Counter()
                for pos in range(4):
                    for rem in range(1,K+1):
                        status=lib.fault(fn,*shape,mode,pos,900,rem)
                        assert status==4
                        count[status]+=1
            for (source,copy),count in tally.items():
                rows.append(dict(r=r,t=t,lanes=w,policy=policy,source=source,
                                 onset_copy=copy,events=sum(count.values()),comparison=count[1],
                                 parity=count[2],silent=count[4]))
    save('faults',rows)
    for policy in ORDER:
        arr=[x for x in rows if x['policy']==policy and x['source']!='A_transient']
        print(policy, [sum(x[k] for x in arr) for k in ('events','comparison','parity','silent')],flush=True)


def time_modes(lib):
    rows=[]
    rng=random.Random(84581)
    for cpu in (0,1,52):
        os.sched_setaffinity(0,{cpu})
        for seed in (539,897,1071):
            lib.init(seed)
            for rep in range(-3,21):
                for shape in rng.sample(SHAPES,len(SHAPES)):
                    r,t,w=shape
                    for col in rng.sample([0,1],2):
                        row=dict(cpu=cpu,seed=seed,rep=rep,r=r,t=t,lanes=w,col_first=col,
                                 unsafe=0.,private=0.,pair=0.,square=0.)
                        for label in rng.sample(['unsafe','private','pair','square'],4):
                            policy=('pair_rows' if col else 'pair_cols') if label=='pair' else label
                            fn=getattr(lib,emit(shape,policy,False)[0])
                            val=lib.timing(fn,*shape,ORDER.index(policy),col,10)
                            assert val>0
                            row[label]=val
                        if rep>=0: rows.append(row)
    save('rounds',rows)
    summarize(rows)


def summarize(rows):
    summary=[]
    for r,t,w in SHAPES:
        for col in (0,1):
            group=[x for x in rows if (x['r'],x['t'],x['lanes'],x['col_first'])==(r,t,w,col)]
            blocks=[[x for x in group if (x['cpu'],x['seed'])==(cpu,seed)]
                    for cpu,seed in sorted({(x['cpu'],x['seed']) for x in group})]
            assert len(blocks)==9 and all(len(b)==21 for b in blocks)
            mid={m:median(median(x[m] for x in b) for b in blocks)
                 for m in ('unsafe','private','pair','square')}
            row=dict(r=r,t=t,lanes=w,col_first=col,**mid)
            for m in ('pair','square'):
                diff=[median(x[m]-x['private'] for x in b) for b in blocks]
                row[m+'_minus_private']=median(diff)
                row[m+'_wins']=sum(x<0 for x in diff)
            summary.append(row)
            print(r,t,w,col,*(round(a,3) for a in list(row.values())[4:]))
    save('timing',summary)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    os.sched_setaffinity(0,{0})
    lib=build()
    assembly()
    inject(lib)
    time_modes(lib)
