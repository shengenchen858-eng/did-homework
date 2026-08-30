from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
T2_OUTPUT = OUTPUT_DIR / "t2_heterogeneity.csv"
T2_DETAILS = OUTPUT_DIR / "t2_heterogeneity_details.csv"

CONTROLS = ["capital_intensity", "export_share", "soe"]
BASELINE_REQUIRED = ["log_tfp", "digital", *CONTROLS]


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def estimate_group(df_group: pd.DataFrame) -> dict:
    panel = df_group.set_index(["firm_id", "year"]).sort_index()
    varying_controls = [
        variable
        for variable in CONTROLS
        if df_group[variable].dropna().nunique() > 1
    ]
    dropped_controls = [variable for variable in CONTROLS if variable not in varying_controls]
    exog_variables = ["digital", *varying_controls]
    exog = panel[exog_variables]
    model = PanelOLS(
        panel["log_tfp"],
        exog,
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

    if "digital" in result.params.index:
        coefficient = float(result.params["digital"])
        clustered_se = float(result.std_errors["digital"])
        t_value = float(result.tstats["digital"])
        p_value = float(result.pvalues["digital"])
    else:
        coefficient = clustered_se = t_value = p_value = np.nan

    absorbed = []
    for variable in exog_variables:
        if (df_group.groupby("firm_id")[variable].nunique() == 1).all():
            absorbed.append(variable)
    return {
        "coefficient": coefficient,
        "clustered_se": clustered_se,
        "t": t_value,
        "p": p_value,
        "observations": int(len(df_group)),
        "firms": int(df_group["firm_id"].nunique()),
        "absorbed_by_firm": ",".join(absorbed) if absorbed else "",
        "dropped_constant_controls": ",".join(dropped_controls),
    }


def estimate_interaction(
    df_sample: pd.DataFrame, group_variable: str, interaction_variable: str
) -> dict:
    sample = df_sample.copy()
    sample[interaction_variable] = sample["digital"] * sample[group_variable]
    varying_controls = [
        variable
        for variable in CONTROLS
        if sample[variable].dropna().nunique() > 1
    ]
    exog_variables = ["digital", *varying_controls]
    if group_variable not in exog_variables:
        exog_variables.append(group_variable)
    exog_variables.append(interaction_variable)
    panel = sample.set_index(["firm_id", "year"]).sort_index()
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
    return {
        "coefficient": float(result.params[interaction_variable]),
        "clustered_se": float(result.std_errors[interaction_variable]),
        "p": float(result.pvalues[interaction_variable]),
        "dropped_constant_controls": ",".join(
            variable for variable in CONTROLS if variable not in varying_controls
        ),
    }


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    required = ["firm_id", "year", "industry", "soe", "firm_size", *BASELINE_REQUIRED]
    missing = [column for column in required if column not in df.columns]
    if missing:
        raise KeyError(f"Missing required columns: {missing}")

    baseline = df.loc[df[BASELINE_REQUIRED].notna().all(axis=1)].copy()
    if baseline.empty:
        raise ValueError("Baseline estimation sample is empty")

    pre = baseline[baseline["year"].between(2016, 2019)]
    pre_size = pre.groupby("firm_id")["firm_size"].mean()
    baseline_firms = pd.Index(baseline["firm_id"].unique())
    missing_size = baseline_firms.difference(pre_size.index)
    if len(missing_size):
        raise ValueError(
            "Missing 2016-2019 firm_size for firms: "
            + ",".join(map(str, missing_size.tolist()))
        )
    size_median = float(pre_size.median())
    size_group = pd.Series(
        np.where(pre_size > size_median, "large", "small"),
        index=pre_size.index,
        name="size_group",
    )
    baseline = baseline.merge(
        size_group, on="firm_id", how="left", validate="many_to_one"
    )

    groups = {
        "industry_electronics": baseline[baseline["industry"] == "electronics"].copy(),
        "industry_textile": baseline[baseline["industry"] == "textile"].copy(),
        "ownership_soe": baseline[baseline["soe"] == 1].copy(),
        "ownership_non_soe": baseline[baseline["soe"] == 0].copy(),
        "size_large": baseline[baseline["size_group"] == "large"].copy(),
        "size_small": baseline[baseline["size_group"] == "small"].copy(),
    }
    results = []
    group_drops = []
    for group, sample in groups.items():
        result = estimate_group(sample)
        results.append({"group": group, **result})
        group_drops.append(
            {
                "item": f"{group}_dropped_constant_controls",
                "value": result["dropped_constant_controls"],
            }
        )

    interaction_tests = {
        "industry_digital_x_electronics": (
            baseline[baseline["industry"].isin(["electronics", "textile"])],
            "electronics_indicator",
            "digital_x_electronics",
        ),
        "ownership_digital_x_soe": (
            baseline,
            "soe",
            "digital_x_soe",
        ),
        "size_digital_x_large": (
            baseline,
            "large_indicator",
            "digital_x_large",
        ),
    }
    interaction_results = {}
    for name, (sample, group_variable, interaction_variable) in interaction_tests.items():
        if group_variable == "electronics_indicator":
            sample = sample.copy()
            sample[group_variable] = (sample["industry"] == "electronics").astype(int)
        elif group_variable == "large_indicator":
            sample = sample.copy()
            sample[group_variable] = (sample["size_group"] == "large").astype(int)
        interaction_results[name] = estimate_interaction(
            sample, group_variable, interaction_variable
        )

    details = [
        {
            "item": "estimator",
            "value": "PanelOLS(entity_effects=True, time_effects=True, drop_absorbed=True)",
        },
        {"item": "clustered_se", "value": "firm_id"},
        {"item": "dependent_variable", "value": "log_tfp"},
        {"item": "core_variable", "value": "digital"},
        {"item": "controls", "value": ",".join(CONTROLS)},
        {"item": "baseline_observations", "value": int(len(baseline))},
        {"item": "baseline_firms", "value": int(baseline["firm_id"].nunique())},
        {"item": "industry_groups", "value": "electronics vs textile"},
        {"item": "ownership_groups", "value": "soe=1 vs soe=0"},
        {"item": "size_group_source_period", "value": "2016-2019 only"},
        {"item": "size_group_measure", "value": "firm-level mean firm_size"},
        {"item": "size_group_cutoff", "value": size_median},
        {"item": "size_group_definition", "value": "large if above median; small if at or below median"},
        {"item": "size_group_identity_fixed_by_firm", "value": True},
        {"item": "size_group_firms_large", "value": int((size_group == "large").sum())},
        {"item": "size_group_firms_small", "value": int((size_group == "small").sum())},
        {"item": "groups_successfully_estimated", "value": len(results) == 6},
        *group_drops,
    ]
    for name, result in interaction_results.items():
        details.extend(
            [
                {"item": f"{name}_coefficient", "value": result["coefficient"]},
                {"item": f"{name}_clustered_se", "value": result["clustered_se"]},
                {"item": f"{name}_p_value", "value": result["p"]},
                {
                    "item": f"{name}_dropped_constant_controls",
                    "value": result["dropped_constant_controls"],
                },
            ]
        )
    pd.DataFrame(results).to_csv(T2_OUTPUT, index=False)
    pd.DataFrame(details).to_csv(T2_DETAILS, index=False)
    print(f"Wrote {T2_OUTPUT.relative_to(ROOT)} and {T2_DETAILS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
