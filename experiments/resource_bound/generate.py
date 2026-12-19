"""Generate register-blocked FP64 contractions for a controlled scheduling experiment."""
from pathlib import Path

HERE=Path(__file__).resolve().parent
BUILD=HERE.parents[1]/'build/resource_bound'
M,N,K=96,96,128
TILES=[(1,1),(1,2),(2,2),(2,3),(2,4),(3,4),(4,1),(4,2)]
CHAINS=[1,2,4,6,8,12,16,24]


def emit(r,t,copies,probe,row_major,lanes=8):
    # System V AMD64: rdi=C, rsi=A or A transposed, rdx=B.
    g=r*t
    name=f'k_{r}_{t}_{copies}_{probe}'
    assert M%r==N%(lanes*t)==0 and copies*g+t+1<=32
    lines=['.p2align 6',f'.globl {name}',f'.type {name},@function',name+':',
           'xor eax,eax','xor r8d,r8d','1:', 'xor r9d,r9d','2:']
    for u in range(copies*g):
        lines.append(f'vxorpd zmm{u},zmm{u},zmm{u}')
    if row_major:
        lines+=[f'imul r10,r8,{8*K}', 'add r10,rsi']
    else:
        lines+=['lea r10,[rsi+r8*8]']
    lines+=[ 'lea r11,[rdx+r9]', f'mov ecx,{K}', '.p2align 5','3:']
    # The multiplier operands are trusted. Only the number of FMA chains changes.
    for j in range(t):
        lines.append(f'vmovapd zmm{copies*g+j},[r11+{8*lanes*j}]')
    for i in range(r):
        lines.append(f'vbroadcastsd zmm31,[r10+{8*i*(K if row_major else 1)}]')
        for j in range(t):
            for d in range(copies):
                lines.append(f'vfmadd231pd zmm{d*g+i*t+j},zmm31,zmm{copies*g+j}')
    lines += [f'add r10,{8 if row_major else 8*M}',f'add r11,{8*N}','dec ecx','jnz 3b']
    # Test-only variant: rcx is exhausted. r8 and r9 are zero on the first tile.
    if probe==1:
        lines+=['test r8,r8','jnz 4f','test r9,r9','jnz 4f',
                'mov ecx,1','kmovw k1,ecx','movabs rcx,0x3ff0000000000000',
                'vpbroadcastq zmm31,rcx','vaddpd zmm0{k1},zmm0,zmm31','4:']
    for u in range(g):
        if copies==2 and probe!=2:
            lines += [f'vcmppd k1,zmm{u},zmm{u+g},4','kortestw k1,k1','jnz 5f']
        lines.append(f'vmovapd [rdi+r9+{(u//t)*N*8+(u%t)*8*lanes}],zmm{u}')
    lines += [f'add r9,{8*lanes*t}', f'cmp r9,{8*N}', 'jb 2b',
              f'add rdi,{8*N*r}', f'add r8,{r}', f'cmp r8,{M}','jb 1b',
              'vzeroupper','ret','5:','mov eax,1','vzeroupper','ret',f'.size {name},.-{name}']
    return name,lines


def fma(c):
    name=f'f_{c}'
    lines=['.p2align 6', f'.globl {name}',f'.type {name},@function',name+':']
    for i in range(c):
        lines.append(f'vxorpd zmm{i},zmm{i},zmm{i}')
    lines+=['movabs rax,0x3ff0000000000000','vpbroadcastq zmm31,rax','.p2align 6','1:']
    for _ in range(8):
        for i in range(c):
            lines.append(f'vfmadd231pd zmm{i},zmm31,zmm31')
    lines+=['dec edi','jnz 1b','vzeroupper','ret',f'.size {name},.-{name}']
    return lines


def generate(row_major,paired=False):
    BUILD.mkdir(exist_ok=True,parents=True)
    asm=['.intel_syntax noprefix','.text']
    for lanes in ([8,4] if paired else [8]):
        block=[]
        for c in CHAINS:
            block+=fma(c)
        for r,t in TILES:
            for copies in (1,2):
                for probe in range(2 + int(copies==2 and row_major)):
                    _,lines=emit(r,t,copies,probe,row_major,lanes)
                    block+=lines
        if lanes==4:
            block=[x.replace('zmm','ymm').replace('k_','n_k_').replace('f_','n_f_') for x in block]
        asm+=block
    asm+=['.section .note.GNU-stack,"",@progbits']
    (BUILD/'tiles.S').write_text('\n'.join(asm)+'\n')
    (BUILD/'dims.h').write_text(f'#define M {M}\n#define N {N}\n#define K {K}\n#define ROW_MAJOR {int(row_major)}\n')
