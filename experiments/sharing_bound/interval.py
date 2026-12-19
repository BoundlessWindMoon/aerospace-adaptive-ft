"""One burst on one loaded operand. Fault injection is separate from timing."""
from collections import Counter
import os
import random
from statistics import median
import subprocess
from kernels import BUILD, K, N, SHAPES, emit, compile_asm
from study import save


def cut(shape,h,inject,plain=False):
    # h = number of simultaneously resident A registers, all B kept.
    r,t,w=shape
    z='zmm' if w==8 else 'ymm'
    g=r*t
    groups=(r+h-1)//h
    banks=1 if plain else groups.bit_length()
    assert banks<=3 and 2*g+t+h+banks<=32
    name=f'cut_{r}_{t}_{w}_{h}_{int(plain)}_{int(inject)}'
    lines=['.p2align 6',f'.globl {name}',f'.type {name},@function',name+':']
    if inject:
        lines+=['mov r10,QWORD PTR [rsp+8]','mov r11d,r8d','shr r11d,16','and r8d,65535']
    for l in range(banks):
        lines.append(f'vmovapd {z}{31-l},[rcx+{l*64}]')
    for u in range(2*g):
        lines.append(f'vxorpd {z}{u},{z}{u},{z}{u}')
    lines+=[f'mov eax,{K}', '.p2align 5','1:']
    sites={}
    num=0
    def step(ins,operands):
        nonlocal num
        marks=[]
        for kind,i,reg,purpose in operands:
            num+=1
            marks.append((num,reg))
            sites.setdefault((kind,i),[]).append((num,purpose))
        def flip(control):
            if inject:
                for index,reg in marks:
                    lines.extend(['cmp eax,r9d','jne 9f',f'cmp {control},{index}','jne 9f',
                                  f'vpxorq {z}{reg},{z}{reg},[r10]','9:'])
        flip('r8d')
        lines.append(ins)
        flip('r11d')
    for j in range(t):
        lines.append(f'vmovapd {z}{2*g+j},[rdx+{8*w*j}]')
    for phase,base in enumerate(range(0,r,h)):
        group=range(base,min(base+h,r))
        def ar(i): return 2*g+t+i-base
        for i in group:
            lines.append(f'vbroadcastsd {z}{ar(i)},[rsi+{8*i*K}]')
        for d in range(2):
            if d:
                # Adjacent binary-reflected Gray words differ at bit v2(phase+1).
                bank=0 if plain else ((phase+1)&-(phase+1)).bit_length()-1
                for kind,i,reg,l in ([('A',i,ar(i),0) for i in group]+
                                     [('B',j,2*g+j,bank) for j in range(t)]):
                    step(f'vpxorq {z}{31-l},{z}{31-l},{z}{reg}',[(kind,i,reg,('tap',l))])
            for i in group:
                for j in range(t):
                    u=d*g+i*t+j
                    step(f'vfmadd231pd {z}{u},{z}{ar(i)},{z}{2*g+j}',
                         [('A',i,ar(i),(d,j)),('B',j,2*g+j,(d,i))])
    lines.extend(['add rsi,8',f'add rdx,{8*N}','dec eax','jnz 1b'])
    for l in range(banks):
        lines.append(f'vmovapd [rcx+{64*l}],{z}{31-l}')
    tail=emit(shape,'private',False)[1]
    lines+=tail[tail.index(f'vcmppd k1,{z}0,{z}{g},4'):-1]+[f'.size {name},.-{name}']
    return name,lines,sites,3+banks


def configs(shape):
    for h in (1,2,4):
        if h<=shape[0]: yield h,False
    yield 1,True


def build():
    BUILD.mkdir(exist_ok=True,parents=True)
    asm=['.intel_syntax noprefix','.text']
    for shape in SHAPES:
        for policy in ['private','unsafe']:
            asm+=emit(shape,policy,False)[1]
        for h,plain in configs(shape):
            for inj in [0,1]: asm+=cut(shape,h,inj,plain)[1]
    return compile_asm(asm,'cut')


def test(lib):
    rows=[]
    lib.init(0)
    for shape in SHAPES:
        r,t,w=shape
        for h,plain in configs(shape):
            name,_,sites,mode=cut(shape,h,True,plain)
            fn=getattr(lib,name)
            assert lib.fault(fn,*shape,mode,0,-1,0)==0
            counts=Counter()
            for (kind,_),seq in sites.items():
                for start in range(len(seq)):
                    for end in range(start,len(seq)):
                        events=[v for _,v in seq[start:end+1]]
                        if all(d=='tap' for d,i in events): continue
                        changed=[{i for d,i in events if d==copy} for copy in (0,1)]
                        parity=0
                        for d,i in events:
                            if d=='tap': parity^=1<<i
                        expected=1 if changed[0]!=changed[1] else (2 if parity else 4)
                        event=seq[start][0]+(seq[end][0]<<16)
                        for rem in (1,64,K):
                            for pos in range(4):
                                for whole in ([False,True] if kind=='A' else [False]):
                                    got=lib.fault(fn,*shape,-mode-1 if whole else mode,pos,event,rem)
                                    assert got==expected,(shape,h,kind,start,end,got,expected)
                                    counts[got]+=1
            assert bool(counts[4])==plain
            lines=subprocess.check_output(['objdump','-d','--disassemble='+cut(shape,h,False,plain)[0],
                                           BUILD/'cut.so'],text=True)
            taps=r+t*((r+h-1)//h)
            assert lines.count('vpxorq')==taps and lines.count('vfmadd231pd')==2*r*t
            assert lines.count('vbroadcastsd')==r
            assert sum('vmovapd' in x and '(%rdx)' in x for x in lines.splitlines())==t
            rows.append(dict(r=r,t=t,lanes=w,h=h,plain=plain,operand_regs=h+t,
                             taps=taps,banks=mode-3,events=sum(counts.values()),comparison=counts[1],
                             parity=counts[2],silent=counts[4]))
    save('intervals',rows)
    for p in [False,True]:
        print('plain',p,[sum(x[k] for x in rows if x['plain']==p)
              for k in ('events','comparison','parity','silent')],flush=True)


def time_cuts(lib):
    rng=random.Random(328767)
    rows=[]
    for cpu in (0,1,52):
        os.sched_setaffinity(0,{cpu})
        for seed in (718,321,987):
            lib.init(seed)
            for rep in range(-3,21):
                for shape in rng.sample(SHAPES,len(SHAPES)):
                    r,t,w=shape
                    choices={p:(emit(shape,p,False)[0],idx) for idx,p in enumerate(['unsafe','private'])}
                    for h,plain in configs(shape):
                        if plain: continue
                        name,_,_,mode=cut(shape,h,False)
                        choices[h]=(name,mode)
                    row=dict(cpu=cpu,seed=seed,rep=rep,r=r,t=t,lanes=w,unsafe=0,private=0,h1=0,h2=0,h4='')
                    for label in rng.sample(list(choices),len(choices)):
                        name,mode=choices[label]
                        val=lib.timing(getattr(lib,name),*shape,mode,0,10)
                        assert val>0
                        row[label if isinstance(label,str) else 'h'+str(label)]=val
                    if rep>=0: rows.append(row)
    save('interval_rounds',rows)
    out=[]
    for r,t,w in SHAPES:
        arr=[x for x in rows if (x['r'],x['t'],x['lanes'])==(r,t,w)]
        blocks=[[x for x in arr if (x['cpu'],x['seed'])==(cpu,seed)]
                for cpu,seed in sorted({(x['cpu'],x['seed']) for x in arr})]
        assert len(blocks)==9 and all(len(b)==21 for b in blocks)
        for m in ['unsafe','private','h1','h2']+(['h4'] if r==4 else []):
            v=median(median(x[m] for x in b) for b in blocks)
            delta=[median(x[m]-x['private'] for x in b) for b in blocks]
            out.append(dict(r=r,t=t,lanes=w,mode=m,time=v,extra=median(delta),
                            wins=sum(x<0 for x in delta)))
            print(r,t,w,m,round(v,2),round(median(delta),2),out[-1]['wins'])
    save('interval_time',out)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Assertions required')
    os.sched_setaffinity(0,{0})
    lib=build()
    test(lib)
    time_cuts(lib)
