# Digital Transformation and Firm TFP: A DID Robustness Workflow on VS Code

> 课程：《AI 时代经济学研究工具与方法：利用 VSCode 平台完成一站式科研》（2026 暑期）
> 作者：陈圣恩（学号 825200516，25 产业经济学）
>
> **数据性质声明：本仓库使用的是课程提供的合成企业面板数据（DGP 见 `scripts/generate_synthetic_did.py`，随机种子 2026），仅用于演练"数据 → 模型 → 稳健性 → 论文"的研究流程，不代表任何真实企业或真实政策，全文不做真实因果断言。**

## 1. 研究问题

数字化转型（`digital`，2020 年起对处理组企业取 1）是否与企业全要素生产率（`log_tfp`）相关？基准模型为企业、年份双向固定效应 DID，标准误在企业层面聚类：

```text
log_tfp ~ digital + capital_intensity + export_share + soe + 企业固定效应 + 年份固定效应
```

样本：360 家企业 × 9 年（2016–2024）= 3240 个观测，其中处理组 151 家、对照组 209 家；`export_share`、`soe` 在企业内不随时间变化，被企业固定效应吸收。

## 2. 目录结构

```text
did-homework/
├── data/raw/                 # 合成面板（只读，不手工修改）
├── scripts/                  # 数据生成、基准估计、11 项稳健性检验、Skill 版 R2
├── prompts/
│   ├── prompt-cards.md       # 课堂 Prompt 卡片（原始素材）
│   └── robustness/           # R1–R7、T1–T4 逐项 Prompt（四要素结构）
├── output/                   # 全部结果表、图、研究备忘录、评估报告、迭代记录
├── paper/                    # main.tex / references.bib / 编译得到的 main.pdf
├── notebooks/                # Stata 对照实现与研究备忘录
├── .claude/
│   ├── settings.json         # 权限边界：AI 不得改原始数据/论文、不得直接 push
│   ├── skills/robustness-check/SKILL.md   # 可复用 DID 稳健性检验 Skill（六模块）
│   └── agents/eval-did-robustness.md      # 稳健性评估 Agent（S1–S6 流程）
├── audit-log.md              # AI 使用审计日志（接受/修改/拒绝）
└── requirements.txt
```

## 3. 环境与复现

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt

# 1) 复现合成数据（种子固定，数值上与仓库内数据一致，误差 < 1e-13）
.venv\Scripts\python.exe scripts\generate_synthetic_did.py
# 2) 基准双向固定效应 DID（Python 侧；Stata 侧见 scripts/run_stata_did.do）
.venv\Scripts\python.exe scripts\analyze_did.py
# 3) 七项常规稳健性检验 + 四项主题特定检验
foreach ($s in 'r1','r2','r3','r4','r5','r6','r7','t1','t2','t3','t4') {
  .venv\Scripts\python.exe scripts/robustness_$s.py
}
# 4) Skill 制度化版本的 R2（用于"裸 Prompt vs Skill"对照）
.venv\Scripts\python.exe scripts/robustness_r2_skill.py
```

Stata 对照（可选，需本机 Stata）：`stata -b do scripts/run_stata_did.do`。
论文编译：`latexmk -xelatex paper/main.tex`（或直接 `xelatex main.tex` 两遍）。

## 4. 提交物对照（作业 13 项）

| # | 提交物 | 位置 |
|---|---|---|
| 1 | Git 仓库与提交历史 | 本仓库（main + task-a…task-e 分支，`--no-ff` 合并） |
| 2 | estimand 研究备忘录 | `output/estimand.md` |
| 3 | 11 张检验 Prompt | `prompts/robustness/R1–R7.md、T1–T4.md` |
| 4 | 稳健性汇总表 | `output/robustness_summary.md` |
| 5 | 结果表/图/日志 | `output/robustness_r*.csv、t*.csv、*.png` |
| 6 | Skill 设计文件 | `.claude/skills/robustness-check/SKILL.md` |
| 7 | 裸 Prompt 对照与审计 | `audit-log.md` + `output/r2_skill_placebo_*` |
| 8 | 评估 Agent 设计 | `.claude/agents/eval-did-robustness.md` |
| 9 | 综合评估报告 | `output/eval_robustness_report.md`（含 v1→v2 迭代） |
| 10 | 修订后的论文与 PDF | `paper/main.tex`、`paper/main.pdf` |
| 11 | AI 使用审计日志 | `audit-log.md` |
| 12 | 迭代反思（≥2 轮） | `output/iteration_reflection.md` |
| 13 | 分支图谱文本 | `output/git-history.txt` |

## 5. 主要结论（流程演练层面）

- 基准 ATT ≈ 0.1209（Python 0.120920 / Stata 0.120920，企业聚类 SE ≈ 0.0047）；
- 处理前事件研究系数均不显著（联合检验 F(3,359)=0.493，p=0.688），500 次安慰剂无一次达到真实估计量级；
- 替代结果、控制变量集、聚类层级、缩尾、样本调整下方向一致；短窗口（2018–2022）系数降至 0.0815，事件研究显示效应随处理后年份递增，提示这是**动态效应而非矛盾**；
- 行业×年份固定效应不改变结论；管理能力互补项（T3）交互不显著，机制证据为"不确定"而非"已验证"。

## 6. AI 协作边界

原始数据与 `paper/` 对 AI 只读（见 `.claude/settings.json`）：AI 产出分析脚本与修改建议，由我审阅后落盘；论文修改由我本人完成。所有 AI 建议的接受、修改、拒绝均记录于 `audit-log.md`。
