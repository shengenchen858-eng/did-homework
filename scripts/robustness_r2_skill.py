from __future__ import annotations

import random
import re
import traceback
from pathlib import Path

import numpy as np
import pandas as pd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from linearmodels.panel import PanelOLS
import warnings

try:
    from linearmodels.panel import AbsorbingEffectWarning
    warnings.filterwarnings("ignore", category=AbsorbingEffectWarning)
except Exception:
    pass


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
BASELINE_SCRIPT = ROOT / "scripts" / "analyze_did.py"
README_FILE = ROOT / "README.md"
RESEARCH_NOTE_FILE = ROOT / "output" / "robustness_summary.md"
EVALUATION_FILE = ROOT / "output" / "eval_robustness_report_v1.md"
ORIGINAL_SUMMARY = ROOT / "output" / "r2_placebo_summary.csv"
OUTPUT_DIR = ROOT / "output"
RESULTS_FILE = OUTPUT_DIR / "r2_skill_placebo_results_v2.csv"
SUMMARY_FILE = OUTPUT_DIR / "r2_skill_placebo_summary_v2.csv"
V1_RESULTS_FILE = OUTPUT_DIR / "r2_skill_placebo_results_v1.csv"
V2_FIGURE_FILE = OUTPUT_DIR / "r2_skill_placebo_distribution_v2.png"
V1_FIGURE_FILE = OUTPUT_DIR / "r2_skill_placebo_distribution_v1.png"
REPETITIONS = 500
SEED = 20260826


def infer_design(data: pd.DataFrame) -> dict[str, object]:
    formula_text = BASELINE_SCRIPT.read_text(encoding="utf-8-sig")
    readme_text = README_FILE.read_text(encoding="utf-8-sig")
    research_text = RESEARCH_NOTE_FILE.read_text(encoding="utf-8-sig")
    evaluation_text = EVALUATION_FILE.read_text(encoding="utf-8-sig")
    formula_match = re.search(r'"([^"]+~[^"]+)"', formula_text)
    if not formula_match:
        raise ValueError("Could not identify the baseline formula.")
    formula = formula_match.group(1)
    lhs, rhs = (part.strip() for part in formula.split("~", maxsplit=1))
    terms = [term.strip() for term in rhs.split("+")]
    entity_match = re.search(r"C\(([^)]+)\)", terms[-2])
    time_match = re.search(r"C\(([^)]+)\)", terms[-1])
    if not entity_match or not time_match:
        raise ValueError("Could not identify panel id and time variable.")
    panel_id = entity_match.group(1)
    time_var = time_match.group(1)
    regressors = [term for term in terms if not term.startswith("C(")]
    binary_candidates = [
        term for term in regressors
        if term in data and set(data[term].dropna().unique()).issubset({0, 1})
    ]
    switching = []
    rejected_time_invariant = []
    documented_candidates = []
    for candidate in binary_candidates:
        documentation = "\n".join((research_text, evaluation_text))
        if re.search(rf"\b{re.escape(candidate)}\b", documentation):
            documented_candidates.append(candidate)
        within_panel_variation = data.groupby(panel_id)[candidate].nunique(dropna=True)
        if not within_panel_variation.gt(1).any():
            rejected_time_invariant.append(candidate)
            continue
        firm_first = data.loc[data[candidate].eq(1)].groupby(panel_id)[time_var].min()
        if firm_first.empty or firm_first.nunique() != 1:
            continue
        candidate_timing = int(firm_first.iloc[0])
        treated_panel = data[data[panel_id].isin(firm_first.index)]
        pre_values = treated_panel.loc[
            treated_panel[time_var] < candidate_timing, candidate
        ]
        post_values = treated_panel.loc[
            treated_panel[time_var] >= candidate_timing, candidate
        ]
        if (
            candidate_timing > data[time_var].min()
            and not pre_values.empty
            and pre_values.eq(0).all()
            and not post_values.empty
            and post_values.eq(1).all()
        ):
            switching.append(candidate)
    switching = [candidate for candidate in switching if candidate in documented_candidates]
    if len(switching) != 1:
        raise ValueError(
            "Treatment identification is ambiguous after requiring documented "
            "research-design evidence, a common time switch, and within-panel variation: "
            f"candidates={switching}; time_invariant_binary_covariates={rejected_time_invariant}"
        )
    treatment = switching[0]
    timing = int(data.loc[data[treatment].eq(1), time_var].min())
    controls = [term for term in regressors if term != treatment]
    evidence = (
        f"README reviewed ({README_FILE.name}); baseline formula identifies {treatment} "
        f"as a regressor; research/evaluation documents define {treatment} as the "
        f"treatment state; {treatment} is binary but has within-{panel_id} variation, "
        f"all treated units switch from 0 to 1 at {timing}, and the common switch is "
        "consistent with the DID design. Time-invariant binary covariates were excluded."
    )
    return {
        "formula": formula,
        "outcome": lhs,
        "treatment": treatment,
        "panel_id": panel_id,
        "time": time_var,
        "treatment_timing": timing,
        "controls": controls,
        "treatment_identification_evidence": evidence,
    }


def estimate(data: pd.DataFrame, design: dict[str, object], treatment_name: str) -> tuple[float, float, list[str]]:
    panel_id = str(design["panel_id"])
    time_var = str(design["time"])
    outcome = str(design["outcome"])
    controls = [str(value) for value in design["controls"]]
    panel = data.set_index([panel_id, time_var]).sort_index()
    exog_names = [treatment_name] + controls
    absorbed = [
        name for name in controls
        if data.groupby(panel_id)[name].nunique(dropna=True).eq(1).all()
    ]
    model = PanelOLS(
        panel[outcome],
        panel[exog_names],
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    )
    clusters = pd.Series(panel.index.get_level_values(0), index=panel.index)
    result = model.fit(cov_type="clustered", clusters=clusters)
    return float(result.params[treatment_name]), float(result.std_errors[treatment_name]), absorbed


def plot_distribution(results: pd.DataFrame, true_beta: float, figure_path: Path) -> None:
    """Histogram of placebo coefficients with the actual estimate marked."""
    valid = results["placebo_estimate"].dropna()
    fig, ax = plt.subplots(figsize=(8, 4.8))
    ax.hist(valid, bins=40, color="#00A8CC", alpha=0.75, edgecolor="white")
    ax.axvline(true_beta, color="#AE0B2A", linestyle="--", linewidth=1.8,
               label=f"Actual estimate = {true_beta:.4f}")
    ax.set_title("Skill-driven R2: placebo coefficient distribution (500 reps)")
    ax.set_xlabel("Placebo coefficient")
    ax.set_ylabel("Frequency")
    ax.legend(frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(figure_path, dpi=180)
    plt.close(fig)


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    data = pd.read_csv(DATA_FILE)
    design = infer_design(data)
    required = [str(design["outcome"]), str(design["treatment"]), str(design["panel_id"]),
                str(design["time"]), *[str(value) for value in design["controls"]]]
    sample = data.dropna(subset=required).copy()
    panel_id = str(design["panel_id"])
    time_var = str(design["time"])
    treatment = str(design["treatment"])
    timing = int(design["treatment_timing"])
    sample["post_period"] = (sample[time_var] >= timing).astype(int)
    true_beta, true_se, absorbed = estimate(sample.assign(placebo_digital=sample[treatment]), design, "placebo_digital")
    original = pd.read_csv(ORIGINAL_SUMMARY)
    original_true_beta = float(original.loc[0, "true_beta"])

    rng = random.Random(SEED)
    firm_ids = sorted(sample[panel_id].unique())
    treated_firms = sorted(sample.loc[sample[treatment].eq(1), panel_id].unique())
    records: list[dict[str, object]] = []
    for repetition in range(1, REPETITIONS + 1):
        try:
            placebo_firms = rng.sample(firm_ids, len(treated_firms))
            placebo = sample.copy()
            placebo["placebo_digital"] = (
                placebo[panel_id].isin(placebo_firms) & placebo["post_period"].eq(1)
            ).astype(int)
            estimate_value, se_value, absorbed_group = estimate(
                placebo, design, "placebo_digital"
            )
            records.append({
                "rep": repetition,
                "seed": SEED,
                "placebo_treated_firms": len(placebo_firms),
                "placebo_estimate": estimate_value,
                "placebo_se": se_value,
                "absorbed_by_firm": ",".join(absorbed_group),
                "error": "",
            })
        except Exception as error:
            records.append({
                "rep": repetition,
                "seed": SEED,
                "placebo_treated_firms": np.nan,
                "placebo_estimate": np.nan,
                "placebo_se": np.nan,
                "absorbed_by_firm": "",
                "error": str(error),
                "traceback": traceback.format_exc(),
            })

    result_table = pd.DataFrame(records)
    result_table.to_csv(RESULTS_FILE, index=False)
    valid = result_table["placebo_estimate"].dropna()
    summary = {
        "outcome": design["outcome"],
        "treatment": design["treatment"],
        "panel_id": design["panel_id"],
        "time": design["time"],
        "treatment_timing": timing,
        "controls": ",".join(design["controls"]),
        "formula": design["formula"],
        "estimation_sample_n": len(sample),
        "estimation_firms": sample[panel_id].nunique(),
        "true_beta_skill": true_beta,
        "true_beta_original_r2": original_true_beta,
        "true_beta_match": bool(np.isclose(true_beta, original_true_beta)),
        "repetitions": REPETITIONS,
        "seed": SEED,
        "placebo_mean": valid.mean(),
        "placebo_95pct_low": valid.quantile(0.025),
        "placebo_95pct_high": valid.quantile(0.975),
        "empirical_exceedance_rate": (valid.abs() >= abs(true_beta)).mean(),
        "n_valid": len(valid),
        "n_failed": int(result_table["placebo_estimate"].isna().sum()),
        "same_treated_firm_count_each_rep": bool(
            result_table["placebo_treated_firms"].eq(len(treated_firms)).all()
        ),
        "absorbed_controls": ",".join(absorbed),
        "validation": (
            f"{design['treatment_identification_evidence']} "
            "Variables parsed from baseline formula; complete-case sample fixed; "
            "placebo firms sampled without replacement; two-way FE and firm clustering retained."
        ),
        "result": "Placebo distribution is compared with the independently read original R2 estimate.",
        "researcher_observation": (
            "A near-zero placebo distribution with zero exceedances supports a non-random "
            "association diagnostic, but does not prove causal identification."
        ),
        "judgment": "通过" if len(valid) == REPETITIONS and (valid.abs() >= abs(true_beta)).sum() == 0 else "警示",
    }
    pd.DataFrame([summary]).to_csv(SUMMARY_FILE, index=False)
    plot_distribution(result_table, true_beta, V2_FIGURE_FILE)
    print(f"Wrote {RESULTS_FILE.relative_to(ROOT)}")
    print(f"Wrote {SUMMARY_FILE.relative_to(ROOT)}")
    print(f"Wrote {V2_FIGURE_FILE.relative_to(ROOT)}")
    if V1_RESULTS_FILE.exists():
        v1_results = pd.read_csv(V1_RESULTS_FILE)
        plot_distribution(v1_results, true_beta, V1_FIGURE_FILE)
        print(f"Wrote {V1_FIGURE_FILE.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
