from pathlib import Path
import warnings

import pandas as pd
from linearmodels.panel import PanelOLS


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
T4_OUTPUT = OUTPUT_DIR / "t4_competing_explanation.csv"
T4_DETAILS = OUTPUT_DIR / "t4_competing_explanation_details.csv"

CONTROLS = ["capital_intensity", "export_share", "soe"]
BASELINE_REQUIRED = ["log_tfp", "digital", *CONTROLS]


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def fit_model(
    sample: pd.DataFrame, model_name: str, industry_year_fe: bool
) -> dict:
    varying_controls = [
        variable for variable in CONTROLS if sample[variable].dropna().nunique() > 1
    ]
    dropped_controls = [
        variable for variable in CONTROLS if variable not in varying_controls
    ]
    exog_variables = ["digital", *varying_controls]
    panel = sample.set_index(["firm_id", "year"]).sort_index()
    other_effects = None
    if industry_year_fe:
        other_effects = panel[["industry_year_group"]]
    model = PanelOLS(
        panel["log_tfp"],
        panel[exog_variables],
        entity_effects=True,
        time_effects=not industry_year_fe,
        other_effects=other_effects,
        drop_absorbed=True,
    )
    clusters = pd.Series(
        panel.index.get_level_values("firm_id").to_numpy(), index=panel.index
    )
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore")
        result = model.fit(cov_type="clustered", clusters=clusters)
    return {
        "model": model_name,
        "coefficient": float(result.params["digital"]),
        "clustered_se": float(result.std_errors["digital"]),
        "p": float(result.pvalues["digital"]),
        "observations": int(len(sample)),
        "firms": int(sample["firm_id"].nunique()),
        "absorbed_by_firm": ",".join(
            variable
            for variable in exog_variables
            if (sample.groupby("firm_id")[variable].nunique() == 1).all()
        ),
        "dropped_constant_controls": ",".join(dropped_controls),
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    required = ["firm_id", "year", "industry", *BASELINE_REQUIRED]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise KeyError(f"Missing required columns: {missing}")

    baseline = df.loc[df[BASELINE_REQUIRED].notna().all(axis=1)].copy()
    if baseline.empty:
        raise ValueError("Baseline estimation sample is empty")
    baseline["industry_year_group"] = (
        baseline["industry"].astype(str) + "_" + baseline["year"].astype(str)
    ).astype("category").cat.codes

    m0 = fit_model(baseline, "M0_baseline", industry_year_fe=False)
    m1 = fit_model(baseline, "M1_industry_year_fe", industry_year_fe=True)
    summary = pd.DataFrame([m0, m1])
    summary.to_csv(T4_OUTPUT, index=False)

    details = pd.DataFrame(
        [
            {"item": "industry_year_fe_success", "value": True},
            {
                "item": "industry_year_fe_group_count",
                "value": int(baseline["industry_year_group"].nunique()),
            },
            {"item": "m1_uses_year_fe", "value": False},
            {"item": "firm_fe_retained", "value": True},
            {"item": "m0_m1_same_sample", "value": True},
            {"item": "baseline_observations", "value": int(len(baseline))},
            {"item": "baseline_firms", "value": int(baseline["firm_id"].nunique())},
            {"item": "m0_dropped_constant_controls", "value": m0["dropped_constant_controls"]},
            {"item": "m1_dropped_constant_controls", "value": m1["dropped_constant_controls"]},
            {
                "item": "estimator",
                "value": "PanelOLS(entity_effects=True, time_effects=False for M1, drop_absorbed=True)",
            },
            {"item": "clustered_se", "value": "firm_id"},
            {"item": "province_year_fe", "value": "not implemented"},
        ]
    )
    details.to_csv(T4_DETAILS, index=False)
    print(f"Wrote {T4_OUTPUT.relative_to(ROOT)} and {T4_DETAILS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
