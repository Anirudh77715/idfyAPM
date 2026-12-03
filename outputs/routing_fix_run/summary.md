# Part 2 measured run

Dataset: 1440 original objects, 1260 unique contents (12.5% duplicates), 12 template families. Test: 360 originals / 315 unique.

## Test metrics (abstentions count as wrong)

| Metric | Cheap baseline | Final policy (originals) | Final (unique reps) |
|---|---:|---:|---:|
| accuracy | 0.6417 | 0.9833 | 0.9810 |
| macro_precision | 1.0000 | 1.0000 | 1.0000 |
| macro_recall | 0.6417 | 0.9833 | 0.9808 |
| macro_f1 | 0.7677 | 0.9914 | 0.9901 |
| coverage | 0.6417 | 0.9833 | 0.9810 |
| accepted-only accuracy | 1.0000 | 1.0000 | 1.0000 |
| reviews | 129 | 6 (1.7%) | 6 |

## Critical-class automatic recall (95% Clopper-Pearson; referrals are misses)

| Class | Recall | Hits / support | 95% CI | Bonferroni (6 classes) lower | Support needed for lower bound ≥ 0.90 at this miss count |
|---|---:|---:|---|---:|---:|
| Legal Contract | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Proof of Identity | 0.958 | 23 / 24 | 0.789 – 0.999 | 0.722 | 54 |
| Proof of Address | 0.917 | 22 / 24 | 0.730 – 0.990 | 0.661 | 70 |
| Property & Collateral Documents | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Company Constitution & Board Resolution | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Audited Financial Statements | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |

## Five-million projections

Throughput: fresh measurement on this machine during this run.

| Scenario | Paced | Total INR | Headroom vs 1L | Reviews | INR / object |
|---|---|---:|---:|---:|---:|
| baseline | yes | 40,401 | 59,599 | 74,671 | 0.00808 |
| under_budget | yes | 25,557 | 74,443 | 68,901 | 0.00511 |
| scan_heavy_unpaced | no | 56,209 | 43,791 | 82,748 | 0.01124 |
| scan_heavy_paced | yes | 56,455 | 43,545 | 82,748 | 0.01129 |
| low_duplicate | no | 44,226 | 55,774 | 74,671 | 0.00885 |
| slower_throughput_unpaced | no | 106,686 | -6,686 | 74,671 | 0.02134 |
| slower_throughput_paced | yes | 95,653 | 4,347 | 485,823 | 0.01913 |
| higher_escalation | no | 54,287 | 45,713 | 74,671 | 0.01086 |
| worst_unpaced | no | 84,445 | 15,555 | 82,748 | 0.01689 |
| worst_paced | yes | 79,270 | 20,730 | 429,670 | 0.01585 |
| scan_heavy_slow_unpaced | no | 158,421 | -58,421 | 82,748 | 0.03168 |
| scan_heavy_slow_paced | yes | 91,749 | 8,251 | 2,221,679 | 0.01835 |
| lean_mode_unpaced | no | 38,739 | 61,261 | 74,671 | 0.00775 |
| extra_mode_unpaced | no | 38,836 | 61,164 | 74,671 | 0.00777 |

## Policy eligibility (referrals are misses)

Point targets: macro-F1 ≥ 0.85 and each critical recall ≥ 0.90. Confidence bounds (reported apart, never used to upgrade a label): one-sided 95% bootstrap lower bound on macro-F1 and Bonferroni (6 classes) Clopper-Pearson lower bound on each critical recall. Mock adjudicator decisions count; its charges are hypothetical.

| Scenario | Paced | Label | Macro-F1 balanced / weighted | Min critical recall balanced / weighted | Point targets balanced / weighted | Lower bounds (F1 / min recall) | Total INR | Max authorized INR | Reviews test / 5M | Routing effect | Flags |
|---|---|---|---|---|---|---|---:|---:|---|---|---|
| baseline | yes | meets prototype criteria | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 40,401 | 87,757 | 6 / 74,671 | routing or decisions changed | — |
| under_budget | yes | meets prototype criteria | 0.9914 / 0.9921 | 0.917 / 0.911 | met / met | 0.985 / 0.661 (not met) | 25,557 | 64,141 | 6 / 68,901 | routing or decisions changed | — |
| scan_heavy_unpaced | no | diagnosis only | 0.9914 / 0.9910 | 0.917 / 0.893 | met / missed | 0.985 / 0.661 (not met) | 56,209 | — (unpaced) | 6 / 82,748 | identical to unpaced | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Address 0.893; unpaced: no authorization ledger; the cap is checked only by this projection |
| scan_heavy_paced | yes | diagnosis only | 0.9914 / 0.9910 | 0.917 / 0.893 | met / missed | 0.985 / 0.661 (not met) | 56,455 | 97,208 | 6 / 82,748 | routing or decisions changed | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Address 0.893 |
| low_duplicate | no | meets prototype criteria | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 44,226 | — (unpaced) | 6 / 74,671 | identical to unpaced | unpaced: no authorization ledger; the cap is checked only by this projection |
| slower_throughput_unpaced | no | diagnosis only | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 106,686 | — (unpaced) | 6 / 74,671 | identical to unpaced | over the INR 99,000 cap (projected 106,686); unpaced: no authorization ledger; the cap is checked only by this projection |
| slower_throughput_paced | yes | diagnosis only | 0.9650 / 0.9466 | 0.875 / 0.838 | missed / missed | 0.952 / 0.606 (not met) | 95,653 | 98,993 | 24 / 485,823 | routing or decisions changed | fits the budget but misses Proof of Identity 0.875, Proof of Address 0.875; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.839, Proof of Address 0.838 |
| higher_escalation | no | meets prototype criteria | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 54,287 | — (unpaced) | 6 / 74,671 | identical to unpaced | unpaced: no authorization ledger; the cap is checked only by this projection |
| worst_unpaced | no | diagnosis only | 0.9914 / 0.9910 | 0.917 / 0.893 | met / missed | 0.985 / 0.661 (not met) | 84,445 | — (unpaced) | 6 / 82,748 | identical to unpaced | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Address 0.893; unpaced: no authorization ledger; the cap is checked only by this projection |
| worst_paced | yes | diagnosis only | 0.9595 / 0.9518 | 0.792 / 0.749 | missed / missed | 0.946 / 0.508 (not met) | 79,270 | 98,974 | 27 / 429,670 | routing or decisions changed | fits the budget but misses Proof of Identity 0.833, Proof of Address 0.792, Company Constitution & Board Resolution 0.875; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.854, Proof of Address 0.749, Company Constitution & Board Resolution 0.856 |
| scan_heavy_slow_unpaced | no | diagnosis only | 0.9914 / 0.9910 | 0.917 / 0.893 | met / missed | 0.985 / 0.661 (not met) | 158,421 | — (unpaced) | 6 / 82,748 | identical to unpaced | under the projected mix (weighted sensitivity estimate) misses Proof of Address 0.893; over the INR 99,000 cap (projected 158,421); unpaced: no authorization ledger; the cap is checked only by this projection |
| scan_heavy_slow_paced | yes | diagnosis only | 0.8206 / 0.7121 | 0.667 / 0.494 | missed / missed | 0.789 / 0.380 (not met) | 91,749 | 98,983 | 109 / 2,221,679 | routing or decisions changed | fits the budget but misses Legal Contract 0.792, Proof of Identity 0.667, Proof of Address 0.667, Property & Collateral Documents 0.708, Company Constitution & Board Resolution 0.708, Audited Financial Statements 0.667, macro-F1 0.821; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Legal Contract 0.608, Proof of Identity 0.494, Proof of Address 0.531, Property & Collateral Documents 0.528, Company Constitution & Board Resolution 0.584, Audited Financial Statements 0.559, macro-F1 0.712 |
| lean_mode_unpaced | no | meets prototype criteria | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 38,739 | — (unpaced) | 6 / 74,671 | mode/threshold change only: no routing or decision change | unpaced: no authorization ledger; the cap is checked only by this projection |
| extra_mode_unpaced | no | meets prototype criteria | 0.9914 / 0.9915 | 0.917 / 0.903 | met / met | 0.985 / 0.661 (not met) | 38,836 | — (unpaced) | 6 / 74,671 | routing or decisions changed | unpaced: no authorization ledger; the cap is checked only by this projection |

### Critical recall: balanced test vs the scenario's projected mix (referrals are misses)

Weighted values count each test row with the originals it stands for in that scenario's five-million projection (the same integer weights as its referral count). They are sensitivity estimates on synthetic documents, not bank-mix measurements.

| Scenario | Legal Contract | Proof of Identity | Proof of Address | Property & Collateral | Constitution & Board | Audited Financials | Coverage balanced / weighted | Referrals in 5M (share) | INR left per referral under the cap |
|---|---|---|---|---|---|---|---|---|---|
| baseline | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | 0.7848 |
| under_budget | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.911 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.986 | 68,901 (1.38%) | 1.0659 |
| scan_heavy_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.893 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.983 | 82,748 (1.65%) | 0.5171 |
| scan_heavy_paced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.893 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.983 | 82,748 (1.65%) | 0.5142 |
| low_duplicate | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | 0.7335 |
| slower_throughput_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | — |
| slower_throughput_paced | 1.000 / 1.000 | 0.875 / 0.839 | 0.875 / 0.838 | 0.958 / 0.946 | 0.917 / 0.907 | 0.958 / 0.933 | 0.933 / 0.903 | 485,823 (9.72%) | 0.0069 |
| higher_escalation | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | 0.5988 |
| worst_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.893 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.983 | 82,748 (1.65%) | 0.1759 |
| worst_paced | 1.000 / 1.000 | 0.833 / 0.854 | 0.792 / 0.749 | 0.917 / 0.904 | 0.875 / 0.856 | 0.958 / 0.932 | 0.925 / 0.914 | 429,670 (8.59%) | 0.0459 |
| scan_heavy_slow_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.893 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.983 | 82,748 (1.65%) | — |
| scan_heavy_slow_paced | 0.792 / 0.608 | 0.667 / 0.494 | 0.667 / 0.531 | 0.708 / 0.528 | 0.708 / 0.584 | 0.667 / 0.559 | 0.697 / 0.556 | 2,221,679 (44.43%) | 0.0033 |
| lean_mode_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | 0.8070 |
| extra_mode_unpaced | 1.000 / 1.000 | 0.958 / 0.989 | 0.917 / 0.903 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.983 / 0.985 | 74,671 (1.49%) | 0.8057 |

## Policy decisions vs simulated lease timeouts

| Ledger | Simulated lease timeouts | Macro-F1 (policy / with timeouts) | Reviews (policy / with timeouts) |
|---|---:|---|---|
| baseline | 0 | 0.9914 / 0.9914 | 6 / 6 |
| under | 0 | 0.9914 / 0.9914 | 6 / 6 |
| unpaced | 0 | 0.9914 / 0.9914 | 6 / 6 |
| scan_heavy | 0 | 0.9914 / 0.9914 | 6 / 6 |
| slow | 0 | 0.9650 / 0.9650 | 24 / 24 |
| paced_worst | 0 | 0.9595 / 0.9595 | 27 / 27 |
| scan_heavy_slow | 35 | 0.8842 / 0.8206 | 74 / 109 |
| lean | 0 | 0.9914 / 0.9914 | 6 / 6 |
| extra | 0 | 0.9914 / 0.9914 | 6 / 6 |

## Controller information before parsing: inventory only vs scan labels

| Scenario | Strata | Final INR | Mean abs forecast error, first 10 checkpoints | Critical referrals before checkpoint 11 / total | Raster share prior → after 10 → final (scenario) |
|---|---|---:|---:|---|---|
| baseline | observable | 40,401 | 3,138 | 0 / 3 | 0.426 → 0.359 → 0.244 (0.24) |
| baseline | oracle | 38,962 | 3,669 | 0 / 3 | labels read (0.24) |
| scan_heavy | observable | 56,455 | 6,551 | 0 / 3 | 0.426 → 0.419 → 0.371 (0.38) |
| scan_heavy | oracle | 56,094 | 7,086 | 0 / 3 | labels read (0.38) |
| slow | observable | 95,653 | 11,820 | 1 / 10 | 0.426 → 0.359 → 0.244 (0.24) |
| slow | oracle | 91,615 | 10,881 | 2 / 15 | labels read (0.24) |
| paced_worst | observable | 79,270 | 9,749 | 1 / 15 | 0.426 → 0.419 → 0.371 (0.38) |
| paced_worst | oracle | 78,819 | 8,539 | 0 / 12 | labels read (0.38) |
| scan_heavy_slow | observable | 91,749 | 28,226 | 3 / 43 | 0.426 → 0.419 → 0.371 (0.38) |
| scan_heavy_slow | oracle | 93,638 | 24,632 | 3 / 41 | labels read (0.38) |

Actual external cash: INR 0.00. Rate-card equivalent of the final test pipeline: INR 0.3019 (0.000839 per object); simulated LLM what-if INR 0.0048.

## Throughput

Source: fresh measurement on this machine during this run.

| Quantity | Measured | Part 1 assumption |
|---|---:|---:|
| Prototype fast OCR, single thread | 14.54 pages/s (synthetic 770x920 px) | — |
| Dense A4 200 dpi OCR, single thread | 0.552 pages/s | — |
| Parallel speedup by worker count | 4: 3.01x (credit at 4 workers) | — |
| Fast OCR per 8-vCPU instance (4-worker credit) | 1.67 pages/s, INR 0.0053/page | T4 1.62 pages/s, INR 0.0137/page |
| Deep OCR per instance (A4 300 dpi) | 1.41 pages/s, INR 0.0063/page | T4 0.45 docs/s x 2.0 pages |
| Native 8-page PDF parse, single thread | 0.245 s | 3.50 docs/s per instance |

## Break-even fast-OCR throughput (per 8-vCPU instance, unpaced)

| Scenario | for INR 80k | for INR 99k | measured |
|---|---:|---:|---:|
| scan_heavy_unpaced | 1.051 | 0.811 | 1.665 |
| low_duplicate | 0.762 | 0.591 | 1.665 |
| slower_throughput_unpaced | 2.556 | 1.851 | 1.665 |
| higher_escalation | 1.020 | 0.793 | 1.665 |
| worst_unpaced | 1.780 | 1.374 | 1.665 |
| scan_heavy_slow_unpaced | 4.618 | 3.230 | 1.665 |
| lean_mode_unpaced | 0.634 | 0.494 | 1.665 |
| extra_mode_unpaced | 0.638 | 0.496 | 1.665 |

## Quality checks

- PASS all_15_classes_in_test: 15 classes in test
- PASS no_split_leakage: max splits per group {'template_family_id': 1, 'checksum': 1, 'near_duplicate_group_id': 1}
- PASS ground_truth_absent_from_inputs: 0 IDs/paths/template tags found in 2424 extracted texts; features = page text, upload slot, format
- PASS duplicates_reuse_extraction: 360 decisions, 315 extractions
- PASS ocr_processes_actual_images: 85 of 87 image-only objects produced grounded evidence from OCR text
- PASS multipage_sampling_beyond_page_1: 104 objects had OCR on page 2+
- PASS thresholds_from_validation: fit=dev, calibrate=cal, select=val, audit=test
- PASS test_not_used_for_tuning: policy, model digest and thresholds written to frozen_config.json before the first test read; hash re-verified after test
- PASS each_critical_class_has_recall: {"Legal Contract": 1.0, "Proof of Identity": 0.9583, "Proof of Address": 0.9167, "Property & Collateral Documents": 1.0, "Company Constitution & Board Resolution": 1.0, "Audited Financial Statements": 1.0}
- PASS referrals_count_as_misses: recall = correct automatic labels / all true originals; REVIEW is never correct
- PASS route_counts_reconcile: {"native": 203, "fast": 125, "deep": 26, "review": 6}
- PASS projection_reconciles_to_5M: 14 scenarios x 5,000,000
- PASS cost_arithmetic_uses_rates: incremental = cpu_s*32/3600 + GET*0.033/1000; simulated API = in*22/1e6 + out*88/1e6
- PASS controller_changes_routing: routing or decisions changed vs unpaced: ['baseline', 'under', 'scan_heavy', 'slow', 'paced_worst', 'scan_heavy_slow', 'extra']; mode/threshold label only: ['lean']
- PASS hard_cap_respected: max pledged 98,992.85
- PASS controller_uses_inventory_only_before_parsing: 6 paced runs; PDF raster status forecast from the pilot and learnt on parsing
- PASS lease_timeouts_reported_apart: simulated lease timeouts per run {"baseline": 0, "under": 0, "scan_heavy": 0, "slow": 0, "paced_worst": 0, "scan_heavy_slow": 35, "unpaced": 0, "lean": 0, "extra": 0}; policy decisions kept in policy_predicted_class
- PASS quality_weighted_like_cost: each scenario's weighted quality uses the row weights behind its referral projection (weighted referrals equal projected referrals in 14 of 14 scenarios)

Frozen configuration SHA-256: 3385de0e0c825a8c88c3fc01b1e90706d48db637528c703c5e59e3704c62be54
