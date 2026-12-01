# Part 2 measured run

Dataset: 1440 original objects, 1260 unique contents (12.5% duplicates), 12 template families. Test: 360 originals / 315 unique.

## Test metrics (abstentions count as wrong)

| Metric | Cheap baseline | Final policy (originals) | Final (unique reps) |
|---|---:|---:|---:|
| accuracy | 0.6417 | 0.9861 | 0.9841 |
| macro_precision | 1.0000 | 1.0000 | 1.0000 |
| macro_recall | 0.6417 | 0.9861 | 0.9841 |
| macro_f1 | 0.7677 | 0.9929 | 0.9919 |
| coverage | 0.6417 | 0.9861 | 0.9841 |
| accepted-only accuracy | 1.0000 | 1.0000 | 1.0000 |
| reviews | 129 | 5 (1.4%) | 5 |

## Critical-class automatic recall (95% Clopper-Pearson; referrals are misses)

| Class | Recall | Hits / support | 95% CI | Bonferroni (6 classes) lower | Support needed for lower bound ≥ 0.90 at this miss count |
|---|---:|---:|---|---:|---:|
| Legal Contract | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Proof of Identity | 0.958 | 23 / 24 | 0.789 – 0.999 | 0.722 | 54 |
| Proof of Address | 0.958 | 23 / 24 | 0.789 – 0.999 | 0.722 | 54 |
| Property & Collateral Documents | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Company Constitution & Board Resolution | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |
| Audited Financial Statements | 1.000 | 24 / 24 | 0.858 – 1.000 | 0.796 | 36 |

## Five-million projections

| Scenario | Paced | Total INR | Headroom vs 1L | Reviews | INR / object |
|---|---|---:|---:|---:|---:|
| baseline | yes | 36,552 | 63,448 | 64,286 | 0.00731 |
| under_budget | yes | 23,419 | 76,581 | 62,843 | 0.00468 |
| scan_heavy_unpaced | no | 53,063 | 46,937 | 66,305 | 0.01061 |
| scan_heavy_paced | yes | 52,823 | 47,177 | 66,305 | 0.01056 |
| low_duplicate | no | 41,828 | 58,172 | 64,286 | 0.00837 |
| slower_throughput_unpaced | no | 101,169 | -1,169 | 64,286 | 0.02023 |
| slower_throughput_paced | yes | 88,192 | 11,808 | 612,253 | 0.01764 |
| higher_escalation | no | 52,099 | 47,901 | 64,286 | 0.01042 |
| worst_unpaced | no | 81,998 | 18,002 | 66,305 | 0.01640 |
| worst_paced | yes | 77,212 | 22,788 | 286,341 | 0.01544 |

Actual external cash: INR 0.00. Rate-card equivalent of the final test pipeline: INR 0.2652 (0.000737 per object); simulated LLM what-if INR 0.0000.

## Throughput (measured on this machine)

| Quantity | Measured | Part 1 assumption |
|---|---:|---:|
| Prototype fast OCR, single thread | 14.00 pages/s (synthetic 770x920 px) | — |
| Dense A4 200 dpi OCR, single thread | 0.494 pages/s | — |
| Parallel speedup 4 / 8 workers | 3.09x / 4.29x | — |
| Fast OCR per 8-vCPU instance (4-worker credit) | 1.53 pages/s, INR 0.0058/page | T4 1.62 pages/s, INR 0.0137/page |
| Deep OCR per instance (A4 300 dpi) | 1.28 pages/s, INR 0.0069/page | T4 0.45 docs/s x 2.0 pages |
| Native 8-page PDF parse, single thread | 0.324 s | 3.50 docs/s per instance |

## Break-even fast-OCR throughput (per 8-vCPU instance, unpaced)

| Scenario | for INR 80k | for INR 99k | measured |
|---|---:|---:|---:|
| scan_heavy_unpaced | 0.928 | 0.727 | 1.527 |
| low_duplicate | 0.686 | 0.538 | 1.527 |
| slower_throughput_unpaced | 2.068 | 1.569 | 1.527 |
| higher_escalation | 0.917 | 0.721 | 1.527 |
| worst_unpaced | 1.572 | 1.230 | 1.527 |

## Quality checks

- PASS all_15_classes_in_test: 15 classes in test
- PASS no_split_leakage: max splits per group {'template_family_id': 1, 'checksum': 1, 'near_duplicate_group_id': 1}
- PASS ground_truth_absent_from_inputs: 0 IDs/paths/template tags found in 2346 extracted texts; features = page text, upload slot, format
- PASS duplicates_reuse_extraction: 360 decisions, 315 extractions
- PASS ocr_processes_actual_images: 85 of 87 image-only objects produced grounded evidence from OCR text
- PASS multipage_sampling_beyond_page_1: 104 objects had OCR on page 2+
- PASS thresholds_from_validation: fit=dev, calibrate=cal, select=val, audit=test
- PASS test_not_used_for_tuning: policy, model digest and thresholds written to frozen_config.json before the first test read; hash re-verified after test
- PASS each_critical_class_has_recall: {"Legal Contract": 1.0, "Proof of Identity": 0.9583, "Proof of Address": 0.9583, "Property & Collateral Documents": 1.0, "Company Constitution & Board Resolution": 1.0, "Audited Financial Statements": 1.0}
- PASS referrals_count_as_misses: recall = correct automatic labels / all true originals; REVIEW is never correct
- PASS route_counts_reconcile: {"native": 203, "fast": 129, "deep": 23, "review": 5}
- PASS projection_reconciles_to_5M: 10 scenarios x 5,000,000
- PASS cost_arithmetic_uses_rates: incremental = cpu_s*32/3600 + GET*0.033/1000; simulated API = in*22/1e6 + out*88/1e6
- PASS controller_changes_behaviour: {"modes":{"baseline":"{\"extra\": 353, \"normal\": 7}","under":"{\"extra\": 353, \"normal\": 7}","scan_heavy":"{\"extra\": 336, \"normal\": 14, \"lean\": 10}","slow":"{\"lean\": 346, \"normal\": 11, \"extra\": 3}","paced_worst":"{\"lean\": 324, \"normal\": 24, \"extra\": 12}","unpaced":"{\"normal\": 360}"},"mean_ordinary_threshold":{"baseline":0.924125,"under":0.924125,"scan_heavy":0.9203333333,"slow":0.8227083333,"paced_worst":0.8275,"unpaced":0.88},"fast_ocr_admissions":{"baseline":138,"under":138,"scan_heavy":138,"slow":127,"paced_worst":138,"unpaced":138},"deep_admissions":{"baseline":21,"under":21,"scan_heavy":21,"slow":16,"paced_worst":8,"unpaced":21},"llm_admissions":{"baseline":0,"under":0,"scan_heavy":0,"slow":0,"paced_worst":0,"unpaced":0},"reviews":{"baseline":5,"under":5,"scan_heavy":5,"slow":27,"paced_worst":17,"unpaced":5}}
- PASS hard_cap_respected: max pledged 98,983.28

Frozen configuration SHA-256: fde04c5e77fadd8b8084d0274e4b003af805a4e7dbbceda1d5945795cc5bde22
