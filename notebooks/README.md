# Notebooks

本目录存放 Stata 对照实现与研究备忘录。稳定输出一律由 `scripts/` 下的脚本生成，notebook 只用于解释表格、图形和下一步检查，不承担产出最终结果的职责。

- `digital_stata_did.ipynb` / `.qmd` / `.do`：Stata 版本的 DID、事件研究与安慰剂检验（kernel 名称 `stata`；无 Stata 时用命令行 fallback：`stata -b do scripts/run_stata_did.do`）
- `research_memo.ipynb`：Python 汇总备忘录，读取基准 DID、平行趋势、安慰剂与稳健性检验输出
- 可导出 HTML 作为便携备忘录，或导出 slides 用于组会汇报：

```bash
jupyter nbconvert notebooks/research_memo.ipynb --to html --execute
jupyter nbconvert notebooks/research_memo.ipynb --to slides --execute
```

## 事件研究图的对应关系

`digital_stata_did` 中的事件研究图直接来自事件研究回归的系数与标准误（基准期为相对年份 −1），而不是对原始变量画描述性置信区间：

1. 先估计事件研究回归，基准期为处理前一年（relative_year = −1）；
2. 从回归结果读取各期虚拟变量的系数与 SE；
3. 按 estimate ± 1.96·SE 计算 95% 置信区间；
4. 导出图形到 `output/stata_event_study_ci.png`；
5. `scripts/analyze_did.py` 再读取 `output/stata_event_study.csv` 生成 Python 展示版 `output/digital_event_study.png`。

相关结果文件：

- `output/stata_event_study.csv`：事件研究系数、SE、t、p；
- `output/stata_event_study_ci.png`：Stata 版置信区间图；
- `output/digital_event_study.png`：Python 展示版事件研究图。

## 说明

本作业的机制检验（T3 管理能力互补）只使用 Python 回归交互项实现，不使用 Matlab；本目录不保留任何 Matlab notebook 或结构模型校准内容。
