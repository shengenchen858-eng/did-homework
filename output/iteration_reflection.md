# 两轮迭代反思（iteration_reflection）

**项目：** 数字化转型与企业 TFP 的 DID 稳健性工作流
**迭代原则：** 每轮都按"发现问题 → 修改 Skill/Agent/脚本 → 重跑验证 → 留存前后证据"闭环；v1 产物不删除，作为对照证据。

---

## 第一轮：Skill 迭代——从"会跑流程"到"会自证设计"

### 1. 触发原因

用 Skill 初版驱动 R2 安慰剂后，产出的 `r2_skill_placebo_summary_v1.csv` 虽然数值正确，但 validation 字段只有一句：

```text
Variables parsed from baseline formula; complete-case sample fixed;
placebo firms sampled without replacement; two-way FE and firm clustering retained.
```

评估 Agent（当时的 v1）指出：数据里同时存在两个 0/1 变量 `digital` 与 `soe`，Skill 只靠基准公式解析变量，**没有留下"为什么 digital 是处理变量、soe 不是"的识别证据**。这违背了 Skill 自己声称的"不凭变量名猜测"。

### 2. 修改内容

- **SKILL.md 模块二**新增处理变量双重验证规则：(i) README/基准公式/研究说明的文字依据；(ii) 面板内的时间切换结构；时不变二元协变量必须排除；多候选时停止并报告歧义。
- **robustness_r2_skill.py** 增加 README 与研究文档读取、二元候选甄别、切换时点一致性检查，并把识别过程写进 validation。

### 3. 前后对照（同一 R2 任务）

**修改前（v1 validation）：**

```text
Variables parsed from baseline formula; complete-case sample fixed; ...
```

**修改后（v2 validation）：**

```text
README reviewed (README.md); baseline formula identifies digital as a regressor;
research/evaluation documents define digital as the treatment state; digital is
binary but has within-firm_id variation, all treated units switch from 0 to 1 at
2020 ... Time-invariant binary covariates were excluded.
```

### 4. 验证结果

v1、v2 两版安慰剂分布逐位一致（均值 0.0002107、95% 区间 [−0.014243, 0.015614]、500/500 有效、0 失败），说明制度化修改没有改变统计结果，只补上了设计自证；v2 同时独立重读裸 Prompt 版基准系数，`true_beta_match=True`。

**体会：** Skill 与裸 Prompt 的差别不在"多跑一步"，而在于把容易遗忘的判断（变量识别、同样本、吸收变量）变成每次必做且必须留痕的固定动作。对应提交：180558c、e2a1a4b。

---

## 第二轮：Agent 迭代——从"项目专用检查单"到"通用评估流程"

### 1. 触发原因

Agent v1 是照着本项目字段写的检查单，评估时发现两个层面的问题：

- **项目层面（被评对象的问题）**：基准脚本 `analyze_did.py` 用 `smf.ols` 展开 360 个企业虚拟变量 + 9 个年份虚拟变量，`export_share`、`soe` 导致奇异设计矩阵（控制台 SingularMatrixWarning），而其余 11 个检验脚本全部使用 `linearmodels.PanelOLS(drop_absorbed=True)`——同一研究里存在两套估计器，聚类 SE 的实现路径不一致。
- **Agent 自身层面**：v1 的检查项写死了 `digital/log_tfp` 等字段名，换一个主题就要重写；且没有"交叉重算"和"问题分级"步骤，评估结论不可追溯。

### 2. 修改内容

- **脚本侧**：重写 `analyze_did.py`，统一为 PanelOLS（entity/time effects、drop_absorbed、企业聚类），并显式声明 `BASELINE_FORMULA` 供下游 Skill 解析；全流程重跑。
- **Agent 侧**：重写为 S1–S6 通用流程（设计核对 → 四要素完整性 → 一致性交叉核对 → 推断风险 → 结论边界 → 七维度评分），删除全部项目硬编码；新增只读权限边界与"每条扣分附文件证据"的要求。

### 3. 前后对照

**修改前（v1 评估意见原文）：**

```text
【重要】基准估计器实现隐患：smf.ols 显式展开虚拟变量，存在 SingularMatrix
警告，且与其余 11 个检验的估计器不统一，建议统一为 PanelOLS。
```

**修改后（v2 复核证据）：**

```text
python_did_results.csv：β=0.1209195，企业聚类 SE=0.0047175，t=25.63，
无奇异矩阵警告；与 Stata（β=0.1209195，SE=0.0047234）及 11 项检验
使用同一估计器；R5 四个模型点估计完全一致。
```

Agent 文本层面，v1 的维度表是"检验覆盖/Prompt/统计/复现/边界/文档"六维项目口径；v2 改为 D1–D7 通用维度并要求每个扣分点给出"文件路径 + 证据 + 修复建议"，总分由 v1 的 82（有条件通过）变为 v2 的 94（通过）。

### 4. 验证结果

- 统一估计器后，Python 与 Stata 基准在 4 位小数一致，R2 裸/Skill 两版 `true_beta_match=True`；
- v1 报告列出的 4 个问题（估计器、Skill validation、T 系列 Prompt 结构、论文 Matlab 段落）在最终报告第七节逐条标注"已修复 + 证据位置"；
- 仍主动保留 3 项局限：短窗解释依赖动态路径、省份×年份 FE 未实施、合成数据不可外推。

**体会：** 评估者必须比执行者更"通用"——Agent 一旦写死字段就只能查一个项目；改成流程化、证据化之后，它才能在新主题上继续发挥作用，也反向帮我发现了基准脚本这种"单看每个文件都对、放在一起才暴露"的问题。对应提交：e3e6f96、d4f87f1、e2a1a4b。

---

## 总体收获

1. **留证据比下结论重要**：安慰剂分布、被吸收变量、分组分位点、失败次数，这些"过程量"才是稳健性可审计的关键；
2. **制度化的价值是防自己犯错**：裸 Prompt 靠每次记得提醒，Skill/Agent 靠流程强制，后者在疲劳赶工时尤其可靠；
3. **迭代必须保留 v1**：没有 v1 文件就无法证明"改了什么、为什么改、改完有没有引入新问题"；
4. **诚实是稳健性的一部分**：T3 不显著、短窗系数下降、少簇不可靠，这些"不好看"的结果必须原样保留并解释，才经得起评估 Agent 和评阅老师的检查。
