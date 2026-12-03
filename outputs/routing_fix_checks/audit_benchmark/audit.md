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

Overall: **PASS**.
