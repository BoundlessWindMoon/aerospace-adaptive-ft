# 同一次故障会同时改变哪些计算、校验和恢复操作

2026-12-23 · 研究规划与小规模核验 · [任务容差推导](OUTPUT_TOLERANCE_20261223.md) · [上轮 2MM 检查点对照](TWO_MM_PILOT_20261223.md)

**建议把分析对象从“已插入校验的写回”推进到“同一次故障能让哪些使用者同时看到坏值”。** 使用者包括主计算、校验参考和恢复代码。用同一个故障变量推导三者的变化，就能回答哪些检查会自洽地通过、报警后哪些值仍可用于恢复。这里核验了两个现象，尚未实现自动提取器。

## 文献中已有的能力

| 相关工作 | 具体提取或利用了什么 | 需要进一步回答的项目问题 |
|---|---|---|
| [TRIDENT，DSN 2018](https://blogs.ubc.ca/karthik/files/2018/04/Trident-DSN18.pdf) · [FastFlip，CGO 2025，§4](https://mir.cs.illinois.edu/~marinov/publications/JoshiETAL25FastFlip.pdf#page=5) | 前者在 LLVM 中结合静态数据依赖、控制流和内存传播分析静默错误。后者组合分段注错与误差放大关系，估算指令保护价值，论文实验手工提供段间数据流 | 同一故障如果也改变了检查器的输入，究竟还剩多少检出能力 |
| [AABFD，IMPACT 2023，§3–5](https://impact-workshop.org/impact2023/papers/paper3.pdf) · [PACT 实验仓库](https://github.com/lnarmour/aabft-stencils-artifact) | 从仿射访问关系、表达式域和权重识别可生成校验的卷积区域。公开实验能控制注错的时空位置、位和校验范围 | 同一地址被反复读取时，如何根据迭代顺序求出实际受损的输出集合 |
| [FPDetect，§3–4](https://arxiv.org/pdf/2004.04359#page=5) · [CIRE，SC 2025 海报短文](https://sc25.supercomputing.org/proceedings/posters/poster_files/post209s2-file3.pdf) | FPDetect 在模板计算中组合路径系数、仿射误差和检测精度。CIRE 从 LLVM IR 构图并用符号反向微分分析舍入 | 能否同时保留主路径和参考路径中来自同一个源的有符号项，先相减再做界估计。微分本身不能证明任意位翻转的影响 |
| [数据流敏感的注错空间裁剪，LCTES 2021](https://www.sra.uni-hannover.de/Publications/2021/pusz_21_lctes.pdf#page=3) | 用正常执行轨迹构建动态数据流图，按值的生存期和指令语义识别等价故障 | 哪些时刻可静态归并，哪些只能按轨迹验证。轨迹不构成其他输入上的证明 |
| [ESoftCheck，CGO 2009](https://llvm.org/pubs/2009-03-CGO-ESoftCheck.pdf) · [Bolt，SC 2016](https://people.cs.vt.edu/dongyoon/papers/SC-16-Bolt.pdf) | 前者结合提交点、可信操作、后支配与依赖删除冗余检查。后者保护可重执行区域的输入，并消除可由其他检查点重建的保存操作 | 哪些浮点检查有能力替代早期比较，哪些输入经由同一故障污染而不适合局部重算 |
| [Dalirsani 等，DFT 2013](https://www.iti.uni-stuttgart.de/fileadmin/rami/files/publications/2013/DFTS_DalirKW2013.pdf) · [Wu 等，HPDC 2016，摘要](https://scholarsmine.mst.edu/comsci_facwork/1104/) | 前者用电路单节点故障和 SAT 反例拆分会掩盖错误的奇偶组。后者用体系结构故障模型重新设计 HPL 的校验 | 只有一个物理或逻辑故障源时，可能出现多处相互关联的执行偏差。不能直接假定输出只有一个元素错误 |
| [New-Sum，式 1–3](https://people.cs.rutgers.edu/zz124/assets/pdf/hpdc16.pdf) · [ATTNChecker，PPoPP 2025，§4.3–4.4](https://www.cs.uoregon.edu/Reports/DRP-202505-Liang.pdf#page=7) | 前者传递历史输入校验，后者讨论校验值也由坏数据生成的情形，利用另一方向的校验和传播形状安排纠错 | 能否在普通循环 IR 中推导哪些已有数据仍独立，缺少什么依据时必须提前保留或回退 |
| [故障特征矩阵与测试选择，DX 2024](https://drops.dagstuhl.de/storage/01oasics/oasics-vol125-dx2024/OASIcs.DX.2024.28/OASIcs.DX.2024.28.pdf) · [由不可区分执行推导传感器，DX 2024，§6–7](https://drops.dagstuhl.de/storage/01oasics/oasics-vol125-dx2024/OASIcs.DX.2024.9/OASIcs.DX.2024.9.pdf#page=10) | 将故障与残差关联，或从现有观测无法区分的执行推导新增观测点 | 如果两种故障都能用同一种便宜操作安全恢复，就没有必要花费额外代价区分它们。需要不同恢复操作时才考虑增加证据 |

以上单项均有先例。这轮检索支持将差异集中在一项可以检验的能力上，即由编译后实际读取的先后关系推导任务偏差、校验残差和可用恢复输入之间的关系，并据此改动生成的保护代码。尚不能主张首创。

## 从项目里实际能取得什么

目前 [composeMatrixDMR](../../passes/AdaptiveFTPass.cpp#L5640) 根据 `checked.count(SI)` 决定哪些矩阵写回可以跳过通用复制。[regionInitLoad](../../passes/AdaptiveFTPass.cpp#L1548) 已经对缩放操作做过同址和版本检查。[共享寄存器研究](../SHARING_COVERAGE_BOUND.md)也分析过一次故障影响连续使用的情形。接下来的问题是同一份中间数据在主计算、校验和恢复中有不同的读取顺序，这会如何改变先前的结论。

我对已有的 `build/region/shadow/snapshot.ll` 执行了以下只读分析。

```bash
llvm-extract-15 -func=bench_pb_2mm -S build/region/shadow/snapshot.ll -o - |
  opt-15 -passes='print<scalar-evolution>,print<memoryssa>' -disable-output -
```

- 第二段的 `%61` 是对 `%6` 即 $T$ 的寻址，按行和归约下标递推，地址对输出列循环不变。`%62` 的加载出现在列循环内的归约体中。固定 $i,k$，语义上对不同 $j$ 反复读取 $T_{ik}$。系数由 `%64`、`%65` 读取。[LLVM 循环分析文档](https://releases.llvm.org/15.0.0/docs/Passes.html#scalar-evolution-scalar-evolution-analysis)
- 实际打印的 `%62` 对应 `MemoryUse(21) MayAlias`。这份 IR 不能直接证明所有缓冲区互不重叠。[MemorySSA](https://releases.llvm.org/15.0.0/docs/MemorySSA.html) 表达合法程序写入导致的潜在版本变化，无法自动标记硬件位翻转。需要结合[别名分析](https://releases.llvm.org/15.0.0/docs/AliasAnalysis.html)和必要的[运行时地址范围检查](https://releases.llvm.org/15.0.0/docs/Vectorizers.html#runtime-checks-of-pointers)。本次小核验显式使用不重叠的数组。
- 第二段出口的 `atft_abft_post_gemm` 仍把 `%6` 作为左因子。调用点只给出指针。需要分析[运行时实现](../../runtime/atft_runtime.c#L1192)或为它建立经过验证的读写摘要，才能知道该检查从当前的 $T$ 重建整行参考，且[修复时再次读它](../../runtime/atft_runtime.c#L1227)。对未知函数不能凭名称假定无副作用。
- 哪个结果必须交付、哪些故障在范围内、允许多大误差，来自任务接口或已有评测器。具体系数和浮点规模来自可信输入或运行时摘要。程序提供下标和依赖，通常不直接提供任意运行输入的数值。不能给某个测试的最佳位置硬编码一个规则。

## 一个能推翻简单判断的例子

考察 $D=\beta D_0+TC$。第一次检查已经结束。固定 $i,k$，按主循环实际读取顺序，设 $T_{ik}$ 被正确使用 $q$ 次后改变 $\delta$，此后一直保持该坏值，直到校验器和修复器读完。下标从 0 起，先讨论精确算术及只交付 $D$ 的情形。用当前 $T$ 重建第二道行校验参考，两个影响分别为

$$
\Delta D_{ij}=\begin{cases}0&j<q\\\delta C_{kj}&j\ge q\end{cases},
\qquad
\Delta r_i=\delta\sum_{j\ge q}C_{kj}-\delta\sum_j C_{kj}
=-\delta\sum_{j<q}C_{kj}.
$$

**最终错误取决于后面用坏值算的部分，检查信号取决于前面用正确值算的部分。** 对任意权重 $w_j$，残差表达式把 $C_{kj}$ 换成 $w_jC_{kj}$。若 $q=0$，任何这种权重都消不掉共同读取造成的盲区。若 $q>0$ 且前段非零但求和抵消，改变投影有机会解决。若 $q$ 已覆盖整行，输出未受影响，检查却可能报警。

更一般地，设同一故障在主路径产生偏差向量 $a_f$，在重建参考路径对应的输出上产生 $b_f$。线性检查 $P$ 的变化量是 $P(a_f-b_f)$，任务偏差由 $a_f$ 经后续计算决定。若 $a_f=b_f\ne0$，增加相同来源的投影无用。若 $a_f\ne b_f$ 但 $P(a_f-b_f)=0$，可考虑改变方向或分组。若残差非零但落在数值容差内，才转入[前轮的数值分辨能力分析](OUTPUT_TOLERANCE_20261223.md)。此处的等式针对精确的线性路径。多个元素同时改变、舍入、比较分支等需要实际语义或可靠上界。

### 现有 IR 的小核验

取单个 $T=AB=1$，$D_0=0$，$\alpha=\beta=1$。使用临时插桩在指定一次动态读取前将 $T$ 的符号位翻转并保持。第一道校验已经完成。两组 $C$ 的和、范数、元素集合都相同，翻转都发生在读完前两个元素之后。

| $C$ | 输出相对干净值的差向量 | 现有行残差 | 实际结果 |
|---|---|---:|---|
| $(1,-1,1,1)$ | $(0,0,-2,-2)$ | 0 | 未报警 |
| $(1,1,-1,1)$ | $(0,0,2,-2)$ | 4 | 报警 |

再枚举长度 8 的全部 256 条正负 1 系数向量。对每条向量覆盖 8 个会影响输出的时刻和最后一次使用后、校验之前的额外时刻。全部数值运算在这组数据上可以精确表示。运行时关闭局部修复后实测，2,048 个有害事件中 560 个未报警，其中 256 个属于首次使用前受损，其余 304 个是使用过程中受损。另有 256 个没有改变输出的末次使用后事件，其中 186 个报警。全部告警与公式一致。脚本中的 `early` 对照是离线按干净输入计算的旧参考残差。

另一次开启局部修复。末次使用后触发的 186 次报警均使本来正确的 $D$ 被当前坏 $T$ 重算改错。在这组只损坏 $T$ 的构造中，其他触发重算的事件也都没有恢复正确输出。这里观测到的是局部修复函数的返回状态，未评估外层拒绝、重试或最终交付。原校验器的可信输入假设被本实验主动放宽了。这些枚举比例不能解释成真实设备上的故障率。

### 两次完全相同的局部观测为什么需要不同处置

固定 $C=(1,1,1,1)$。下表直接比较两次执行的修复输入。$A$ 不同，故只有第二段修复器所见相同。上游仍有足够信息。

| 发生了什么 | 进入局部检查时的 $T$ 和 $D$ | 正确的 $D$ | 当前按行重算后的 $D$ |
|---|---|---|---|
| 初始 $T=1$，第一次使用后翻转符号 | $-1$ 与 $(1,-1,-1,-1)$ | $(1,1,1,1)$ | $(-1,-1,-1,-1)$ |
| 初始 $T=-1$，计算完才翻转 $D$ 首项符号 | $-1$ 与 $(1,-1,-1,-1)$ | $(-1,-1,-1,-1)$ | $(-1,-1,-1,-1)$ |

两次均报警且执行了局部修复。只凭同一份当前输入和残差无法使两者都正确。可以一律从可靠上游回滚，也可以增加区分它们的依据，允许第二种只修本行。若后者常态开销更高、告警机会很少，统一回滚很可能更合算。

## 建议的实验顺序

1. **先生成可被推翻的分析报告。** 在未插入保护前保留算子迭代域、下标函数、读写对象和首次不可撤销使用，插桩后核对实际加载。对一个故障源建立带作用时段的共同变量，同一来源的贡献相减后再取范数。代表性结果应为本报告中的公式和不可区分执行。声明未证明的别名、未知调用、循环携带依赖及控制路径。先验证预测再修改保护。
2. **用一次分析指导两种决策。** 将[原有的局部检错需求](OUTPUT_TOLERANCE_20261223.md)与残差能力对照。直接放行时检查仍可能通过的最大任务偏差。报警时检查所有与观测相容的故障，是否都允许使用同一组输入重算。只要有一种可能污染恢复输入，就不能宣称局部重算可靠。能安全统一重跑时，不要求诊断出唯一故障位置。
3. **让最便宜的替代方案参与竞争。** 对本轮持续到复核的单比特存储翻转，可在首段已有校验读 $T$ 时同步保存位级异或，第二段用已有重读同步核对，且必须在局部修复前处理不一致。若成立，信任边界内只需少量摘要。对首段计算错误、取摘要前损坏、检查器受损或瞬态已消失，需重新分析。比较移动检查、既有双向 ABFT、这一廉价摘要、独立跨段投影、全量重算及按分析选择的组合。保留原有通用冗余处理未覆盖计算。
4. **冻结规则后验证可迁移性。** 首先交换左右因子、循环顺序、分块方式和系数符号，比较 2MM 与 3MM。再检查卷积展开、分支和有多消费者的区域是否能正确拒绝不安全的复用。实际后端合并或缓存了加载时，按实际指令或明确的 IR 语义重建事件，不能沿用源级次数。评估最终失败、修复引入的新错误、无害报警、正常路径时间和重跑成本。若简单方案在相同条件下占优，保留简单方案及适用性判据。最后再向现有轨道选择器交付经过测量的版本。

<details>
<summary>独立复核脚本，含两组执行和按使用次序注错</summary>

在仓库根目录运行。使用已有的 LLVM 15 输出 `build/region/shadow/snapshot.ll` 与 `build/region/libatft_rt.a`，SHA-256 前 16 位分别为 `caec9c9914a35cc6`、`635ab46a3f6c4c0a`。脚本中的 IR 编号仅用于定位此次临时实验，重新构建后要核对。回调会强制实际发生这些读取，此处验证给定 IR 访问顺序的语义，不代表未插桩二进制的物理读数。各输入独立运行，检查器和控制流可信。

```python
from pathlib import Path
from tempfile import TemporaryDirectory
import os,subprocess
base=Path("build/region/shadow/snapshot.ll").read_text()
load="  %62 = load double, ptr %61, align 8,"
end="  tail call void @atft_abft_post_gemm(ptr %10, ptr %6, ptr %9,"
assert base.count(load)==base.count(end)==1
ir=base.replace(load,'  call void @tick(ptr %61)\n'+load).replace(end,'  call void @tick(ptr %6)\n'+end)+'\ndeclare void @tick(ptr)\n'
scan = r'''
#include "atft_runtime.h"
#include "benchmarks.h"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
static int tick_no, fault;
static double t[1], d[8], before[8];
void tick(double *x) {
    assert(x==t);
    memcpy(before,d,sizeof d);
    if (tick_no++ == fault) {
        uint64_t v;
        memcpy(&v, x, 8);
        v ^= UINT64_C(1)<<63;
        memcpy(x, &v, 8);
    }
}
int main() {
    int repair=getenv("FIX")!=NULL;
    atft_abft_set(1,repair);
    double a[1]={1.},b[1]={1.},c[8];
    for(int n=4;n<=8;n+=4){
        int spoiled=0,rep=0,goodfix=0;
        int miss[9]={0}, early[9]={0}, both[9]={0}, a0=0, a1=0, skip=0;
        for(int x=0;x<(1<<n);x++){
            for(int j=0;j<n;j++)c[j]=((x>>j)&1)?-1:1;
            for(fault=-1; fault<=n; ++fault){
                memset(d,0,sizeof d);
                tick_no=0;
                uint64_t old=g_atft_abft.flagged,old_fix=g_atft_abft.repaired;
                bench_pb_2mm(1,1,1,n,1,1,t,a,b,c,d);
                int alarm=g_atft_abft.flagged!=old;
                assert((g_atft_abft.repaired!=old_fix)==(repair&&alarm));
                rep+=repair&&alarm;
                assert(!atft_dmr_take_flag());
                assert(tick_no==n+1 && t[0]==(fault<0?1.:-1.));
                double r=0,s=0,p=0,tail=0,sq=0;
                for(int j=0;j<n;j++){
                    double e=(fault>=0 && j>=fault)?-2*c[j]:0;
                    assert(before[j]==c[j]+e);
                    assert(d[j]==((repair && alarm)?-c[j]:before[j]));
                    if(j<fault) p+=c[j]; else tail+=c[j];
                    r+=before[j]-t[0]*c[j]; s+=before[j]-c[j]; sq+=e*e;
                }
                assert(alarm==(r!=0));
                if (repair&&alarm && memcmp(before,c,n*sizeof(double))==0 && memcmp(d,c,n*sizeof(double))) ++spoiled;
                if (repair&&alarm && !memcmp(d,c,n*sizeof(double))) ++goodfix;
                if(fault<0){assert(!alarm);continue;}
                assert(r==2*p && s==-2*tail && sq==4*(n-fault));
                if(fault<n) {
                    miss[fault]+=!alarm;
                    early[fault]+=(s==0);
                    both[fault]+=!alarm&&(s==0);
                    a0+=!alarm;
                    a1+=!alarm&&(s==0);
                } else skip+=alarm;
                if(n==4&&fault==2&&(x==2||x==4||x==0||x==10))printf("n=%d x=%d q=%d r=%.1f early=%.1f sq=%.1f alarm=%d\n",n,x,fault,r,s,sq,alarm);
            }
        }
        printf("fix=%d n=%d rep=%d corrected=%d spoiled=%d\n",repair,n,rep,goodfix,spoiled);
        for(int i=0;i<n;i++)printf("n=%d q=%d post_miss=%d pre_miss_offline=%d both_miss_offline=%d\n",n,i,miss[i],early[i],both[i]);
        printf("n=%d bad=%d miss=%d both_miss_offline=%d harmless_flags=%d out_of=%d\n",n,n*(1<<n),a0,a1,skip,1<<n);
    }
}'''
pair = r'''
#include "atft_runtime.h"
#include "benchmarks.h"
#include <stdio.h>
#include <assert.h>
#include <string.h>
#include <stdint.h>
static double t[1], d[4], seen[4];
static int q,run;
static void flip(double *v) {
    uint64_t x;
    memcpy(&x,v,8); x ^= UINT64_C(1)<<63; memcpy(v,&x,8);
}
void tick(double *x) {
    assert(x==t);
    if(q==1 && run==0)flip(x);
    if(q==4) {
        if(run==1)flip(&d[0]);
        memcpy(seen,d,sizeof(d));
    }
    ++q;
}
int main() {
    double a[1],b[1]={1},c[4]={1,1,1,1};
    for(int repair=0;repair<2;repair++) {
        atft_abft_set(1,repair);
        for(run=0;run<2;run++) {
            a[0]=run?-1:1;
            memset(d,0,sizeof(d));
            q=0;
            uint64_t old=g_atft_abft.flagged,oldr=g_atft_abft.repaired;
            bench_pb_2mm(1,1,1,4,1.,1.,t,a,b,c,d);
            assert(!atft_dmr_take_flag() && q==5 && t[0]==-1 && g_atft_abft.flagged==old+1);
            assert(g_atft_abft.repaired==oldr+repair);
            for(int j=0;j<4;++j){
                assert(seen[j]==(j?-1.:1.));
                assert(d[j]==(repair?-1.:seen[j]));
            }
            printf("trial=%d repair=%d T=%.0f seen=(%.0f,%.0f,%.0f,%.0f) result=(%.0f,%.0f,%.0f,%.0f) expected each %.0f\n",run,repair,t[0],seen[0],seen[1],seen[2],seen[3],d[0],d[1],d[2],d[3],a[0]);
        }
    }
}'''
with TemporaryDirectory(dir=Path.cwd()) as root:
    p=Path(root)
    os.environ['TMPDIR']=root
    for k in ["ATFT_ABFT_COLCHECK","ATFT_ABFT_KAPPA"]:os.environ.pop(k,None)
    ll=p/'check.ll';ll.write_text(ir)
    subprocess.run(['opt-15','-passes=verify','-disable-output',ll],check=True)
    os.environ.pop('FIX',None)
    for name,driver in [('scan',scan), ('pair',pair)]:
        c=p/(name+'.c')
        c.write_text(driver)
        subprocess.run(['clang-15','-O3','-march=native','-ffp-contract=off',ll,c,
                        '-Iinclude','-Ibenchmarks','build/region/libatft_rt.a','-lm','-o',p/name],check=True)
        subprocess.run([p/name],check=True)
        if name=='scan':
            subprocess.run([p/name],check=True,env=dict(os.environ,FIX='1'))
```

</details>
