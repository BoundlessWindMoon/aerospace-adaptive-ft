# 按最终类别决定是否追加校验

[论文主线与结果解释](../../docs/DECISION_GUARD.md) · [冻结权重与测量](../../results/decision_guard/) · [一页图](../../results/decision_guard/decision.png)

以下命令在项目根目录执行。脚本默认只写入 `build/decision_guard/`，数据下载写入 `build/domain_data/`。冻结结果仅供读取。普通 Python 模式保留校验断言。

## 快速核对

仅需 Python 3、NumPy、SciPy、Matplotlib、项目自带的轨道数据和冻结表。制图使用文泉驿微米黑。无需联网、LLVM 或 PyTorch。

~~~bash
python3 experiments/decision_guard/replay.py
~~~

脚本从两组时间表按校准成本重算候选和日程，对照原始计数、配对结果和实际进入两条保护路径的次数，重新生成 `build/decision_guard/decision.png`。这一步不执行注错。

## 复测

原测试为 Linux x86-64、Python 3.10、NumPy 2.2.6、SciPy 1.15.3、Clang/LLVM 15、CMake。CPU 20 和 74 是原机的两个核，可按当前可用 CPU 替换，省略参数默认绑定到可用的第一个核。可限制并行注错进程数，计时始终在注错进程退出后单核执行。不要同时运行两次构建。

~~~bash
python3 experiments/decision_guard/train.py --fetch --data-only
python3 experiments/decision_guard/run.py --cpu 20 --workers 8
python3 experiments/decision_guard/test_guard.py
python3 experiments/decision_guard/ablation.py
python3 experiments/decision_guard/run.py --cpu 74 --reuse-audit
~~~

* 数据取自 [Indian Pines 校正影像](https://raw.githubusercontent.com/ZhangQuan-hub/HyperspectralDatasets/main/Indian_pines_corrected.mat) 和 [地物标签](https://raw.githubusercontent.com/gokriznastic/HybridSN/master/data/Indian_pines_gt.mat)。`--fetch` 只下载缺失文件，[train.py](train.py) 中的 SHA-256 同时核对本地旧文件和新下载的文件。
* [run.py](run.py) 通过 [engine.py](engine.py) 从源码构建本仓库的 LLVM Pass，在 [model.cc](model.cc) 上运行 `atft-decision-prefix<dg_argmax>`，检查标记和 LLVM IR，最后将前缀与 [guard.cc](guard.cc) 分别编译再链接。模型不用手写检查代码。模板依赖给定维度、量化规则和 argmax 接口，更换架构需要相应调整。
* 首次运行用冻结权重实际执行两套输入的 45,685,248 个事件，每个事件比较 6 条路径。上一次和本次的结果都输出到 `build/decision_guard/report/`，第二次运行会更新该目录。如需保留多次计时，请使用不同的存档目录。`--reuse-audit` 对权重和相关源码做指纹核对后复用仓库冻结的故障计数，仍会重编、核对全部干净输出、重测时间和重算日程。第二次计时只用于检验同机换核的稳健性。
* [test_guard.py](test_guard.py) 检查并列时的优先级、饱和、保守界无法放行但精确集合为空、随机权重端点替换、注错和冻结表一致性。需先执行一次 run.py 生成动态库。
* [ablation.py](ablation.py) 使用冻结权重，单独验证取消末层校验的后果，写入 `build/decision_guard/ablation.csv`。比较分数时用 64 位整数以免翻转后的异常值造成减法溢出。

## 重新训练

只在重新训练时需要 PyTorch。本次使用 2.9.0 的 CPU 后端。按固定空间块划分训练，单线程、种子 2026、120 轮。不同版本可能有不同权重，正式比较请报告所用模型。

~~~bash
OPENBLAS_NUM_THREADS=1 python3 experiments/decision_guard/train.py --fetch
python3 experiments/decision_guard/run.py --model build/decision_guard/weights.npz
~~~

## 结果字段

| 文件 | 含义 |
|---|---|
| run.json | 模型与注错相关代码的指纹、编译环境、绑核和校验统计 |
| cal.csv、held.csv | 分组内的像素序号、真实和预测类别、快速放行标志、精确候选数 |
| faults.csv | 首次执行注错。wrong 是保护后与无故障预测不同的次数，skipped 是通过范围规则的次数，neurons 是逐个复算路径可疑集合大小之和，后四列记录恢复动作 |
| times.csv | 单次推理平均纳秒。cal、held 按固定动作计时，guaranteed、worst 是不同日程的实际回放 |
| paired.csv | 每轮取 1 − 方法耗时 / 对照耗时，再取中位数与四分位数，负值为变慢 |
| schedules.csv | 四种风险假设下的动作数量和峰值。cal_ns 为模型预测，实测另见 times.csv |
| replicate/ | 换核复测的环境、时间、配对和日程，复用同一份无故障分类与注错表 |

固定菜单包含普通执行 native、全程两遍比较 repeat、固定层校验 layer、定位后逐个复算 select、分差判断后按需整层校验 adaptive、仅保护末层 head。轨道回放中 fixed 是从全部候选里选一个全程可用的最低成本动作，two 是普通与双执行，with_layer 与 with_adaptive 分别向 two 增加一种保护，all 允许所有候选。guaranteed 表示三个指定边界、一次单值故障、检查与恢复可信的模型内保证。worst 在三个位置中取校准频率最大值，仍然对位置内部的输入与比特取平均。
