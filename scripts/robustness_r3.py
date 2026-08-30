from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
PY_RESULTS = ROOT / "output" / "python_did_results.csv"
OUTPUT_DIR = ROOT / "output"
R3_OUTPUT = OUTPUT_DIR / "r3_alternative_outcome.csv"


def load_data():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data: {DATA_FILE}")
    return pd.read_csv(DATA_FILE)


def get_baseline_beta():
    if PY_RESULTS.exists():
        pr = pd.read_csv(PY_RESULTS)
        row = pr[pr['term'] == 'digital']
        if not row.empty:
            return float(row['estimate'].iloc[0])
    raise FileNotFoundError(f"Baseline DID result not found at {PY_RESULTS}")


def describe_labor_productivity(df: pd.DataFrame):
    s = df['labor_productivity']
    desc = {
        'count': int(s.count()),
        'min': float(s.min()),
        'max': float(s.max()),
        'mean': float(s.mean()),
        'median': float(s.median()),
        'std': float(s.std(ddof=1)),
        'n_le_0': int((s <= 0).sum())
    }
    return desc


def estimate_with_outcome(df: pd.DataFrame, outcome_col: str, transform: str = None):
    d = df.copy()
    if transform == 'log':
        d['dep'] = np.log(d[outcome_col])
    else:
        d['dep'] = d[outcome_col]

    # panel
    d_panel = d.set_index(['firm_id', 'year']).sort_index()
    exog_vars = ['digital', 'capital_intensity', 'export_share', 'soe']
    exog = d_panel[exog_vars]
    dep = d_panel['dep']

    # detect absorbed-by-firm controls
    absorbed = []
    for v in ['capital_intensity', 'export_share', 'soe']:
        nunique_by_firm = df.groupby('firm_id')[v].nunique()
        if (nunique_by_firm == 1).all():
            absorbed.append(v)

    model = PanelOLS(dep, exog, entity_effects=True, time_effects=True, drop_absorbed=True)
    clusters = pd.Series(d_panel.index.get_level_values(0).to_numpy(), index=d_panel.index)
    with warnings.catch_warnings():
        warnings.filterwarnings('ignore')
        res = model.fit(cov_type='clustered', clusters=clusters)

    # extract results for 'digital'
    if 'digital' in res.params.index:
        est = float(res.params['digital'])
        se = float(res.std_errors['digital'])
        t = float(res.tstats['digital'])
        p = float(res.pvalues['digital'])
    else:
        est, se, t, p = np.nan, np.nan, np.nan, np.nan

    n_obs = int(d_panel.shape[0])
    return {
        'estimate': est,
        'std_error': se,
        't_value': t,
        'p_value': p,
        'n_obs': n_obs,
        'absorbed_by_firm': ','.join(absorbed) if absorbed else ''
    }


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    baseline_beta = get_baseline_beta()

    # 1) Check labor_productivity definition and distribution
    desc = describe_labor_productivity(df)

    # Decide whether to use labor_productivity or log(labor_productivity)
    # labor_productivity is generated as exp(log_tfp + noise) in data generation script -> strictly positive
    # Use log(labor_productivity) for comparability with log_tfp baseline and to reduce skewness
    transform = 'log'
    outcome_used = 'log(labor_productivity)'

    # estimate
    res_stats = estimate_with_outcome(df, 'labor_productivity', transform=transform)

    # prepare output rows
    rows = []
    rows.append({'item': 'labor_productivity_count', 'value': desc['count']})
    rows.append({'item': 'labor_productivity_min', 'value': desc['min']})
    rows.append({'item': 'labor_productivity_max', 'value': desc['max']})
    rows.append({'item': 'labor_productivity_mean', 'value': desc['mean']})
    rows.append({'item': 'labor_productivity_median', 'value': desc['median']})
    rows.append({'item': 'labor_productivity_std', 'value': desc['std']})
    rows.append({'item': 'labor_productivity_n_le_0', 'value': desc['n_le_0']})

    rows.append({'item': 'outcome_used', 'value': outcome_used})
    rows.append({'item': 'baseline_beta', 'value': baseline_beta})

    rows.append({'item': 'r3_estimate', 'value': res_stats['estimate']})
    rows.append({'item': 'r3_std_error', 'value': res_stats['std_error']})
    rows.append({'item': 'r3_t_value', 'value': res_stats['t_value']})
    rows.append({'item': 'r3_p_value', 'value': res_stats['p_value']})
    rows.append({'item': 'r3_n_obs', 'value': res_stats['n_obs']})
    rows.append({'item': 'absorbed_by_firm', 'value': res_stats['absorbed_by_firm']})

    # comparison in direction and significance
    direction_same = np.nan
    sig_same = np.nan
    if not np.isnan(res_stats['estimate']):
        direction_same = np.sign(res_stats['estimate']) == np.sign(baseline_beta)
        sig_same = (res_stats['p_value'] < 0.05) == (abs(baseline_beta) > 0)  # baseline significance not directly re-evaluated here
    rows.append({'item': 'direction_same_as_baseline', 'value': bool(direction_same)})
    rows.append({'item': 'note_on_sig_comparison', 'value': 'Note: magnitude not directly comparable across outcomes; compare sign and p-value evidence.'})

    pd.DataFrame(rows).to_csv(R3_OUTPUT, index=False)
    print(f"Wrote {R3_OUTPUT.relative_to(ROOT)}")


if __name__ == '__main__':
    main()
