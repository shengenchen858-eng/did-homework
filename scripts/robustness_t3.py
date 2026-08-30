from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
T3_OUTPUT = OUTPUT_DIR / "t3_managerial_complementarity.csv"
T3_DETAILS = OUTPUT_DIR / "t3_managerial_complementarity_details.csv"

CONTROLS = ["capital_intensity", "export_share", "soe"]
BASELINE_REQUIRED = ["log_tfp", "digital", *CONTROLS]


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def fit_panel(df_sample: pd.DataFrame, exog_variables: list[str]) -> dict:
    panel = df_sample.set_index(["firm_id", "year"]).sort_index()
    model = PanelOLS(
        panel["log_tfp"],
        panel[exog_variables],
        entity_effects=True,
        time_effects=True,
        drop_absorbed=True,
    )
    clusters = pd.Series(
        panel.index.get_level_values("firm_id").to_numpy(), index=panel.index
    )
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore")
        result = model.fit(cov_type="clustered", clusters=clusters)

    values = {}
    for variable in exog_variables:
        if variable in result.params.index:
            values[variable] = {
                "coefficient": float(result.params[variable]),
                "clustered_se": float(result.std_errors[variable]),
                "t": float(result.tstats[variable]),
                "p": float(result.pvalues[variable]),
            }
    return {
        "observations": int(len(df_sample)),
        "firms": int(df_sample["firm_id"].nunique()),
        "absorbed_by_firm": ",".join(
            variable
            for variable in exog_variables
            if (df_sample.groupby("firm_id")[variable].nunique() == 1).all()
        ),
        "values": values,
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    required = ["firm_id", "year", "managerial_capability", *BASELINE_REQUIRED]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise KeyError(f"Missing required columns: {missing}")

    baseline = df.loc[df[BASELINE_REQUIRED].notna().all(axis=1)].copy()
    pre = baseline[baseline["year"].between(2016, 2019)]
    pre_counts = pre.groupby("firm_id")["managerial_capability"].count()
    firms = pd.Index(baseline["firm_id"].unique())
    incomplete = firms.difference(pre_counts[pre_counts == 4].index)
    if len(incomplete):
        raise ValueError(
            "managerial_capability is incomplete in 2016-2019 for firms: "
            + ",".join(map(str, incomplete.tolist()))
        )

    mc_pre_mean = pre.groupby("firm_id")["managerial_capability"].mean()
    baseline = baseline.merge(
        mc_pre_mean.rename("mc_pre_mean"),
        on="firm_id",
        how="left",
        validate="many_to_one",
    )
    baseline["digital_x_mc"] = baseline["digital"] * baseline["mc_pre_mean"]

    m0 = fit_panel(baseline, ["digital", *CONTROLS])
    m1 = fit_panel(baseline, ["digital", "digital_x_mc", *CONTROLS])
    rows = []
    for model, result in [("M0_baseline", m0), ("M1_complementarity", m1)]:
        row = {
            "model": model,
            "observations": result["observations"],
            "firms": result["firms"],
            "absorbed_by_firm": result["absorbed_by_firm"],
        }
        for variable in ["digital", "digital_x_mc"]:
            values = result["values"].get(variable, {})
            row[f"{variable}_coefficient"] = values.get("coefficient", np.nan)
            row[f"{variable}_clustered_se"] = values.get("clustered_se", np.nan)
            row[f"{variable}_t"] = values.get("t", np.nan)
            row[f"{variable}_p"] = values.get("p", np.nan)
        rows.append(row)

    details = [
        {"item": "mc_source_period", "value": "2016-2019 only"},
        {"item": "mc_pre_mean_missing_count", "value": int(mc_pre_mean.isna().sum())},
        {"item": "mc_pre_complete_for_all_estimation_firms", "value": len(incomplete) == 0},
        {"item": "construction", "value": "digital_x_mc = digital * mc_pre_mean"},
        {"item": "m0_m1_same_sample", "value": True},
        {"item": "observations", "value": int(len(baseline))},
        {"item": "firms", "value": int(baseline["firm_id"].nunique())},
        {"item": "digital_x_mc_coefficient", "value": rows[1]["digital_x_mc_coefficient"]},
        {"item": "digital_x_mc_clustered_se", "value": rows[1]["digital_x_mc_clustered_se"]},
        {"item": "digital_x_mc_p", "value": rows[1]["digital_x_mc_p"]},
        {"item": "managerial_capability_level_term", "value": "not included; time-invariant level is absorbed by firm FE"},
        {"item": "estimator", "value": "PanelOLS(entity_effects=True, time_effects=True, drop_absorbed=True)"},
        {"item": "clustered_se", "value": "firm_id"},
    ]
    pd.DataFrame(rows).to_csv(T3_OUTPUT, index=False)
    pd.DataFrame(details).to_csv(T3_DETAILS, index=False)
    print(f"Wrote {T3_OUTPUT.relative_to(ROOT)} and {T3_DETAILS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
