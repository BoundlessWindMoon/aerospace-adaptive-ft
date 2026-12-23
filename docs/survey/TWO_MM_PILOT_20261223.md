# 任务容差怎样接入现有编译器 · 2MM 的第一轮对照

2026-12-23 · [任务容差分组推导](OUTPUT_TOLERANCE_20261223.md) · [2MM 的校验位置](PROTECTION_PLACEMENT_20261223.md) · [原有快照实验](../REGION_SHADOW.md)

第一步先确定哪些问题移动原有检查就能解决。仅在临时的编译器输出副本中做实验。没有修改 Pass、运行时、原有实验数据或默认保护策略。

## 现有方案在何处失效

沿用[已有的 2MM 输入构造](../../experiments/structural_audit/region_shadow.c#L66)，FP64，$T=\alpha AB$，$D=\beta D_0+TC$。$T$ 为 16×4，$D$ 为 16×16。仅将 $D$ 计为交付结果。本实验的失败判据是相对无故障输出的 Frobenius 范数误差超过 1% 或出现非有限数。每个输入、每个位置各有 4,096 次事件，分别翻转 $T$ 的 64 个元素的每一位。常规输入有 580 次超限，相消输入有 1,008 次超限。关闭局部修复，观察首次输出和 ABFT、DMR 任一告警。

| 翻转时刻 | 常规输入原版漏检 | 常规输入后移漏检 | 相消输入原版漏检 | 相消输入后移漏检 |
|---|---:|---:|---:|---:|
| 0 · 原第一道检查之前 | 0 | 0 | 160 | 160 |
| 1 · 保存旧 D 后，后移检查之前 | 540 | 0 | 992 | 160 |
| 2 · 后移检查之后，第二段计算之前 | 540 | 540 | 992 | 992 |

原版使用现成的 `snapshot.ll`。后移版只把 `atft_abft_check_matrix_const` 从第一段末尾移到 `atft_abft_pre_region` 之后。位置 1 和 2 是刻意夹住后移检查的两个注错点，原版两处之间没有这次检查。各版本同一事件的最终输出按位一致，非有限数统一编码后比较。这些位置的事件数不能代表物理暴露时间，也不宜等权相加估计在轨概率。

- **可见性。** 位置 2 的错误发生在两种版本验证完 $T$ 后。第二次乘法和它的检查器可能共同读到同一份坏 $T$。需要研究从上游保存独立投影并在消费后复核，或在实际读取时取得独立信息。
- **数值分辨能力。** 位置 1 后移版在相消输入仍漏掉 160 次，全部在 $T$ 第 1 列。将现有运行时的 $\kappa$ 从 32 调到 1 后仍漏 80 次，保持 $\kappa=32$ 且为第一段启用双向校验时漏 144 次。这两个附加对照是独立运行的。相消构造中 $C$ 只有第 1 行非零，其他列的错误难以影响有限的最终结果。不能将这列写成固定规则。
- **无害报警。** 位置 1 后移版，常规输入原门限对未超限翻转报警 2,020 次，收紧到 $\kappa=1$ 后为 2,260 次。这些是有故障、结果仍在任务容差内的事件。两版干净输入均未报警。是否有重算收益取决于实际故障频率。

## 第一轮拟交付什么

1. 在[矩阵匹配逻辑](../../passes/AdaptiveFTPass.cpp#L1671)中先保留生产者、消费者、下标、系数及数据版本，再决定对每个写回生成哪些检查。当前零初始化走 `atft_abft_check_matrix_const`，已有的 `atft-abft-line-detect-atol` 只作用于另一条符合条件的更新路径。复用分析和运行时算子需要明确这个差别。
2. 用任务声明确定交付的缓冲区和误差度量。若调用者还会使用 $T$，或发生未证明安全的别名写，禁止据此删去原来的局部检查。编译器先为可证明的链生成候选，运行时只取得无法静态确定的量。
3. 对 $T$ 的单元素扰动，后段精确时，$D$ 的 Frobenius 偏差为 $|\delta|\,\Vert C_{k,:}\Vert_2$。若能给出实际浮点输出偏差上界 $d$，以本次观测的 $D'$ 范数的保守下界 $L>0$ 检查 $(1+\epsilon)d\le\epsilon L$ 就足以证明相对误差合格。该判据发生在得到 $D'$ 后，必须保证结果尚未交付且可恢复。若希望提前分组，需要独立可靠的尺度下界，或预生成候选并在运行时复核。不得读取无故障输出作决策。一般浮点情形仍需纳入两段乘法和参考路径的舍入。
4. 对照原版、移动检查、位级摘要保护存储、固定混合、全量独立复算和按任务要求自动生成的方案。把生产期间的计算错与生产后存储错分开。加入稠密相消、改变位置的输入、左右因子交换和 3MM。只接受同等要求和覆盖条件下的时间收益，计入取数、决策、无故障执行与告警恢复。版本稳定后再给原轨道选档器实测成本和剩余风险。

<details>
<summary>本次临时对照的完整复核脚本</summary>

在仓库根目录运行以下 Python 3 代码。需要 LLVM/Clang 15 以及[快照实验](../../experiments/structural_audit/region_shadow.py)生成的 `build/region/shadow/snapshot.ll` 和 `build/region/libatft_rt.a`。脚本按这份 IR 定位两个插入点，重建后若参数编号改变须重新核对。编号只用于注错实验。脚本以源代码中的 `cancel` 标识输入组，以 `site` 标识时刻。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import subprocess,os
os.environ["TMPDIR"]=str(Path.cwd())
ir=Path("build/region/shadow/snapshot.ll").read_text()
check=next(line for line in ir.splitlines(keepends=True) if 'tail call void @atft_abft_check_matrix_const(ptr %6,' in line)
cons=next(line for line in ir.splitlines(keepends=True) if 'tail call ptr @atft_abft_pre_region(ptr %10, i32 %smax, i32 %smax6' in line)
assert ir.count(check)==ir.count(cons)==1 and ir.index(check)<ir.index(cons)
csrc=r'''
#include "region_shadow.c"
#include <stdio.h>
static int where=-1;
void inject_t(double *p,int when){
   assert(p==tmp);
   if (when==where) p[pos]=flip(p[pos]);
}
int main(void){
    atft_abft_set(1,0);
    for (int cx=0;cx<2;++cx){
        where=-1;
        prepare(TWO_MM,16,4,cx);
        long double base=0;
        for(int i=0;i<n*n;++i) base+=(long double)ref[i]*ref[i];
        assert(base>0);
        for(where=0;where<=2;++where){
            int events=0, bad=0, misses=0, nuisance=0, warning=0, countcol[4]={0};
            for(pos=0;pos<n*k;++pos){
                for(int bit=0;bit<64;++bit){
                    memcpy(out,old,bytes());
                    uint64_t flags=g_atft_abft.flagged;
                    mask=UINT64_C(1)<<bit;
                    fired=0;
                    execute();
                    assert(fired==1);
                    int dmr=atft_dmr_take_flag();
                    int alarm=dmr||g_atft_abft.flagged!=flags;
                    long double delta=0;
                    for (int i=0;i<n*n;++i){
                        long double diff=(long double)out[i]-ref[i];
                        delta+=diff*diff;
                    }
                    int severe=!isfinite(delta)||delta>0.0001L*base;
                    ++events;bad+=severe;warning+=alarm;nuisance+=alarm&&!severe;
                    if(severe&&!alarm){++countcol[pos%k];++misses;}
                    for(int i=0;i<n*n;++i) {
                      uint64_t bits;memcpy(&bits,&out[i],8);
                      if(!isfinite(out[i]))bits=UINT64_MAX;
                      fwrite(&bits,8,1,stdout);
                    }
                }
            }
            fprintf(stderr,"cancel=%d site=%d total=%d bad=%d alarms=%d missed=%d harmless_alarm=%d cols=%d,%d,%d,%d\n",cx,where,events,bad,warning,misses,nuisance,countcol[0],countcol[1],countcol[2],countcol[3]);
        }
    }
}
'''
with TemporaryDirectory(dir=Path.cwd()) as t:
    p=Path(t)
    src=p/'kernel.ll'
    c=p/'test.c';c.write_text(csrc)
    exe=p/'test'
    for moved in [False,True]:
        ir2=ir.replace(check,'  call void @inject_t(ptr %6, i32 0)\n'+('' if moved else check))
        ir2=ir2.replace(cons,cons+'  call void @inject_t(ptr %6, i32 1)\n'+(check if moved else '')+'  call void @inject_t(ptr %6, i32 2)\n')
        src.write_text(ir2+'\ndeclare void @inject_t(ptr, i32)\n')
        subprocess.run(['opt-15','-passes=verify','-disable-output',src],check=True)
        subprocess.run(['clang-15','-O3','-ffp-contract=off','-march=native',src,c,'-Iinclude','-Ibenchmarks','-Iexperiments/structural_audit','build/region/libatft_rt.a','-lm','-o',exe],check=True)
        for kappa,col in ([(32,False),(1,False),(32,True)] if moved else [(32,False)]):
            env=os.environ.copy()
            env['ATFT_ABFT_KAPPA']=str(kappa)
            env.pop('ATFT_ABFT_COLCHECK',None)
            if col: env['ATFT_ABFT_COLCHECK']='1'
            run=subprocess.run([exe],capture_output=True,check=True,env=env)
            print('moved',moved,'kappa',kappa,'columns',col,'\n'+run.stderr.decode(),len(run.stdout))
            if not moved: ref=run.stdout
            else: assert ref==run.stdout
    print('Paired identical outputs (nonfinite canonicalized)')
```

</details>
