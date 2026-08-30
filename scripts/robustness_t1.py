from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
T1_SUMMARY = OUTPUT_DIR / "t1_digital_intensity.csv"
T1_DETAILS = OUTPUT_DIR / "t1_digital_intensity_details.csv"

BASELINE_CONTROLS = ["capital_intensity", "export_share", "soe"]
BASELINE_REQUIRED = ["log_tfp", "digital"] + BASELINE_CONTROLS


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def fit_panel(df_sample: pd.DataFrame, treatment_variable: str) -> dict:
    d_panel = df_sample.set_index(["firm_id", "year"]).sort_index()
    exog_variables = [treatment_variable] + BASELINE_CONTROLS
    model = PanelOLS(
        d_panel["log_tfp"],
        d_panel[exog_variables],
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

    if treatment_variable in result.params.index:
        estimate = float(result.params[treatment_variable])
        std_error = float(result.std_errors[treatment_variable])
        t_value = float(result.tstats[treatment_variable])
        p_value = float(result.pvalues[treatment_variable])
    else:
        estimate = std_error = t_value = p_value = np.nan

    absorbed = []
    for variable in exog_variables:
        if (df_sample.groupby("firm_id")[variable].nunique() == 1).all():
            absorbed.append(variable)
    return {
        "coefficient": estimate,
        "clustered_se": std_error,
        "t": t_value,
        "p": p_value,
        "observations": int(len(df_sample)),
        "absorbed_by_firm": ",".join(absorbed) if absorbed else "",
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    required_columns = [
        "firm_id",
        "year",
        "treated",
        "managerial_capability",
        *BASELINE_REQUIRED,
    ]
    missing_columns = [column for column in required_columns if column not in df.columns]
    if missing_columns:
        raise KeyError(f"Missing required columns: {missing_columns}")

    baseline_mask = df[BASELINE_REQUIRED].notna().all(axis=1)
    df_sample = df.loc[baseline_mask].copy()
    pre = df_sample[df_sample["year"].between(2016, 2019)]
    pre_counts = pre.groupby("firm_id")["managerial_capability"].count()
    pre_firms = pd.Index(df_sample["firm_id"].unique())
    complete_pre_firms = pre_counts[pre_counts == 4].index
    missing_pre_firms = pre_firms.difference(complete_pre_firms)
    if len(missing_pre_firms):
        raise ValueError(
            "managerial_capability is not complete for 2016-2019 firms: "
            + ",".join(map(str, missing_pre_firms.tolist()))
        )

    mc_pre_mean = pre.groupby("firm_id")["managerial_capability"].mean()
    firm_treated = df_sample.groupby("firm_id")["treated"].first()
    treated_firms = firm_treated[firm_treated == 1].index
    control_firms = firm_treated[firm_treated == 0].index
    treated_mc = mc_pre_mean.loc[treated_firms]
    mc_min = float(treated_mc.min())
    mc_max = float(treated_mc.max())
    if mc_max == mc_min:
        raise ValueError("treated mc_pre_mean has no variation; cannot construct intensity_raw")
    intensity_raw = (treated_mc - mc_min) / (mc_max - mc_min)
    raw_mean = float(intensity_raw.mean())
    if raw_mean == 0:
        raise ValueError("treated intensity_raw mean is zero; cannot construct intensity_score")

    intensity_score = pd.Series(0.0, index=mc_pre_mean.index, name="intensity_score")
    intensity_score.loc[treated_firms] = intensity_raw / raw_mean
    df_sample = df_sample.merge(intensity_score, on="firm_id", how="left", validate="many_to_one")
    df_sample["digital_intensity"] = (
        df_sample["treated"] * (df_sample["year"] >= 2020).astype(int)
        * df_sample["intensity_score"]
    )

    m0 = fit_panel(df_sample, "digital")
    m1 = fit_panel(df_sample, "digital_intensity")
    summary_rows = []
    for model, result in [("M0_binary_digital", m0), ("M1_continuous_intensity", m1)]:
        summary_rows.append(
            {
                "model": model,
                **result,
            }
        )

    post_treated = df_sample[
        (df_sample["treated"] == 1) & (df_sample["year"] >= 2020)
    ]["digital_intensity"]
    details = [
        {"item": "formula", "value": "digital_intensity = treated * I(year >= 2020) * intensity_score"},
        {"item": "mc_pre_period", "value": "2016-2019 only"},
        {"item": "mc_pre_complete_for_all_estimation_firms", "value": True},
        {"item": "treated_firms", "value": int(len(treated_firms))},
        {"item": "control_firms", "value": int(len(control_firms))},
        {"item": "treated_mc_pre_mean_mean", "value": float(treated_mc.mean())},
        {"item": "treated_mc_pre_mean_std", "value": float(treated_mc.std())},
        {"item": "treated_mc_pre_mean_min", "value": float(treated_mc.min())},
        {"item": "treated_mc_pre_mean_median", "value": float(treated_mc.median())},
        {"item": "treated_mc_pre_mean_max", "value": float(treated_mc.max())},
        {"item": "mc_min", "value": mc_min},
        {"item": "mc_max", "value": mc_max},
        {"item": "intensity_raw_mean", "value": raw_mean},
        {"item": "intensity_raw_min", "value": float(intensity_raw.min())},
        {"item": "intensity_raw_max", "value": float(intensity_raw.max())},
        {"item": "treated_intensity_score_min", "value": float(intensity_score.loc[treated_firms].min())},
        {"item": "treated_intensity_score_mean", "value": float(intensity_score.loc[treated_firms].mean())},
        {"item": "treated_intensity_score_max", "value": float(intensity_score.loc[treated_firms].max())},
        {"item": "treated_intensity_score_nonnegative", "value": bool((intensity_score.loc[treated_firms] >= 0).all())},
        {"item": "pre_2020_digital_intensity_all_zero", "value": bool((df_sample.loc[df_sample["year"] < 2020, "digital_intensity"] == 0).all())},
        {"item": "control_digital_intensity_all_zero", "value": bool((df_sample.loc[df_sample["treated"] == 0, "digital_intensity"] == 0).all())},
        {"item": "treated_post_intensity_has_continuous_variation", "value": bool(post_treated.nunique() > 1)},
        {"item": "m0_m1_same_estimation_sample", "value": True},
        {"item": "m1_unit", "value": "coefficient is the log_tfp change associated with a one-unit increase in intensity_score after 2020 among treated firms"},
        {"item": "estimator", "value": "PanelOLS(entity_effects=True, time_effects=True, drop_absorbed=True)"},
        {"item": "clustered_se", "value": "firm_id"},
    ]
    pd.DataFrame(summary_rows).to_csv(T1_SUMMARY, index=False)
    pd.DataFrame(details).to_csv(T1_DETAILS, index=False)
    print(f"Wrote {T1_SUMMARY.relative_to(ROOT)} and {T1_DETAILS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
