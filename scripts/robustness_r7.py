from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
R7_SUMMARY = OUTPUT_DIR / "r7_sample_adjustments.csv"
R7_DETAILS = OUTPUT_DIR / "r7_sample_details.csv"

BASELINE_CONTROLS = ["capital_intensity", "export_share", "soe"]
BASELINE_REQUIRED = ["log_tfp", "digital"] + BASELINE_CONTROLS


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def fit_panel(df_sample: pd.DataFrame) -> dict:
    d_panel = df_sample.set_index(["firm_id", "year"]).sort_index()
    exog_vars = ["digital"] + BASELINE_CONTROLS
    model = PanelOLS(
        d_panel["log_tfp"],
        d_panel[exog_vars],
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    )
    clusters = pd.Series(
        d_panel.index.get_level_values(0).to_numpy(), index=d_panel.index
    )
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore")
        result = model.fit(cov_type="clustered", clusters=clusters)

    if "digital" in result.params.index:
        estimate = float(result.params["digital"])
        std_error = float(result.std_errors["digital"])
        t_value = float(result.tstats["digital"])
        p_value = float(result.pvalues["digital"])
    else:
        estimate = std_error = t_value = p_value = np.nan

    absorbed = []
    for variable in exog_vars:
        nunique_by_firm = df_sample.groupby("firm_id")[variable].nunique()
        if (nunique_by_firm == 1).all():
            absorbed.append(variable)

    firm_treatment = df_sample.groupby("firm_id")["treated"].first()
    return {
        "observations": int(len(df_sample)),
        "firms": int(df_sample["firm_id"].nunique()),
        "treated_firms": int((firm_treatment == 1).sum()),
        "control_firms": int((firm_treatment == 0).sum()),
        "estimate": estimate,
        "clustered_se": std_error,
        "t": t_value,
        "p": p_value,
        "absorbed_by_firm": ",".join(absorbed) if absorbed else "",
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()

    missing_columns = [
        column
        for column in BASELINE_REQUIRED + ["firm_size", "industry", "year", "firm_id", "treated"]
        if column not in df.columns
    ]
    if missing_columns:
        raise KeyError(f"Missing required columns: {missing_columns}")

    baseline_mask = df[BASELINE_REQUIRED].notna().all(axis=1)
    df_m0 = df.loc[baseline_mask].copy()
    if df_m0.empty:
        raise ValueError("Baseline estimation sample is empty")

    details = [
        {"item": "estimator", "value": "PanelOLS(entity_effects=True, time_effects=True, drop_absorbed=True)"},
        {"item": "clustered_se", "value": "firm_id"},
        {"item": "baseline_required_variables", "value": ",".join(BASELINE_REQUIRED)},
    ]

    industry_values = sorted(df_m0["industry"].dropna().astype(str).unique())
    electronic_labels = [
        value for value in industry_values if "electronic" in value.casefold()
    ]
    if not electronic_labels:
        raise ValueError(
            f"Could not identify an electronic industry label in actual data: {industry_values}"
        )
    details.append({"item": "industry_labels_in_baseline", "value": "|".join(industry_values)})
    details.append({"item": "electronic_industry_labels_excluded_m1", "value": "|".join(electronic_labels)})

    pre_period = df_m0[df_m0["year"].between(2016, 2019)]
    pre_size = (
        pre_period.dropna(subset=["firm_size"])
        .groupby("firm_id")["firm_size"]
        .mean()
    )
    baseline_firms = pd.Index(df_m0["firm_id"].unique())
    missing_pre_size = baseline_firms.difference(pre_size.index)
    if len(missing_pre_size):
        raise ValueError(
            "Cannot construct pre-treatment firm_size for baseline firms: "
            + ",".join(map(str, missing_pre_size.tolist()))
        )
    p5 = float(pre_size.quantile(0.05))
    p95 = float(pre_size.quantile(0.95))
    extreme_firms = pre_size[(pre_size < p5) | (pre_size > p95)].index
    details.extend(
        [
            {"item": "m2_firm_size_construction", "value": "2016-2019 firm-level mean"},
            {"item": "m2_firm_size_p5_cutoff", "value": p5},
            {"item": "m2_firm_size_p95_cutoff", "value": p95},
            {"item": "m2_excluded_firm_count", "value": int(len(extreme_firms))},
            {"item": "m2_excluded_firms", "value": "|".join(map(str, extreme_firms.tolist()))},
        ]
    )
    details.extend(
        [
            {"item": "m1_excluded_observations", "value": int(df_m0["industry"].astype(str).isin(electronic_labels).sum())},
            {"item": "m1_excluded_firms", "value": int(df_m0.loc[df_m0["industry"].astype(str).isin(electronic_labels), "firm_id"].nunique())},
            {"item": "m3_year_range", "value": "2018-2022"},
        ]
    )

    samples = {
        "M0_baseline": df_m0,
        "M1_exclude_electronics": df_m0[
            ~df_m0["industry"].astype(str).isin(electronic_labels)
        ].copy(),
        "M2_exclude_size_extremes": df_m0[
            ~df_m0["firm_id"].isin(extreme_firms)
        ].copy(),
        "M3_years_2018_2022": df_m0[df_m0["year"].between(2018, 2022)].copy(),
    }

    results = {model: fit_panel(sample) for model, sample in samples.items()}
    baseline_estimate = results["M0_baseline"]["estimate"]
    summary_rows = []
    for model, result in results.items():
        estimate = result["estimate"]
        abs_change = (
            float(abs(estimate - baseline_estimate))
            if not np.isnan(estimate) and not np.isnan(baseline_estimate)
            else np.nan
        )
        pct_change = (
            float(abs_change / abs(baseline_estimate) * 100)
            if not np.isnan(abs_change) and baseline_estimate != 0
            else np.nan
        )
        summary_rows.append(
            {
                "model": model,
                **result,
                "abs_change_vs_M0": abs_change,
                "pct_change_vs_M0": pct_change,
            }
        )

    pd.DataFrame(summary_rows).to_csv(R7_SUMMARY, index=False)
    pd.DataFrame(details).to_csv(R7_DETAILS, index=False)
    print(f"Wrote {R7_SUMMARY.relative_to(ROOT)} and {R7_DETAILS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
