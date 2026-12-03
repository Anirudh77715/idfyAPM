# Independent audit

Run `outputs/routing_fix_run` (source digest `549876b7da04…`). Metrics recounted from prediction rows; costs repriced at the assignment rates; 5M strata re-apportioned independently. Referrals count as misses.

## benchmark replay (360 test uploads)

| Check | Result |
|---|---|
| metrics match reported | PASS |
| rows reprice | PASS |
| strata reconcile | PASS |
| routes sum to 5m | PASS |
| totals reprice | PASS |

Baseline (headline) recount: Macro-F1 0.9914; coverage 0.9833; 6 reviews of 360 uploads; critical recall Legal Contract 24/24 = 1.000, Proof of Identity 23/24 = 0.958, Proof of Address 22/24 = 0.917, Property & Collateral Documents 24/24 = 1.000, Company Constitution & Board Resolution 24/24 = 1.000, Audited Financial Statements 24/24 = 1.000.

Money, kept apart: measured local CPU time 32.8 s; rate-card equivalent ₹0.3019 (₹0.000839 per upload) for 315 modelled GETs and that CPU time; actual cash ₹0 (local machine, nothing billed); simulated API charges ₹0.0048 (mock adjudicator tokens priced at the LLM rates, hypothetical).

| Scenario | Paced | Originals | Own strata match | Routes sum | Reported ₹ | Repriced ₹ | Diff ₹ | Reviews (5M) | Under ₹99k |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| baseline | True | 5,000,000 | True | 5,000,000 | 40,401.43 | 40,401.43 | 0.0000 | 74,671 | True |
| under_budget | True | 5,000,000 | True | 5,000,000 | 25,556.72 | 25,556.72 | 0.0000 | 68,901 | True |
| scan_heavy_unpaced | False | 5,000,000 | True | 5,000,000 | 56,208.62 | 56,208.62 | 0.0000 | 82,748 | True |
| scan_heavy_paced | True | 5,000,000 | True | 5,000,000 | 56,455.09 | 56,455.09 | 0.0000 | 82,748 | True |
| low_duplicate | False | 5,000,000 | True | 5,000,000 | 44,225.60 | 44,225.60 | 0.0000 | 74,671 | True |
| slower_throughput_unpaced | False | 5,000,000 | True | 5,000,000 | 106,686.34 | 106,686.34 | 0.0000 | 74,671 | False |
| slower_throughput_paced | True | 5,000,000 | True | 5,000,000 | 95,653.24 | 95,653.24 | 0.0000 | 485,823 | True |
| higher_escalation | False | 5,000,000 | True | 5,000,000 | 54,287.08 | 54,287.08 | 0.0000 | 74,671 | True |
| worst_unpaced | False | 5,000,000 | True | 5,000,000 | 84,445.09 | 84,445.09 | 0.0000 | 82,748 | True |
| worst_paced | True | 5,000,000 | True | 5,000,000 | 79,269.74 | 79,269.74 | 0.0000 | 429,670 | True |
| scan_heavy_slow_unpaced | False | 5,000,000 | True | 5,000,000 | 158,420.68 | 158,420.68 | 0.0000 | 82,748 | False |
| scan_heavy_slow_paced | True | 5,000,000 | True | 5,000,000 | 91,748.72 | 91,748.72 | 0.0000 | 2,221,679 | True |
| lean_mode_unpaced | False | 5,000,000 | True | 5,000,000 | 38,738.89 | 38,738.89 | 0.0000 | 74,671 | True |
| extra_mode_unpaced | False | 5,000,000 | True | 5,000,000 | 38,835.68 | 38,835.68 | 0.0000 | 74,671 | True |

| Ledger | Uploads | Macro-F1 | Coverage | Reviews | Min critical recall | Max diff vs reported |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |
| under | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |
| scan_heavy | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |
| slow | 360 | 0.9650 | 0.9333 | 24 | 0.875 | 1.11e-16 |
| paced_worst | 360 | 0.9595 | 0.9250 | 27 | 0.792 | 1.11e-16 |
| scan_heavy_slow | 360 | 0.8206 | 0.6972 | 109 | 0.667 | 2.22e-16 |
| unpaced | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |
| lean | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |
| extra | 360 | 0.9914 | 0.9833 | 6 | 0.917 | 0.00e+00 |

## fresh test set

| Check | Result |
|---|---|
| metrics match reported | PASS |
| rows reprice | PASS |
| strata reconcile | PASS |
| routes sum to 5m | PASS |
| totals reprice | PASS |

Baseline (headline) recount: Macro-F1 0.9841; coverage 0.9694; 11 reviews of 360 uploads; critical recall Legal Contract 23/24 = 0.958, Proof of Identity 22/24 = 0.917, Proof of Address 22/24 = 0.917, Property & Collateral Documents 23/24 = 0.958, Company Constitution & Board Resolution 24/24 = 1.000, Audited Financial Statements 24/24 = 1.000.

Money, kept apart: measured local CPU time 35.8 s; rate-card equivalent ₹0.3289 (₹0.000914 per upload) for 315 modelled GETs and that CPU time; actual cash ₹0 (local machine, nothing billed); simulated API charges ₹0.0096 (mock adjudicator tokens priced at the LLM rates, hypothetical).

| Scenario | Paced | Originals | Own strata match | Routes sum | Reported ₹ | Repriced ₹ | Diff ₹ | Reviews (5M) | Under ₹99k |
|---|---|---:|---|---:|---:|---:|---:|---:|---|
| baseline | True | 5,000,000 | True | 5,000,000 | 46,887.31 | 46,887.31 | 0.0000 | 194,777 | True |
| under_budget | True | 5,000,000 | True | 5,000,000 | 32,288.98 | 32,288.98 | 0.0000 | 192,963 | True |
| scan_heavy_unpaced | False | 5,000,000 | True | 5,000,000 | 63,226.73 | 63,226.73 | 0.0000 | 211,098 | True |
| scan_heavy_paced | True | 5,000,000 | True | 5,000,000 | 65,537.27 | 65,537.27 | 0.0000 | 249,664 | True |
| low_duplicate | False | 5,000,000 | True | 5,000,000 | 50,978.53 | 50,978.53 | 0.0000 | 208,558 | True |
| slower_throughput_unpaced | False | 5,000,000 | True | 5,000,000 | 123,495.37 | 123,495.37 | 0.0000 | 208,558 | False |
| slower_throughput_paced | True | 5,000,000 | True | 5,000,000 | 95,247.93 | 95,247.93 | 0.0000 | 2,064,849 | True |
| higher_escalation | False | 5,000,000 | True | 5,000,000 | 62,587.75 | 62,587.75 | 0.0000 | 208,558 | True |
| worst_unpaced | False | 5,000,000 | True | 5,000,000 | 94,935.07 | 94,935.07 | 0.0000 | 211,098 | True |
| worst_paced | True | 5,000,000 | True | 5,000,000 | 88,493.12 | 88,493.12 | 0.0000 | 682,918 | True |
| scan_heavy_slow_unpaced | False | 5,000,000 | True | 5,000,000 | 179,059.79 | 179,059.79 | 0.0000 | 211,098 | False |
| scan_heavy_slow_paced | True | 5,000,000 | True | 5,000,000 | 94,562.34 | 94,562.34 | 0.0000 | 2,782,161 | True |
| lean_mode_unpaced | False | 5,000,000 | True | 5,000,000 | 44,622.19 | 44,622.19 | 0.0000 | 208,558 | True |
| extra_mode_unpaced | False | 5,000,000 | True | 5,000,000 | 45,292.56 | 45,292.56 | 0.0000 | 173,943 | True |

| Ledger | Uploads | Macro-F1 | Coverage | Reviews | Min critical recall | Max diff vs reported |
|---|---:|---:|---:|---:|---:|---:|
| baseline | 360 | 0.9841 | 0.9694 | 11 | 0.917 | 0.00e+00 |
| under | 360 | 0.9841 | 0.9694 | 11 | 0.917 |  |
| scan_heavy | 360 | 0.9795 | 0.9611 | 14 | 0.833 |  |
| slow | 360 | 0.8093 | 0.6833 | 114 | 0.500 |  |
| paced_worst | 360 | 0.9489 | 0.9056 | 34 | 0.833 |  |
| scan_heavy_slow | 360 | 0.7427 | 0.5944 | 146 | 0.417 |  |
| unpaced | 360 | 0.9841 | 0.9694 | 11 | 0.917 |  |
| lean | 360 | 0.9841 | 0.9694 | 11 | 0.917 |  |
| extra | 360 | 0.9855 | 0.9722 | 10 | 0.917 |  |

Overall: **PASS**.
