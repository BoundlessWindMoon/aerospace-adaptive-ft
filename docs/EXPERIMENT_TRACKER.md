# Experiment Tracker（配套 EXPERIMENT_PLAN.md，2026-11-20）

| Run ID | Milestone | Purpose | System / Variant | Split | Metrics | Priority | Status | Notes |
|--------|-----------|---------|------------------|-------|---------|----------|--------|-------|
| R001 | M0 | 算术强度口径核验 | native, jacobi1d | N 默认 | FLOP/byte 静态 vs PMU 实测 | MUST | TODO | 口径不一致时以实测为准 |
| R002 | M0 | B1 试点两点 | native/dmr-generic, jacobi1d+gemm | 默认 | FT 时间税 | MUST | TODO | jacobi1d 税 < gemm 税则过 gate |
| R003-R013 | M1 | B1 全量边际成本曲线 | native/dmr-generic/in-lane × 11 核 | 默认 | FT 税 vs 算术强度 | MUST | TODO | pin 单核 + 9 次中位 + rel_l2=0 |
| R014 | M2 | 全集盲分类 | 判定条件冻结后 PolyBench 30 核 | — | 各类占比/判不了比例 | MUST | TODO | 判定条件先写死再分类 |
| R015 | M3 | I 类渐近 | gemm/cholesky/lu × N=128..1024 | N 扫描 | 校验/计算代价比 | MUST | TODO | freivalds_check.c 已有 |
| R016 | M3 | II 类渐近 | heat3d/jacobi2d/seidel2d | N 扫描 | 代价比（预期≈1） | MUST | TODO | 校验=重算 |
| R017 | M3 | III 类渐近 | covariance/deriche | N 扫描 | 代价比+检出率 | MUST | TODO | 界校验 |
| R018-R021 | M4 | -O 矩阵 | -O0..-O3 × 4 配置 × 5 核 | FI 200 trials | 时间税+SDC | MUST | TODO | 与 EXPERIMENTS_TO_ADD B2 合并；独立输出文件 |
| R022 | M5 | 紧致性→检出率 | stencil 族+合成算子 | 参数扫描 | 检出率 vs 紧致性 | NICE | TODO | appendix |
