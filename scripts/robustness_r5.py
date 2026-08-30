from pathlib import Path
import warnings

import numpy as np
import pandas as pd
from linearmodels.panel import PanelOLS

ROOT = Path(__file__).resolve().parents[1]
DATA_FILE = ROOT / "data" / "raw" / "digital_transformation_firm_panel.csv"
OUTPUT_DIR = ROOT / "output"
R5_OUTPUT = OUTPUT_DIR / "r5_cluster_levels.csv"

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


def fit_panel(df_sample, exog_vars, clusters):
    d_panel = df_sample.set_index(['firm_id', 'year']).sort_index()
    exog = d_panel[exog_vars]
    dep = d_panel['log_tfp']

    model = PanelOLS(dep, exog, entity_effects=True, time_effects=True, drop_absorbed=True)
    # clusters: Series aligned with d_panel.index, or DataFrame with same index for multiway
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

    # Determine cluster counts
    cluster_info = {}
    if isinstance(clusters, pd.Series):
        cluster_info['cluster_type'] = 'firm'
        cluster_info['n_clusters'] = int(clusters.nunique())
    elif isinstance(clusters, pd.DataFrame):
        # multiway or named clusters
        for col in clusters.columns:
            cluster_info[f'n_clusters_{col}'] = int(pd.Series(clusters[col], index=clusters.index).nunique())
    else:
        cluster_info['n_clusters'] = None

    absorbed = detect_absorbed(df_sample, exog_vars)

    return {'estimate': est, 'std_error': se, 't_value': t, 'p_value': p, 'n_obs': int(d_panel.shape[0]), 'absorbed_by_firm': ','.join(absorbed) if absorbed else '', 'cluster_info': cluster_info}


def main():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    df = load_data()

    # Determine common sample: require non-missing for log_tfp, digital, baseline controls
    required_vars = ['log_tfp', 'digital'] + BASELINE_CONTROLS
    missing_mask = df[required_vars].notna().all(axis=1)
    df_sample = df.loc[missing_mask].copy()
    if df_sample.empty:
        raise SystemExit('No observations with complete cases for required variables; aborting')

    # Ensure cluster keys exist
    if 'industry' not in df_sample.columns or 'province' not in df_sample.columns:
        raise SystemExit('industry or province missing in data; aborting')

    # Prepare df_panel index for cluster series
    d_panel = df_sample.set_index(['firm_id', 'year']).sort_index()

    # Define exog consistent across models
    exog_vars = ['digital'] + BASELINE_CONTROLS

    # M1: firm clustering
    # clusters series aligned with d_panel
    clusters_firm = pd.Series(d_panel.index.get_level_values(0).to_numpy(), index=d_panel.index)
    res_M1 = fit_panel(df_sample, exog_vars, clusters_firm)

    # M2: industry clustering
    clusters_ind = pd.Series(d_panel['industry'].values, index=d_panel.index)
    res_M2 = fit_panel(df_sample, exog_vars, clusters_ind)

    # M3: province clustering
    clusters_prov = pd.Series(d_panel['province'].values, index=d_panel.index)
    res_M3 = fit_panel(df_sample, exog_vars, clusters_prov)

    # M4: firm + year two-way clustering
    clusters_two = pd.DataFrame({
        'firm': d_panel.index.get_level_values(0).to_numpy(),
        'year': d_panel.index.get_level_values(1).to_numpy()
    }, index=d_panel.index)
    res_M4 = fit_panel(df_sample, exog_vars, clusters_two)

    # Collect cluster counts
    n_firms = int(df_sample['firm_id'].nunique())
    n_industries = int(df_sample['industry'].nunique())
    n_provinces = int(df_sample['province'].nunique())
    n_years = int(df_sample['year'].nunique())

    # Small-cluster warnings for industry=4 or province=3
    warn_industry_small = (n_industries == 4)
    warn_province_small = (n_provinces == 3)

    rows = []
    # Determine year small-cluster warning (considered small if <= 10 clusters)
    year_small_warning = (n_years <= 10)

    rows.append({'model': 'M1_firm_cluster', 'estimate': res_M1['estimate'], 'std_error': res_M1['std_error'], 't_value': res_M1['t_value'], 'p_value': res_M1['p_value'], 'n_obs': res_M1['n_obs'], 'cluster_level': 'firm', 'n_clusters': n_firms, 'small_cluster_warning': False, 'year_small_cluster_warning': False, 'absorbed_by_firm': res_M1['absorbed_by_firm']})

    rows.append({'model': 'M2_industry_cluster', 'estimate': res_M2['estimate'], 'std_error': res_M2['std_error'], 't_value': res_M2['t_value'], 'p_value': res_M2['p_value'], 'n_obs': res_M2['n_obs'], 'cluster_level': 'industry', 'n_clusters': n_industries, 'small_cluster_warning': warn_industry_small, 'year_small_cluster_warning': False, 'absorbed_by_firm': res_M2['absorbed_by_firm']})

    rows.append({'model': 'M3_province_cluster', 'estimate': res_M3['estimate'], 'std_error': res_M3['std_error'], 't_value': res_M3['t_value'], 'p_value': res_M3['p_value'], 'n_obs': res_M3['n_obs'], 'cluster_level': 'province', 'n_clusters': n_provinces, 'small_cluster_warning': warn_province_small, 'year_small_cluster_warning': False, 'absorbed_by_firm': res_M3['absorbed_by_firm']})

    rows.append({'model': 'M4_firm_year_two_way', 'estimate': res_M4['estimate'], 'std_error': res_M4['std_error'], 't_value': res_M4['t_value'], 'p_value': res_M4['p_value'], 'n_obs': res_M4['n_obs'], 'cluster_level': 'firm+year', 'n_clusters': n_firms, 'n_clusters_year': n_years, 'small_cluster_warning': False, 'year_small_cluster_warning': year_small_warning, 'absorbed_by_firm': res_M4['absorbed_by_firm']})

    df_out = pd.DataFrame(rows)
    df_out.to_csv(R5_OUTPUT, index=False)

    print(f"Wrote {R5_OUTPUT.relative_to(ROOT)}")
    print(f"Cluster counts: firms={n_firms}, industries={n_industries}, provinces={n_provinces}, years={n_years}")
    if warn_industry_small:
        print("Warning: industry cluster count = 4 -> small-cluster inference caution")
    if warn_province_small:
        print("Warning: province cluster count = 3 -> small-cluster inference caution")


if __name__ == '__main__':
    main()
