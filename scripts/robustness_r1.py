from pathlib import Path
import warnings

import numpy as np
import pandas as pd

# Use linearmodels for absorbed FE estimation
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
OUTPUT_DIR = ROOT / "output"
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
R1_OUTPUT = OUTPUT_DIR / "r1_parallel_trends.csv"
STATA_EVENT_FILE = OUTPUT_DIR / "stata_event_study.csv"


def load_data() -> pd.DataFrame:
    if not DATA_FILE.exists():
        raise FileNotFoundError(
            f"Missing {DATA_FILE}. Run scripts/generate_synthetic_did.py first."
        )
    return pd.read_csv(DATA_FILE)


def build_event_dummies(df: pd.DataFrame, kmin: int = -4, kmax: int = 4) -> pd.DataFrame:
    # Create event dummies named as in the Stata script: event_m4, event_m3, event_m2, event_m1, event_p0, ...
    for k in range(kmin, kmax + 1):
        if k < 0:
            name = f"event_m{abs(k)}"
        else:
            name = f"event_p{k}"
        df[name] = ((df["treated"] == 1) & (df["relative_year"] == k)).astype(int)
    # Keep event_m1 column in data but do not include in regression (baseline)
    return df


def estimate_event_study(df: pd.DataFrame):
    # Ordering of terms: m4,m3,m2, p0,p1,p2,p3,p4 (omit m1 as baseline)
    ordered_terms = []
    for k in range(-4, 0):
        if k == -1:
            continue
        ordered_terms.append(f"event_m{abs(k)}")
    for k in range(0, 5):
        ordered_terms.append(f"event_p{k}")
    ordered_terms = [t for t in ordered_terms if t in df.columns]

    controls = ["capital_intensity", "export_share", "soe"]

    # Prepare panel data with MultiIndex (entity, time)
    df_panel = df.set_index(["firm_id", "year"]).sort_index()

    # Exogenous regressors (do not include constant)
    exog_vars = ordered_terms + controls
    exog = df_panel[exog_vars]

    # Dependent variable
    dep = df_panel["log_tfp"]

    # Detect absorbed-by-firm variables (constant within firm)
    absorbed_by_firm = []
    for v in controls:
        # If variable has no within-firm variation (nunique per firm == 1 for all firms), it's absorbed
        nunique_by_firm = df.groupby("firm_id")[v].nunique()
        if (nunique_by_firm == 1).all():
            absorbed_by_firm.append(v)

    # Build PanelOLS model with entity and time effects, drop absorbed columns
    model = PanelOLS(dep, exog, entity_effects=True, time_effects=True, drop_absorbed=True)

    # Fit with cluster-robust SE at firm level
    # clusters: use entity index (firm_id)
    # clusters must be aligned with the panel index; provide a Series with same index
    clusters = pd.Series(df_panel.index.get_level_values(0).to_numpy(), index=df_panel.index)
    res = model.fit(cov_type="clustered", clusters=clusters)

    n_obs = df_panel.shape[0]
    return res, ordered_terms, absorbed_by_firm, n_obs


def run_joint_wald(res, pre_terms):
    # Extract parameter vector and covariance
    params = res.params
    cov = res.cov

    # Select only pre_terms present in params
    present = [t for t in pre_terms if t in params.index]
    if len(present) == 0:
        raise ValueError("No pre-treatment terms found in estimated parameters")

    b = params.loc[present].values.reshape(-1, 1)
    V = cov.loc[present, present].values

    # Wald statistic (chi2): W = b' V^{-1} b
    try:
        Vinv = np.linalg.inv(V)
    except np.linalg.LinAlgError:
        # Use pseudo-inverse if singular
        Vinv = np.linalg.pinv(V)
    W = float((b.T @ Vinv @ b).squeeze())
    df_num = len(present)

    # p-value from chi2
    from scipy.stats import chi2

    p_value_chi2 = 1.0 - chi2.cdf(W, df_num)

    return {"wald_chi2": W, "p_value_chi2": p_value_chi2, "df_num": df_num}


def save_results(res, ordered_terms, joint_res, absorbed_by_firm, n_obs, n_clusters):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    rows = []
    # Regression info
    rows.append({"item": "estimator", "value": "PanelOLS(entity_effects=True, time_effects=True, drop_absorbed=True)"})
    rows.append({"item": "baseline_period", "value": "relative_year == -1"})

    pre_terms = [t for t in ordered_terms if t.startswith("event_m")]
    rows.append({"item": "pre_treatment_terms", "value": ",".join(pre_terms)})

    # Coefficients and clustered SE for pre-terms
    for t in pre_terms:
        if t in res.params.index:
            est = float(res.params[t])
            se = float(res.std_errors[t])
            rows.append({"item": f"coef_{t}_estimate", "value": est})
            rows.append({"item": f"coef_{t}_std_error", "value": se})
        else:
            rows.append({"item": f"coef_{t}_estimate", "value": float('nan')})
            rows.append({"item": f"coef_{t}_std_error", "value": float('nan')})

    # Joint Wald chi2 (already computed)
    rows.append({"item": "joint_wald_chi2", "value": joint_res.get("wald_chi2")})
    rows.append({"item": "joint_p_value_chi2", "value": joint_res.get("p_value_chi2")})
    rows.append({"item": "joint_df_num", "value": joint_res.get("df_num")})

    # Also compute F-form statistic using numerator df = q and denom df = n_clusters - 1
    q = joint_res.get("df_num")
    W = joint_res.get("wald_chi2")
    from scipy.stats import f as fdist
    if q is not None and q > 0 and W is not None:
        F_stat = float(W / float(q))
        df_denom = int(n_clusters - 1)
        p_value_f = 1.0 - fdist.cdf(F_stat, q, df_denom)
        rows.append({"item": "joint_f_statistic", "value": F_stat})
        rows.append({"item": "joint_p_value_f", "value": p_value_f})
        rows.append({"item": "joint_df_denom_cluster_minus1", "value": df_denom})
    else:
        rows.append({"item": "joint_f_statistic", "value": float('nan')})
        rows.append({"item": "joint_p_value_f", "value": float('nan')})
        rows.append({"item": "joint_df_denom_cluster_minus1", "value": ""})

    # Sample size and obs
    rows.append({"item": "n_obs", "value": int(n_obs)})
    rows.append({"item": "n_clusters", "value": int(n_clusters)})

    # Absorbed variables
    rows.append({"item": "absorbed_by_firm", "value": ",".join(absorbed_by_firm) if absorbed_by_firm else ""})

    # If Stata event study exists, compute differences for pre-terms
    try:
        stata = pd.read_csv(STATA_EVENT_FILE)
        stata_map = {int(r): (float(e), float(s)) for r, e, s in zip(stata['relative_year'], stata['estimate'], stata['std_error'])}
        for k, t in zip([-4, -3, -2], pre_terms[:3]):
            if t in res.params.index and k in stata_map:
                py_est = float(res.params[t])
                py_se = float(res.std_errors[t])
                st_est, st_se = stata_map[k]
                rows.append({"item": f"diff_estimate_{t}", "value": py_est - st_est})
                rows.append({"item": f"diff_std_error_{t}", "value": py_se - st_se})
    except Exception:
        # ignore if Stata file missing or malformed
        pass

    df_out = pd.DataFrame(rows)
    df_out.to_csv(R1_OUTPUT, index=False)


def main():
    data = load_data()
    # Verify key assumptions
    if not (data["adoption_year"].isin([2020, 9999]).all()):
        print("Warning: adoption_year contains values other than 2020 or 9999. Check data.")

    data = build_event_dummies(data, -4, 4)

    res, ordered_terms, absorbed_by_firm, n_obs = estimate_event_study(data)

    pre_treat_terms = [t for t in ordered_terms if t.startswith("event_m")]

    joint = run_joint_wald(res, pre_treat_terms)

    # number of clusters (firms)
    n_clusters = int(data['firm_id'].nunique())

    save_results(res, ordered_terms, joint, absorbed_by_firm, n_obs, n_clusters)

    print(f"Wrote {R1_OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
