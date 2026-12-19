"""Compile with LLVM 15. Inject only between the update and the emitted check."""
import csv
import ctypes as ct
import os
import random
import re

from audit import ABFT, DMR, ROOT, HERE, checked, run, opt
import audit
from line_bound import lines, verify

BUILD = ROOT/'build/line_audit'
M, N, K = 4, 5, 3
D = ct.c_double
C = D*(M*N)
NEGATIVE = dict(shortinit='init-count', maskinit='conditional-init',
                skipk='conditional-update', masked='conditional-update',
                shift='input-origin')


def compile_test():
    audit.BUILD = BUILD
    BUILD.mkdir(parents=True, exist_ok=True)
    run('cmake', '-S', ROOT, '-B', '.', '-DLLVM_DIR='+run('llvm-config-15','--cmakedir').stdout.strip(),
        '-DCMAKE_C_COMPILER=clang-15', '-DCMAKE_CXX_COMPILER=clang++-15')
    run('cmake','--build','.', '--target','AdaptiveFTPass','atft_rt','-j2')
    run('clang-15','-O0','-Xclang','-disable-O0-optnone','-ffp-contract=off',
        '-emit-llvm','-S', HERE/'domain.c','-o','raw.ll')
    run('opt-15','-passes=sroa,mem2reg,loop-simplify','-S','raw.ll','-o','ssa.ll')
    (BUILD/'inject.c').write_text("""
    double delta[20];
    int restore_a=-1, restore_b=-1;
    void inject(double *c, double *a, double *b) {
        for (int p=0; p<20; p++) c[p]+=delta[p];
        if (restore_a>=0) a[restore_a]-=1;
        if (restore_b>=0) b[restore_b]-=1;
    }
    """)
    for tag, flags in [('generic',DMR+['-atft-abft-line-repair']),
                       ('rc',['-atft-abft-colcheck']), ('line',['-atft-abft-line-repair']),
                       ('adaptive',['-atft-abft-line-repair','-atft-abft-line-detect-atol=1e-10'])]:
        log = opt(tag,'ssa.ll',ABFT+flags,tag+'.ll')
        (BUILD/(tag+'.log')).write_text(log)
        for name, reason in NEGATIVE.items():
            assert f'ATFT_ABFT_SKIP,bench_{name},{reason}' in log
            assert f'ATFT_ABFT_INSERTED,bench_{name},' not in log
            if tag=='generic':
                assert f'ATFT_DMR_GENERIC,bench_{name},' in log
        ir = (BUILD/(tag+'.ll')).read_text()
        assert 'call void @atft_abft_check_matrix_const_rc(' in ir
        assert 'call void @atft_abft_pre_copy(' not in ir
        if tag!='generic':
            if tag=='adaptive':
                assert 'ATFT_ABFT_LINE,bench_scaled,adaptive' in log
                assert 'call ptr @atft_abft_pre_adaptive(' in ir
            if tag=='line':
                assert '@atft_abft_scratch(i32 3, i64 9)' in ir
            # Use actual operands from each check call. A and B can be
            # restored here after a faulty input was used for the product.
            pattern = r'(?m)^  call void @atft_abft_(?:check_matrix_const_rc|post_gemm_line|post_gemm_rc|post_adaptive)\((ptr %\d+, ptr %\d+, ptr %\d+),'
            ir, count = re.subn(pattern,lambda m: '  call void @inject('+m[1]+')\n'+m[0],ir)
            assert count==2
            ir += '\ndeclare void @inject(ptr, ptr, ptr)\n'
        (BUILD/(tag+'_test.ll')).write_text(ir)
        run('opt-15','-passes=verify','-disable-output',tag+'_test.ll')
        run('clang-15','-O3','-ffp-contract=off','-fPIC','-shared',tag+'_test.ll','inject.c',
            '-Wl,--whole-archive','libatft_rt.a','-Wl,--no-whole-archive','-lm','-o',tag+'.so')


def library(tag):
    lib = ct.CDLL(str(BUILD/(tag+'.so')))
    lib.atft_abft_set(1,1)
    return lib


def clean():
    lib = library('generic')
    a,b = C(*range(1,14)),C(*([2]*15))
    for name in ['full',*NEGATIVE]:
        out = C(*([7]*20))
        counts = checked(lib, lambda: getattr(lib,'bench_'+name)(out,a,b))
        for i in range(M):
            for j in range(N):
                initial = 7 if (name=='shortinit' and j==4 or name=='maskinit' and i==j) else 0
                expect = sum(2*a[3*i+k+(name=='shift')] for k in range(K)
                             if not (name=='skipk' and k==1 or name=='masked' and i==j))
                assert out[5*i+j]==initial+expect, (name,i,j,out[:])
        assert counts==([9,0,0] if name=='full' else [0,0,0])
    print('Clean outputs: full and all five DMR fallbacks correct')


def exhaustive(tag, scaled):
    lib = library(tag)
    delta = C.in_dll(lib,'delta')
    a,b = C(*range(1,14)),C(*range(-7,8))
    old = list(range(-10,10))
    def call():
        if scaled: lib.bench_scaled(out,a,b,D(-2))
        else: lib.bench_full(out,a,b)
    out = C(*old)
    assert checked(lib,call)==[9,0,0]
    expected = out[:]
    seen = set()
    repaired = 0
    for axis, idx, v in lines(M,N):
        e = [0]*20
        for t,x in enumerate(v):
            e[5*idx+t if axis=='row' else 5*t+idx] = x
        if tuple(e) in seen: continue
        seen.add(tuple(e))
        delta[:] = e
        out = C(*old)
        fix = tag=='line' or not scaled or sum(v)!=0
        assert checked(lib,call)==[9,1,int(fix)], (tag,scaled,axis,idx,v)
        assert out[:]==[x+(0 if fix else y) for x,y in zip(expected,e)]
        repaired += fix
    print(f'{tag} scaled={scaled}: {len(seen)} detected, {repaired} repaired, '
          f'{len(seen)-repaired} declined without mutation')
    # Detection only. A 2x2 checkerboard is outside the line model and
    # invisible to both ordinary sums. Two diagonal errors must not be
    # counted as a repair. The extra sketch is consulted only after a flag.
    for repair,positions,counts in [(0,{0:1,1:-1},[9,1,0]),
                                    (1,{0:1,1:-1,5:-1,6:1},[9,0,0]),
                                    (1,{0:1,6:1},[9,1,0])]:
        lib.atft_abft_set(1,repair)
        out = C(*old)
        delta[:] = [positions.get(i,0) for i in range(20)]
        assert checked(lib,call)==counts
        assert out[:]==[x+y for x,y in zip(expected,delta)]
    delta[:] = [0]*20
    if tag!='line': return
    # One reused input differs during the multiplication, then the
    # independent checker sees the trusted value. Include cancelling lines.
    for operand, array, length in [('a',a,12),('b',b,15)]:
        location = ct.c_int.in_dll(lib,'restore_'+operand)
        for p in range(length):
            out = C(*old)
            array[p] += 1
            location.value = p
            assert checked(lib,call)==[9,1,1]
            assert out[:]==expected
        location.value = -1
    print('All 27 single-input perturbations recovered')


def polybench():
    source = BUILD.parent/'benchmarks_ssa.ll'
    if not source.exists():
        print('Optional PolyBench test skipped: no benchmarks_ssa.ll')
        return
    log = opt('line',source,ABFT+['-atft-abft-line-repair'],'bench.ll')
    (BUILD/'bench.log').write_text(log)
    run('llvm-extract-15','--func=bench_pb_gemm','-S','bench.ll','-o','gemm.ll')
    ir = (BUILD/'gemm.ll').read_text()
    hook = r'(?m)^  call void @atft_abft_post_gemm_line\((ptr %\d+),'
    ir, hits = re.subn(hook,lambda m: '  call void @pair('+m[1]+')\n'+m[0],ir)
    assert hits==1
    (BUILD/'pair.ll').write_text(ir+'\ndeclare void @pair(ptr)\n')
    (BUILD/'pair.c').write_text("""
    int first=-1, last=-1;
    void pair(double *c) {
        if (first>=0) { c[first]+=1; c[last]-=1; }
    }
    """)
    run('opt-15','-passes=verify','-disable-output','pair.ll')
    run('clang-15','-O3','-ffp-contract=off','-fPIC','-shared','pair.ll','pair.c',
        'libatft_rt.a','-lm','-o','pair.so')
    lib = library('pair')
    first,last = (ct.c_int.in_dll(lib,key) for key in ('first','last'))
    for m,n,k in [(17,53,31),(53,17,31),(64,64,64)]:
        def values(l):
            return (D*l)(*(i%7-3 for i in range(l)))
        a,b,old = values(m*k),values(k*n),values(m*n)
        expected = [-2*old[i*n+j]+3*sum(a[i*k+p]*b[p*n+j] for p in range(k))
                    for i in range(m) for j in range(n)]
        def execute():
            lib.bench_pb_gemm(m,n,k,D(3),D(-2),a,b,out)
        pairs = [(-1,-1)]+[(i*n,i*n+n-1) for i in range(m)]+[(j,(m-1)*n+j) for j in range(n)]
        for first.value,last.value in pairs:
            out = values(m*n)
            assert checked(lib,execute)==[m+n,int(first.value>=0),int(first.value>=0)]
            assert out[:]==expected
        print(f'PolyBench GEMM {m}x{n}x{k}: clean and {m+n} cancelling pairs correct')


def floating():
    lib = library('line')
    delta = C.in_dll(lib,'delta')
    sweep = []
    for p in (0,32,38,40,42,44,46):
        rng = random.Random(4713)
        amp = 2.**(-p)
        missed = declined = recovered = 0
        worst = 0.0
        for _ in range(500):
            a,b,old = (C(*(rng.uniform(-1,1) for _ in range(20))) for _ in range(3))
            out = C(*old)
            def call(): lib.bench_scaled(out,a,b,D(0.75))
            delta[:] = [0]*20
            assert checked(lib,call)==[9,0,0]
            ref = out[:]
            row = rng.randrange(M)
            out = C(*old)
            delta[5*row],delta[5*row+2] = amp,-amp
            _, flagged, fixed = checked(lib,call)
            err = max(abs(x-y) for x,y in zip(ref,out))
            if fixed:
                assert flagged and err < amp/2, (p,err)
                recovered += 1
                worst = max(worst,err)
            else:
                assert out[:] == [x+y for x,y in zip(ref,delta)] and err>0
                if flagged: declined += 1
                else: missed += 1
        if p==0: assert recovered==500 and worst < 1e-12
        sweep.append(dict(amplitude=amp, missed=missed, flagged_only=declined,
                          recovered=recovered, max_recovered_error=worst if recovered else ''))
        print(f'2^-{p}: {missed} missed, {declined} declined, {recovered} recovered')
    with (BUILD/'line_fp64.csv').open('w', newline='') as stream:
        w = csv.DictWriter(stream, fieldnames=sweep[0],lineterminator='\n')
        w.writeheader()
        w.writerows(sweep)


if __name__=='__main__':
    for key in ['ATFT_ABFT_COLCHECK','ATFT_ABFT_KAPPA']:
        os.environ.pop(key,None)
    verify(M,N)
    compile_test()
    clean()
    for config in [('rc',False),('rc',True),('line',True)]:
        exhaustive(*config)
    floating()
    polybench()
