"""Register-level DMR with independently reloadable A and B operands."""
from pathlib import Path
import subprocess
import ctypes as ct

HERE=Path(__file__).resolve().parent
BUILD=HERE.parents[1]/'build/sharing_bound'
M,N,K=96,96,128
# rows, vector columns, FP64 lanes
SHAPES=[(4,2,8),(2,2,8),(4,2,4),(2,4,4)]
# (independent loads of A, independent loads of B, final-use taps)
POLICIES={'unsafe':(0,0,0),'private':(1,1,0),'pair_rows':(1,0,1),
          'pair_cols':(0,1,1),'square':(0,0,1)}
ORDER=list(POLICIES)


def emit(shape,policy,inject,*,single=False,reload_a=False):
    r,t,w=shape
    g=r*t
    a,b,tap=POLICIES[policy]
    if single:
        assert policy=='unsafe'
    if reload_a: assert single
    copies=1 if single else 2
    # ABI: C, A, B, signature, event, remaining K, mask (on stack)
    z='zmm' if w==8 else 'ymm'
    name=f'tile_{r}_{t}_{w}_{policy}_{int(inject)}'
    if single: name+='_single'
    if reload_a: name+='_reload'
    assert 2*g+(1+b)*t+1+a<=31
    assert M%(2*r)==N%(2*w*t)==0
    lines=['.p2align 6',f'.globl {name}',f'.type {name},@function',name+':']
    add=lines.append
    events=[]
    def event(kind,block,copy,reg):
        if not inject: return
        idx=len(events)
        events.append((kind,block,copy,reg))
        lines.extend(['cmp eax,r9d','jne 9f',f'cmp r8d,{idx}','jne 9f',
                      f'vpxorq {z}{reg},{z}{reg},[r10]','9:'])
    if inject: add('mov r10,QWORD PTR [rsp+8]')
    if tap: add(f'vmovapd {z}31,[rcx]')
    for u in range(copies*g): add(f'vxorpd {z}{u},{z}{u},{z}{u}')
    lines.extend([f'mov eax,{K}', '.p2align 5','1:'])
    for j in range(t):
        for d in range(1+b):
            add(f'vmovapd {z}{2*g+j+d*t},[rdx+{8*w*j}]')
    for i in range(r):
        for d in range(1+a):
            add(f'vbroadcastsd {z}{29+d},[rsi+{8*i*K}]')
        for j in range(t):
            if reload_a and j:
                add(f'vbroadcastsd {z}29,[rsi+{8*i*K}]')
            for d in range(copies):
                u=d*g+i*t+j
                ar=29+a*d
                br=2*g+j+b*d*t
                assert br<29
                if inject and i==j==d==0 and not a and not single:
                    lines.extend(['cmp eax,r9d','jne 9f','cmp r8d,900','jne 9f',
                                  f'vpxorq {z}{ar},{z}{ar},[r10]','9:'])
                event('A',i,d,ar)
                event('B',j,d,br)
                add(f'vfmadd231pd {z}{u},{z}{ar},{z}{br}')
            # Negative control: restore the corrupted A after one FMA pair.
            if inject and i==j==0 and not a and not single:
                lines.extend(['cmp eax,r9d','jne 9f','cmp r8d,900','jne 9f',
                              f'vpxorq {z}{ar},{z}{ar},[r10]','9:'])
        if tap and not a:
            add(f'vpxorq {z}31,{z}31,{z}29')
    if tap and not b:
        for j in range(t):
            add(f'vpxorq {z}31,{z}31,{z}{2*g+j}')
    lines.extend(['add rsi,8',f'add rdx,{8*N}','dec eax','jnz 1b'])
    if tap: add(f'vmovapd [rcx],{z}31')
    for u in range(g):
        event('C',u,0,u)
        if not single:
            event('C',u,1,u+g)
            lines.extend([f'vcmppd k1,{z}{u},{z}{u+g},4','kortestw k1,k1','jnz 2f'])
        add(f'vmovapd [rdi+{8*((u//t)*N+w*(u%t))}],{z}{u}')
    lines.extend(['vzeroupper','ret','2:','mov eax,1','vzeroupper','ret',
                  f'.size {name},.-{name}'])
    return name,lines,events


def build():
    BUILD.mkdir(exist_ok=True,parents=True)
    asm=['.intel_syntax noprefix','.text']
    for shape in SHAPES:
        for policy in ORDER:
            for i in (False,True):
                asm+=emit(shape,policy,i)[1]
    return compile_asm(asm, 'share')


def compile_asm(asm,tag):
    asm.append('.section .note.GNU-stack,"",@progbits')
    (BUILD/(tag+'.S')).write_text('\n'.join(asm)+'\n')
    (BUILD/'dims.h').write_text(f'#define M {M}\n#define N {N}\n#define K {K}\n')
    subprocess.run(['clang-15','-std=c11','-O3','-march=native','-ffp-contract=off',
                    '-Wall','-Werror',*(['-DINTERVAL'] if tag=='cut' else []),'-shared','-fPIC','-I.',HERE/'bench.c',
                    (tag+'.S'),'-o',(tag+'.so')],cwd=BUILD,check=True)
    lib=ct.CDLL(str(BUILD/(tag+'.so')))
    ptr,i=ct.c_void_p,ct.c_int
    for key,args,res in [('init',[i],None),('fault',[ptr]+[i]*7,i),
                         ('timing',[ptr]+[i]*6,ct.c_double)]:
        f=getattr(lib,key)
        f.argtypes,f.restype=args,res
    return lib
