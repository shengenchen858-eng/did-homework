from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

# R6 adjusted: winsorize ONLY log_tfp per assignment instructions


ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
R6_SUMMARY = OUTPUT_DIR / "r6_winsorization.csv"
R6_DETAILS = OUTPUT_DIR / "r6_winsorization_details.csv"

BASELINE_CONTROLS = ["capital_intensity", "export_share", "soe"]
WINSOR_LOW = 0.01
WINSOR_HIGH = 0.99


def load_data():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def winsorize_series(s, low=0.01, high=0.99):
    p_low = s.quantile(low)
    p_high = s.quantile(high)
    lower_count = int((s < p_low).sum())
    upper_count = int((s > p_high).sum())
    s_w = s.clip(lower=p_low, upper=p_high)
    return s_w, p_low, p_high, lower_count, upper_count


def report_p_value(p_value):
    return "p<0.001" if p_value < 0.001 else f"p={p_value:.6f}"


def fit_panel(df_sample, exog_vars):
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
    for v in exog_vars:
        # detect if variable is constant within firm
        if v in df_sample.columns:
            nunique_by_firm = df_sample.groupby('firm_id')[v].nunique()
            if (nunique_by_firm == 1).all():
                absorbed.append(v)
    return {
        'estimate': est,
        'std_error': se,
        't_value': t,
        'p_value': p,
        'p_value_report': report_p_value(p),
        'n_obs': int(d_panel.shape[0]),
        'absorbed_by_firm': ','.join(absorbed) if absorbed else '',
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()

    # Determine baseline sample (complete cases for outcome, treatment, baseline controls)
    required = ['log_tfp', 'digital'] + BASELINE_CONTROLS
    mask = df[required].notna().all(axis=1)
    df_sample = df.loc[mask].copy()
    if df_sample.empty:
        raise SystemExit('No observations with complete cases for baseline variables; aborting')

    baseline_exog = ['digital'] + BASELINE_CONTROLS
    # The assignment specifies the outcome as the sole winsorization target.
    winsor_target = "log_tfp"
    details = []
    df_w = df_sample.copy()
    df_w[winsor_target], p_low, p_high, lower_count, upper_count = winsorize_series(
        df_sample[winsor_target], low=WINSOR_LOW, high=WINSOR_HIGH
    )
    details.append({
        'variable': winsor_target,
        'p1_cutoff': float(p_low),
        'p99_cutoff': float(p_high),
        'lower_clipped_count': lower_count,
        'upper_clipped_count': upper_count,
        'n_estimation_sample': int(len(df_sample)),
        'winsorization_rule': '1%-99%',
    })

    # Ensure M1 and M2 use same sample
    # M1: original exog baseline_exog
    # M2: same exog but with winsorized variables replaced
    res_M1 = fit_panel(df_sample, baseline_exog)
    res_M2 = fit_panel(df_w, baseline_exog)

    # Prepare summary CSV
    summary_rows = []
    summary_rows.append({'model': 'M1_baseline', **res_M1})
    summary_rows.append({'model': 'M2_winsorized_log_tfp', **res_M2})

    # compute changes
    b1 = res_M1['estimate']
    b2 = res_M2['estimate']
    abs_diff = float(abs(b2 - b1)) if (not np.isnan(b1) and not np.isnan(b2)) else np.nan
    pct_change = float(abs_diff / abs(b1) * 100) if (not np.isnan(b1) and b1 != 0) else np.nan

    # write summary
    df_summary = pd.DataFrame(summary_rows)
    df_summary['abs_change_vs_M1'] = [0.0, abs_diff]
    df_summary['pct_change_vs_M1'] = [0.0, pct_change]
    continuous_columns = [
        'estimate',
        'std_error',
        't_value',
        'p_value',
        'abs_change_vs_M1',
        'pct_change_vs_M1',
    ]
    df_summary[continuous_columns] = df_summary[continuous_columns].round(12)
    df_summary.to_csv(R6_SUMMARY, index=False)

    # write details
    df_details = pd.DataFrame(details)
    df_details.to_csv(R6_DETAILS, index=False)

    print(f'Wrote {R6_SUMMARY.relative_to(ROOT)} and {R6_DETAILS.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
