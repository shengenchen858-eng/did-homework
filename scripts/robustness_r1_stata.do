/*============================================================
  Purpose: Run Stata event-study identical to scripts/run_stata_did.do
  and perform joint test on pre-treatment coefficients: test event_m4 event_m3 event_m2
  Output: a CSV with F, df1, df2, p-value at output/r1_stata_joint_test.csv
============================================================*/

capture log close
set more off

local data_file "data/raw/digital_transformation_firm_panel.csv"
local output_dir "output"
capture confirm file "`data_file'"
if _rc != 0 {
  local data_file "../data/raw/digital_transformation_firm_panel.csv"
  local output_dir "../output"
  capture confirm file "`data_file'"
}
if _rc != 0 {
  local data_file "demo-project/data/raw/digital_transformation_firm_panel.csv"
  local output_dir "demo-project/output"
  capture confirm file "`data_file'"
}
if _rc != 0 {
  display as error "Data file not found. Run scripts/generate_synthetic_did.py first."
  exit 601
}

capture mkdir "`output_dir'"

import delimited "`data_file'", clear
encode industry, gen(industry_id)
encode province, gen(province_id)
xtset firm_id year

// Create event dummies (same as run_stata_did.do)
forvalues k = -4/4 {
  local suffix = cond(`k' < 0, "m" + string(abs(`k')), "p" + string(`k'))
  gen event_`suffix' = treated == 1 & relative_year == `k'
}

// Drop baseline (event_m1) so coefficients are relative to year -1
drop event_m1

// Run event-study regression (same covariates and clustering as run_stata_did.do)
reg log_tfp event_m4 event_m3 event_m2 event_p0 event_p1 event_p2 event_p3 event_p4 ///
    capital_intensity export_share soe i.firm_id i.year, vce(cluster firm_id)

// Perform joint test on pre-treatment coefficients
quietly test event_m4 event_m3 event_m2

// Collect test statistics returned by test: r(F), r(df_m), r(df_r), r(p)
scalar rF = r(F)
scalar rdf1 = r(df)
scalar rdf2 = r(df_r)
scalar rp = r(p)

// Save results to CSV
preserve
clear
set obs 1
gen F = rF
gen df1 = rdf1
gen df2 = rdf2
gen p_value = rp
export delimited using "`output_dir'/r1_stata_joint_test.csv", replace
restore

display as text "Wrote `output_dir'/r1_stata_joint_test.csv"

capture log close

