from pathlib import Path
import random
import traceback

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
PY_RESULTS = ROOT / "output" / "python_did_results.csv"
OUTPUT_DIR = ROOT / "output"
R2_RESULTS = OUTPUT_DIR / "r2_placebo_results.csv"
R2_SUMMARY = OUTPUT_DIR / "r2_placebo_summary.csv"
R2_PLOT = OUTPUT_DIR / "r2_placebo_distribution.png"

REPS = 500
SEED = 20260826

CONTROLS = ["capital_intensity", "export_share", "soe"]

def load_data():
    if not DATA_FILE.exists():
        raise FileNotFoundError(f"Missing data file: {DATA_FILE}")
    df = pd.read_csv(DATA_FILE)
    return df


def get_true_did():
    if PY_RESULTS.exists():
        pr = pd.read_csv(PY_RESULTS)
        row = pr[pr['term'] == 'digital']
        if not row.empty:
            return float(row['estimate'].iloc[0])
    # fallback: compute with PanelOLS? but requirement says use already confirmed baseline
    raise FileNotFoundError(f"Baseline python DID result not found at {PY_RESULTS}")


def estimate_placebo(df, placebo_firms):
    # create placebo_treated indicator at firm level
    df = df.copy()
    df['placebo_treated'] = df['firm_id'].isin(placebo_firms).astype(int)
    # construct placebo_digital = placebo_treated * I(year >= 2020)
    df['placebo_digital'] = df['placebo_treated'] * (df['year'] >= 2020).astype(int)

    # build panel
    df_panel = df.set_index(['firm_id', 'year']).sort_index()

    exog_vars = ['placebo_digital'] + CONTROLS
    exog = df_panel[exog_vars]
    dep = df_panel['log_tfp']

    # detect absorbed variables
    absorbed = []
    for v in CONTROLS:
        nunique_by_firm = df.groupby('firm_id')[v].nunique()
        if (nunique_by_firm == 1).all():
            absorbed.append(v)

    model = PanelOLS(dep, exog, entity_effects=True, time_effects=True, drop_absorbed=True)
    clusters = pd.Series(df_panel.index.get_level_values(0).to_numpy(), index=df_panel.index)
    res = model.fit(cov_type='clustered', clusters=clusters)
    # return estimate and clustered se for placebo_digital, absorbed list
    est = float(res.params.get('placebo_digital', np.nan))
    se = float(res.std_errors.get('placebo_digital', np.nan))
    return est, se, absorbed


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()
    true_beta = get_true_did()

    # identify true treated firms count
    treated_firms = sorted(df.loc[df['treated'] == 1, 'firm_id'].unique())
    n_treated = len(treated_firms)

    random.seed(SEED)
    np.random.seed(SEED)

    results = []
    failures = []

    firm_ids = sorted(df['firm_id'].unique())

    for i in range(REPS):
        try:
            # sample placebo firms of same size without replacement
            placebo = random.sample(firm_ids, n_treated)
            est, se, absorbed = estimate_placebo(df, placebo)
            results.append({
                'rep': i+1,
                'seed': SEED,
                'placebo_estimate': est,
                'placebo_se': se,
                'absorbed_by_firm': ','.join(absorbed) if absorbed else '' ,
                'error': ''
            })
        except Exception as e:
            tb = traceback.format_exc()
            failures.append({'rep': i+1, 'error': str(e), 'traceback': tb})
            results.append({
                'rep': i+1,
                'seed': SEED,
                'placebo_estimate': np.nan,
                'placebo_se': np.nan,
                'absorbed_by_firm': '',
                'error': str(e)
            })

    df_res = pd.DataFrame(results)
    df_res.to_csv(R2_RESULTS, index=False)

    # compute summary stats excluding NaN estimates
    valid = df_res['placebo_estimate'].dropna()
    mean = valid.mean()
    median = valid.median()
    std = valid.std(ddof=1)
    q025 = valid.quantile(0.025)
    q975 = valid.quantile(0.975)
    exceed = (valid.abs() >= abs(true_beta)).sum()
    exceed_rate = exceed / len(valid) if len(valid) > 0 else np.nan

    summary = {
        'true_beta': true_beta,
        'repetitions': REPS,
        'seed': SEED,
        'placebo_mean': mean,
        'placebo_median': median,
        'placebo_std': std,
        'placebo_2.5%': q025,
        'placebo_97.5%': q975,
        'empirical_exceedance_rate': exceed_rate,
        'n_valid': len(valid),
        'n_failed': len(failures)
    }

    pd.DataFrame([summary]).to_csv(R2_SUMMARY, index=False)

    # plot distribution
    plt.figure(figsize=(8,4.8))
    plt.hist(valid, bins=40, color='#00A8CC', alpha=0.7, density=False)
    plt.axvline(true_beta, color='red', linestyle='--', linewidth=2, label='True DID estimate')
    plt.title('Placebo DID distribution (500 reps)')
    plt.xlabel('Placebo DID estimate')
    plt.ylabel('Count')
    plt.legend()
    plt.tight_layout()
    plt.savefig(R2_PLOT, dpi=180)
    plt.close()

    # if failures, write a small failures log
    if failures:
        fail_df = pd.DataFrame(failures)
        fail_df.to_csv(OUTPUT_DIR / 'r2_placebo_failures.csv', index=False)

    print(f"Wrote {R2_RESULTS.relative_to(ROOT)}")
    print(f"Wrote {R2_SUMMARY.relative_to(ROOT)}")
    print(f"Wrote {R2_PLOT.relative_to(ROOT)}")
    if failures:
        print(f"Failures: {len(failures)} (see output/r2_placebo_failures.csv)")


if __name__ == '__main__':
    main()
