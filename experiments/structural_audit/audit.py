"""From clean C reductions to verified LLVM IR and native execution, LLVM 15."""
import csv
import ctypes as ct
import os
import random
import statistics
import subprocess
from pathlib import Path
from time import perf_counter_ns

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = ROOT / 'build/structural_audit'
OLD = 'e27f0d01119d09f6cf5b0dcd3b59e3c18037d166'
DIMS = dict(square=(64,64,64), short_m=(4,256,256), short_n=(256,4,256),
            short_k=(256,256,4), boundary=(24,24,24))
VALUES = dict(mul=48, swap=48, scale=240, add=40, bias=88, two=1680)
ABFT = ['-atft-abft-insert','-atft-abft-ext']
DMR = ['-atft-dmr-generic','-atft-layer-exclusive']
R = 8  # illustrative *entry* budget, selected before timing
POLICIES = dict(old=ABFT, new=ABFT, native=DMR+['-atft-dmr-no-inject'],
                check=ABFT+DMR, dmr=DMR, gate=ABFT+DMR+[f'-atft-abft-min-gemm-reuse={R}'])


def run(*cmd):
    p = subprocess.run(cmd, cwd=BUILD, text=True, capture_output=True)
    if p.returncode:
        raise RuntimeError(p.stderr[-3000:])
    return p


def save(name, rows):
    BUILD.mkdir(parents=True, exist_ok=True)
    with (BUILD/(name+'.csv')).open('w',newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=rows[0],lineterminator='\n')
        w.writeheader()
        w.writerows(rows)


def build():
    BUILD.mkdir(exist_ok=True,parents=True)
    run('cmake','-S',ROOT,'-B','.', '-DLLVM_DIR='+run('llvm-config-15','--cmakedir').stdout.strip(),
        '-DCMAKE_CXX_COMPILER=clang++-15','-DCMAKE_C_COMPILER=clang-15')
    run('cmake','--build','.', '--target','AdaptiveFTPass','atft_rt','-j2')
    src = run('git','-C',ROOT,'show',OLD+':passes/AdaptiveFTPass.cpp').stdout
    (BUILD/'old.cpp').write_text(src)
    run('clang++-15','-std=c++17','-fno-rtti','-fPIC','-shared','-I',
        run('llvm-config-15','--includedir').stdout.strip(), 'old.cpp','-o','baseline.so')
    run('clang-15','-O0','-Xclang','-disable-O0-optnone','-ffp-contract=off',
        '-emit-llvm','-S', HERE/'reduction.c','-o','raw.ll')
    run('opt-15','-passes=sroa,mem2reg,loop-simplify','-S','raw.ll','-o','ssa.ll')


def opt(tag, src, flags, out):
    plugin = 'baseline.so' if tag=='old' else 'libAdaptiveFTPass.so'
    return run('opt-15','-load-pass-plugin=./'+plugin,'-passes=adaptive-ft,verify',
               '-atft-mode=native',*flags,'-S',src,'-o',out).stderr


def compile_modes():
    libs,logs = {},{}
    for tag,flags in POLICIES.items():
        logs[tag] = opt(tag,'ssa.ll',flags,tag+'.ll')
        (BUILD/(tag+'.log')).write_text(logs[tag])
        run('clang-15','-O3','-march=native','-ffp-contract=off','-shared','-fPIC',
            tag+'.ll','-Wl,--whole-archive','libatft_rt.a','-Wl,--no-whole-archive','-lm','-o',tag+'.so')
        lib = libs[tag] = ct.CDLL(str(BUILD/(tag+'.so')))
        lib.atft_abft_set(1,1)
    bench = BUILD.parent/'benchmarks_ssa.ll'
    if bench.exists():
        records=[]
        for tag in ('old','new'):
            log = opt(tag,bench,ABFT,os.devnull)
            assert 'ATFT_ABFT_PARTIAL' not in log
            records.append([s for s in log.splitlines() if s.startswith('ATFT_ABFT_INSERTED,')])
        assert records[0] and records[0]==records[1]
        save('regression',[dict(old=s,new=t) for s,t in zip(*records)])
        print('Existing insertions unchanged:',len(records[0]))
    return libs,logs


def kernel(lib,name,m,n,k):
    buf = lambda l: ct.c_double*l
    a,b,z = buf(m*k)(),buf(k*n)(),buf(m*n)()
    for i in range(len(a)): a[i]=2
    for i in range(len(b)): b[i]=3
    f=getattr(lib,'bench_'+name)
    f.restype=None
    args=(z,a,b,ct.c_double(5),ct.c_double(7))
    return lambda: f(*args),z


def checked(lib,call):
    stats=(ct.c_uint64*3).in_dll(lib,'g_atft_abft')
    before=list(stats)
    call()
    return [x-y for x,y in zip(stats,before)]


def semantics(libs,logs):
    rows=[]
    for name,expected in VALUES.items():
        for tag in ('old','new','gate'):
            call,z=kernel(libs[tag],name,8,8,8)
            count,flagged,repaired=checked(libs[tag],call)
            wrong=sum(x!=expected for x in z)
            bad=name in ('add','bias','two')
            assert wrong==(64 if tag=='old' and bad else 0)
            assert repaired==flagged==(8 if wrong else 0)
            dmr=f'ATFT_DMR_GENERIC,bench_{name},' in logs[tag]
            if tag=='new': assert count==(0 if bad else 8)
            if tag=='gate' and bad: assert dmr
            rows.append(dict(name=name,policy=tag,correct=expected,first=z[0],wrong=wrong,
                             checks=count,flagged=flagged,repaired=repaired,generic=dmr))
    save('semantics',rows)
    lib=libs['gate']
    for name in ['dynamic','mixed']:
        assert f'ATFT_DMR_GENERIC,bench_{name},' in logs['gate']
    assert 'decision=unknown' in logs['gate'] and 'ATFT_ABFT_PARTIAL,bench_mixed' in logs['gate']
    buf=ct.c_double*4096
    a,b,z,d=buf(*([2]*4096)),buf(*([3]*4096)),buf(),buf()
    lib.bench_dynamic(z,a,b,32)
    assert set(z[:32*64])=={384}
    lib.bench_mixed(z,a,b,d)
    assert set(z[:24*24])=={144} and set(d[:64])=={48}


def witnesses(lib):
    # Single answer transcript for all three lower bounds. Changing A or B
    # means a different *clean input* with one wrong candidate output.
    verify=lib.atft_abft_check_matrix_const
    ptr=ct.POINTER(ct.c_double)
    verify.argtypes=[ptr]*3+[ct.c_int]*3+[ct.c_long]*3+[ct.c_double]*2
    verify.restype=None
    rows=[]
    for m,n,k in [(2,3,4),(8,8,8),(4,16,16),(16,4,16),(16,16,4)]:
        a=(ct.c_double*(m*k))(*([1]*k))
        b=(ct.c_double*(k*n))(*[int(j%n==0) for j in range(k*n)])
        z=(ct.c_double*(m*n))(k)
        def call():
            verify(z,a,b,m,n,k,n,k,n,1.,0.)
        assert checked(lib,call)==[m,0,0]
        for source,x in [('A',a),('B',b),('C',z)]:
            for idx in range(len(x)):
                x[idx]+=1
                pos={'A':(idx//k)*n,'B':idx%n,'C':idx}[source]
                true=[0.]*(m*n)
                true[0]=k
                if source!='C':
                    true[pos]+=1
                assert [i for i in range(m*n) if z[i]!=true[i]]==[pos]
                # Independently evaluate the product, with exact small integers.
                assert all(sum(a[i*k+t]*b[t*n+j] for t in range(k))==true[i*n+j]
                           for i in range(m) for j in range(n))
                assert checked(lib,call)==[m,1,1]
                assert list(z)==true
                if source!='C':
                    x[idx]-=1
                    z[pos]-=1
            rows.append(dict(m=m,n=n,k=k,source=source,neighbors=len(x),
                             single_wrong=len(x),flagged=len(x),repaired=len(x)))
    save('witnesses',rows)


def benchmark(libs,logs):
    rng=random.Random(190312)
    rows,summary=[],[]
    for name,(m,n,k) in DIMS.items():
        updates=m*n*k
        reads=m*k+n*k+m*n
        ok=updates>=R*reads
        decision='admit' if ok else 'below-budget'
        assert f'bench_{name},m={m},n={n},k={k},entries={reads},updates={updates},min={R},decision={decision}' in logs['gate']
        assert (f'ATFT_DMR_GENERIC,bench_{name},' in logs['gate'])!=ok
        funcs={}
        for tag in ('native','check','dmr','gate'):
            call,z=kernel(libs[tag],name,m,n,k)
            count,flagged,repaired=checked(libs[tag],call)
            assert set(z)=={6*k} and flagged==repaired==0
            assert count==(m if tag=='check' or (ok and tag=='gate') else 0)
            funcs[tag]=call
        batch=max(10,3000000//updates)
        for r in range(-4,31):
            row=dict(shape=name,rep=r)
            for tag in rng.sample(list(funcs),len(funcs)):
                call=funcs[tag]
                start=perf_counter_ns()
                for _ in range(batch): call()
                row[tag]=(perf_counter_ns()-start)/(batch*1000)
            if r>=0: rows.append(row)
        med={t:statistics.median(row[t] for row in rows if row['shape']==name) for t in funcs}
        summary.append(dict(shape=name,m=m,n=n,k=k,updates=updates,entries=reads,
                            reuse=updates/reads,decision=decision,**med))
        print(summary[-1])
    save('rounds',rows)
    save('dispatch',summary)


if __name__=='__main__':
    if not __debug__: raise RuntimeError('Enable assertions')
    for key in list(os.environ):
        if key.startswith('ATFT_'): del os.environ[key]
    build()
    libs,logs=compile_modes()
    os.sched_setaffinity(0,{min(os.sched_getaffinity(0))})
    semantics(libs,logs)
    witnesses(libs["new"])
    benchmark(libs,logs)
