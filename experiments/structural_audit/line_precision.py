"""Paired numerical audit of Pass-generated scaled updates. LLVM 15 / FP64."""
import ctypes as ct
import os
import random
import math

from audit import run, opt, save, ABFT, ROOT, checked
from domain import C,D,M,N,K,BUILD,compile_test,library


def compile_controls():
    # Same generated kernel and same decoder. Vary only the weight grid
    # and the omitted coordinate. The default library is centered+median.
    for name,flags in [('index',['-DATFT_LINE_UNCENTERED','-DATFT_LINE_OMIT_END']),
                       ('center',['-DATFT_LINE_OMIT_END']),
                       ('median',['-DATFT_LINE_UNCENTERED'])]:
        run('clang-15','-fPIC','-O3','-march=native','-I',ROOT/'include',
            *flags,'-c',ROOT/'runtime/atft_runtime.c','-o',name+'.o')
        run('clang-15','-O3','-ffp-contract=off','-fPIC','-shared',
            'line_test.ll','inject.c',name+'.o','-lm','-o',name+'.so')
    src = (BUILD/'ssa.ll').read_text()
    for tag,change in [('alias',('ptr noalias','ptr')),('contract',('fadd double','fadd contract double'))]:
        assert change[0] in src
        (BUILD/(tag+'.ll')).write_text(src.replace(*change))
        log = opt(tag,tag+'.ll',ABFT+['-atft-abft-line-repair','-atft-abft-line-detect-atol=1e-10'],os.devnull)
        assert 'ATFT_ABFT_LINE,bench_scaled,unsupported-replay' in log


def update(lib,old,a,b,beta,errors):
    delta=C.in_dll(lib,'delta')
    delta[:]=[errors.get(p,0) for p in range(M*N)]
    out=C(*old)
    stats=checked(lib,lambda:lib.bench_scaled(out,a,b,D(beta)))
    return out[:],stats


def reference(old,a,b,beta):
    out=[beta*x for x in old]
    for i in range(M):
        for j in range(N):
            for p in range(K):
                out[i*N+j] += a[i*K+p]*b[p*N+j]
    return out


def identical_transcripts():
    lib = library('line')
    def world(x):
        old=C()
        old[1],old[11],old[5],old[7]=2**54,-2**54,2**54,-2**54
        old[6]=x
        return old
    def encoded(old):
        ptr=ct.POINTER(D)
        rows,cols=(D*M)(),(D*(N+max(M,N)-1))()
        for f,buf in [(lib.atft_abft_pre_rowsum,rows),(lib.atft_abft_pre_line,cols)]:
            f.argtypes=[ptr,ct.c_int,ct.c_int,ct.c_long,ptr]
            f(old,M,N,N,buf)
        return bytes(rows)+bytes(cols)
    assert encoded(world(0))==encoded(world(1))==encoded(world(2))
    # For AB=0 and beta=1 the same observed matrix with middle 1 is
    # compatible with both a clean 1 and a corruption of 0 to 1.
    adaptive = library('adaptive')
    for x in (0,1):
        fault = {6:1-x}
        result,stats=update(lib,world(x),C(),C(),1,fault)
        assert result==world(1)[:] and stats==[9,0,0]
        result,stats=update(adaptive,world(x),C(),C(),1,fault)
        assert result==world(x)[:] and stats==[20,1-x,1-x]
    # The unchecked decoder previously wrote 0 to the clean output 3.
    for tag in ('line','rc','adaptive'):
        for y in (0,1):
            a,b=C(),C()
            a[3],b[1]=1,y
            out,stats=update(library(tag),world(2),a,b,1,{6:1-y})
            if tag=='adaptive':
                assert out==world(2+y)[:] and stats==[20,1-y,1-y]
            else:
                assert out==world(3)[:] and stats==[9,0,0]
    print('Same 13 binary64 words and same observation, distinct clean outputs verified')


def classify(out,stats,ref,errors):
    before=[x+errors.get(i,0) for i,x in enumerate(ref)]
    norm=lambda z:max(abs(x-y) for x,y in zip(z,ref))
    actual=norm(before)
    if not actual:
        assert out==ref and stats[1:]==[0,0]
        return 'unchanged'
    if not stats[2]:
        assert out==before
        return 'declined' if stats[1] else 'missed'
    assert stats[1:]==[1,1]
    return 'reduced' if norm(out)<actual/2 else 'bad_repair'


def ablation():
    rows=[]
    for tag in ('index','center','median','line'):
        lib=library(tag)
        for power in (40,41,42,43,44,45,46):
            rng=random.Random(4713)
            counts=dict(missed=0,declined=0,reduced=0,bad_repair=0,unchanged=0)
            for sample in range(1000):
                a,b,old=(C(*(rng.uniform(-1,1) for _ in range(20))) for _ in range(3))
                i,j=rng.randrange(M),rng.randrange(N)
                step=rng.randrange(1,N if sample%2 else M)
                q=i*N+(j+step)%N if sample%2 else ((i+step)%M)*N+j
                e={i*N+j:2.**-power,q:-2.**-power}
                out,stats=update(lib,old,a,b,.75,e)
                counts[classify(out,stats,reference(old,a,b,.75),e)]+=1
            assert counts['bad_repair']==0
            rows.append(dict(layout=tag,power=power,**counts))
        print(tag,'recoveries at 2^-40 through 2^-46:',[x['reduced'] for x in rows[-7:]])
    save('line_ablation',rows)


def equal_max():
    # Same M,N,K, same maxima, different row and column masses. With
    # d=5, k=3 and tolerance 1e-10, the sufficient mass cutoff is ~5267.
    lib=library('adaptive')
    for dense in (False,True):
        old=C(*([2048.]*(M*N if dense else 1)))
        a,b=C(*([1.]*20)),C(*([1.]*20))
        ref=reference(old,a,b,1.)
        for e in ({},{7:1.,9:-1.}):
            out,stats=update(lib,old,a,b,1.,e)
            assert stats==[20 if dense else 9,int(bool(e)),int(bool(e))]
            assert out==ref
    print('Equal maximum 2048: sparse=compact, dense=independent')


def stress():
    lib=library('adaptive')
    compact=library('line')
    rows=[]
    for scale in (2.**-10,1.,2.**8,2.**30):
        rng=random.Random(1107)
        counts=dict(compact=0,independent=0,missed=0,declined=0,reduced=0,
                    bad_repair=0,unchanged=0,over_target=0,missed_over_target=0,
                    compact_missed_over_target=0,compact_declined_over_target=0,
                    declined_over_target=0)
        for sample in range(1500):
            a,b=(C(*(rng.uniform(-1,1) for _ in range(20))) for _ in range(2))
            old=C(*(rng.uniform(-scale,scale) for _ in range(20)))
            beta=rng.choice([.75,-1.125,.125])
            ref=reference(old,a,b,beta)
            clean,stats=update(lib,old,a,b,beta,{})
            assert clean==ref and stats[1:]==[0,0]
            counts[{9:'compact',20:'independent'}[stats[0]]]+=1
            length,stride,start=(N,1,N*rng.randrange(M)) if sample%2 else (M,N,rng.randrange(N))
            mag=math.ldexp(1.,rng.randrange(-48,9))
            v=[rng.uniform(-mag,mag) for _ in range(length)]
            if sample%3==0: v[-1]=-sum(v[:-1])
            if sample%3==1: v[1:]=[0.]*(length-1)
            e={start+t*stride:x for t,x in enumerate(v)}
            out,stats=update(lib,old,a,b,beta,e)
            counts[classify(out,stats,ref,e)]+=1
            baseline,b_stats=update(compact,old,a,b,beta,e)
            kind=classify(baseline,b_stats,ref,e)
            assert kind!='bad_repair'
            if stats[0]==9: assert baseline==out and b_stats==stats
            if max(abs((ref[p]+x)-ref[p]) for p,x in e.items())>1e-10:
                counts['over_target']+=1
                counts['missed_over_target']+=int(not stats[1])
                counts['declined_over_target']+=int(stats[1] and not stats[2])
                counts['compact_missed_over_target']+=int(kind=='missed')
                counts['compact_declined_over_target']+=int(kind=='declined')
        print('scale',scale,counts)
        assert counts['bad_repair']==counts['missed_over_target']==0
        rows.append(dict(scale=scale,**counts))
    assert rows[0]['compact'] and rows[-1]['independent']
    save('line_dispatch',rows)


if __name__=='__main__':
    for key in ['ATFT_ABFT_COLCHECK','ATFT_ABFT_KAPPA']:
        os.environ.pop(key,None)
    compile_test()
    compile_controls()
    identical_transcripts()
    equal_max()
    ablation()
    stress()
