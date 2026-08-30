# DID 稳健性评估报告（第一轮 v1）

**评估对象：** output/ 下 R1–R7、T1–T4 结果与 prompts/robustness/ 全部 Prompt
**评估时间：** 第一轮（Skill 与 Agent 首次成型后）
**评估方式：** 逐文件核对结果 CSV、Prompt 与论文初稿
**总体结论：** **有条件通过**——检验覆盖面达标，但存在 4 项必须修复的问题。

## 一、分维度评分（第一轮口径，满分 100）

| 维度 | 得分 | 说明 |
|---|---:|---|
| 检验覆盖（11 项齐全度） | 88 | R1–R7、T1–T4 均有结果文件；T5 已显式说明不实施 |
| Prompt 质量 | 78 | R 系列四要素完整；T2/T3/T4 偏"操作说明"，缺角色与输出约束 |
| 统计正确性 | 80 | 发现基准脚本实现隐患（见问题 1）；T2 已用正式交互项，值得肯定 |
| 可复现性 | 82 | 种子齐全；但基准估计器与稳健性脚本估计器不统一 |
| 结论边界 | 85 | 合成数据声明到位；T3 不显著的表述仍需收紧 |
| 文档与审计 | 80 | 审计日志有雏形，缺少与结果文件的逐条对应 |
| **加权总分** | **82** | 有条件通过 |

## 二、逐项核对摘要

| 检验 | 结果文件 | 第一轮判断 |
|---|---|---|
| R1 | r1_parallel_trends.csv、r1_stata_joint_test.csv | 处理前系数均不显著，Python/Stata 联合检验一致（p≈0.69），通过 |
| R2 | r2_placebo_summary.csv | 500 次、seed 固定、0 超越、0 失败，通过 |
| R3 | r3_alternative_outcome.csv | 替代结果同向显著，通过 |
| R4 | r4_control_sets.csv | 三模型系数差 <0.1%，通过；吸收变量已记录 |
| R5 | r5_cluster_levels.csv | 少簇警示有，但需在论文中同步说明 |
| R6 | r6_winsorization.csv | −3.25%，方向不变，通过 |
| R7 | r7_sample_adjustments.csv | 短窗 −32.6%，必须配动态效应解释，否则会被误读 |
| T1 | t1_digital_intensity.csv | 政策前构造、同样本，通过 |
| T2 | t2_heterogeneity.csv | 分组 + 交互项规范，通过 |
| T3 | t3_managerial_complementarity.csv | 交互不显著，须写"证据不足"，措辞待收紧 |
| T4 | t4_competing_explanation.csv | 行业×年份 FE 后稳定，通过 |

## 三、必须修复的问题（第一轮）

1. **【重要】基准估计器实现隐患**：`analyze_did.py` 用 `smf.ols` 显式展开企业/年份虚拟变量，`export_share`、`soe` 造成奇异设计矩阵（控制台有 SingularMatrix 警告）；当前聚类 SE（0.004725）依赖 statsmodels 对奇异矩阵的处理，而其余 11 个检验全部使用 `linearmodels.PanelOLS(drop_absorbed=True)`。建议统一为 PanelOLS，显式吸收时不变变量，消除警告并保证全流程同一估计器。
2. **【重要】Skill 版 R2 的 validation 过短**：`r2_skill_placebo_summary_v1.csv` 的 validation 只写了"变量从公式解析"，没有记录"为什么 digital 是处理变量而 soe 不是"的识别证据，不满足 Skill 自身的处理变量双重验证规则。
3. **【建议】T2/T3/T4 的 Prompt 不是四要素结构**：缺少角色定义与输出约束，迁移到其他项目时容易漏项。
4. **【建议】论文机制小节仍是课堂 Matlab 理论模型的保留段落**：与 T3 的实证交互机制重复且存在表述风险，建议替换为基于 T3 结果的实证机制讨论。

## 四、修复优先级

先修问题 1（影响数字一致性）→ 问题 2（影响 Skill 可信度）→ 问题 3、4（影响文档与论文质量），修复后由 Agent 进行第二轮评估并逐条对照本报告。
