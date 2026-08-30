from pathlib import Path
import sys
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
R4_OUTPUT = OUTPUT_DIR / "r4_control_sets.csv"

BASELINE_CONTROLS = ["capital_intensity", "export_share", "soe"]


def load_data():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def detect_absorbed(df, vars_to_check):
    absorbed = []
    for v in vars_to_check:
        nunique_by_firm = df.groupby('firm_id')[v].nunique()
        if (nunique_by_firm == 1).all():
            absorbed.append(v)
    return absorbed


def estimate_panel(df_sample, exog_vars):
    # prepare panel
    d_panel = df_sample.set_index(['firm_id', 'year']).sort_index()
    exog = d_panel[exog_vars]
    dep = d_panel['log_tfp']

    model = PanelOLS(dep, exog, entity_effects=True, time_effects=True, drop_absorbed=True)
    clusters = pd.Series(d_panel.index.get_level_values(0).to_numpy(), index=d_panel.index)
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore')
        res = model.fit(cov_type='clustered', clusters=clusters)

    if 'digital' in res.params.index:
        est = float(res.params['digital'])
        se = float(res.std_errors['digital'])
        t = float(res.tstats['digital'])
        p = float(res.pvalues['digital'])
    else:
        est = se = t = p = np.nan

    absorbed = []
    # find which of exog_vars were absorbed by firm FE (PanelOLS reported drop_absorbed) -> we detect via within-firm variation
    absorbed = detect_absorbed(df_sample, exog_vars)

    return {'estimate': est, 'std_error': se, 't_value': t, 'p_value': p, 'n_obs': int(d_panel.shape[0]), 'absorbed_by_firm': ','.join(absorbed) if absorbed else ''}


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()

    # Ensure firm_size exists
    if 'firm_size' not in df.columns:
        raise SystemExit('firm_size not found in data; aborting as per R4 requirement')

    # Determine common sample: must have non-missing values for outcome, treatment, baseline controls, firm_size
    required_vars = ['log_tfp', 'digital'] + BASELINE_CONTROLS + ['firm_size']
    missing_mask = df[required_vars].notna().all(axis=1)
    df_sample = df.loc[missing_mask].copy()

    # Verify sample non-empty
    if df_sample.empty:
        raise SystemExit('No observations with complete cases for required variables; aborting')

    n_sample = int(df_sample.shape[0])

    # Build exog sets for M1, M2, M3
    M1_exog = ['digital']
    M2_exog = ['digital'] + BASELINE_CONTROLS
    M3_exog = ['digital'] + BASELINE_CONTROLS + ['firm_size']

    # Estimate each model on the same df_sample
    res_M1 = estimate_panel(df_sample, M1_exog)
    res_M2 = estimate_panel(df_sample, M2_exog)
    res_M3 = estimate_panel(df_sample, M3_exog)

    # Compute changes relative to baseline (M2)
    def abs_and_pct(beta, beta_ref):
        if np.isnan(beta) or np.isnan(beta_ref) or beta_ref == 0:
            return (np.nan, np.nan)
        abs_diff = abs(beta - beta_ref)
        pct = abs_diff / abs(beta_ref) * 100
        return (abs_diff, pct)

    abs_M1, pct_M1 = abs_and_pct(res_M1['estimate'], res_M2['estimate'])
    abs_M3, pct_M3 = abs_and_pct(res_M3['estimate'], res_M2['estimate'])

    # Prepare output table
    rows = [
        {'model': 'M1_no_controls', 'estimate': res_M1['estimate'], 'std_error': res_M1['std_error'], 't_value': res_M1['t_value'], 'p_value': res_M1['p_value'], 'n_obs': res_M1['n_obs'], 'absorbed_by_firm': res_M1['absorbed_by_firm'], 'abs_diff_vs_M2': abs_M1, 'pct_change_vs_M2': pct_M1},
        {'model': 'M2_baseline_controls', 'estimate': res_M2['estimate'], 'std_error': res_M2['std_error'], 't_value': res_M2['t_value'], 'p_value': res_M2['p_value'], 'n_obs': res_M2['n_obs'], 'absorbed_by_firm': res_M2['absorbed_by_firm'], 'abs_diff_vs_M2': 0.0, 'pct_change_vs_M2': 0.0},
        {'model': 'M3_plus_firm_size', 'estimate': res_M3['estimate'], 'std_error': res_M3['std_error'], 't_value': res_M3['t_value'], 'p_value': res_M3['p_value'], 'n_obs': res_M3['n_obs'], 'absorbed_by_firm': res_M3['absorbed_by_firm'], 'abs_diff_vs_M2': abs_M3, 'pct_change_vs_M2': pct_M3},
    ]

    df_out = pd.DataFrame(rows)
    df_out.to_csv(R4_OUTPUT, index=False)

    print(f"Wrote {R4_OUTPUT.relative_to(ROOT)} (n_sample={n_sample})")


if __name__ == '__main__':
    main()
