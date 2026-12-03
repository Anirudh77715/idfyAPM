# Fresh test set: scored once after the freeze

Frozen run `outputs/routing_fix_run` (source digest `549876b7da04…`, freeze `3385de0e0c82…`, model `706f03edeed8…`). Fresh set: seed 20261205, layout families [12, 13, 14] (unused by the benchmark and the recovery studies), manifest `bf033991a53b…`, overlap check passed. Synthetic documents from the benchmark generator; referrals count as misses. Scored once, under the baseline controller (headline) and every other scenario (below).

**360 uploads of 315 distinct underlying files** (byte copies, and credentials re-uploaded in the other identity slot, are extra uploads of one file).

| Target | Fresh result | |
|---|---|---|
| Macro-F1 ≥ 0.85 | 0.9841 | **met** |
| Recall ≥ 0.90: Legal Contract | 23/24 = 0.958 (95% lower 0.789) | **met** |
| Recall ≥ 0.90: Proof of Identity | 22/24 = 0.917 (95% lower 0.730) | **met** |
| Recall ≥ 0.90: Proof of Address | 22/24 = 0.917 (95% lower 0.730) | **met** |
| Recall ≥ 0.90: Property & Collateral Documents | 23/24 = 0.958 (95% lower 0.789) | **met** |
| Recall ≥ 0.90: Company Constitution & Board Resolution | 24/24 = 1.000 (95% lower 0.858) | **met** |
| Recall ≥ 0.90: Audited Financial Statements | 24/24 = 1.000 (95% lower 0.858) | **met** |
| Projected baseline cost < ₹1,00,000 for 5M | ₹46,887 (largest authorization in any paced scenario ₹98,960) | **met** |
| Human review | 11 of 360 uploads (3.1%); 194,777 of 5M projected | reported |

Measured local CPU 35.8 s; rate-card equivalent ₹0.3289; simulated API ₹0.0096; actual cash ₹0.

## Per class (baseline)

| Class | Uploads | Distinct files | Files also uploaded as the other identity class | Correct | Referred |
|---|---:|---:|---:|---:|---:|
| Bank Statement | 24 | 21 | 0 | 24 | 0 |
| Legal Contract | 24 | 21 | 0 | 23 | 1 |
| Proof of Identity | 24 | 24 | 6 | 22 | 2 |
| Proof of Address | 24 | 24 | 6 | 22 | 2 |
| Loan Application Form | 24 | 21 | 0 | 24 | 0 |
| Salary Slip | 24 | 21 | 0 | 23 | 1 |
| ITR | 24 | 21 | 0 | 24 | 0 |
| Property & Collateral Documents | 24 | 21 | 0 | 23 | 1 |
| Credit Card Application | 24 | 21 | 0 | 21 | 3 |
| Credit Card Statement | 24 | 21 | 0 | 23 | 1 |
| Class 10 Marksheet | 24 | 21 | 0 | 24 | 0 |
| Class 12 Marksheet | 24 | 21 | 0 | 24 | 0 |
| Company Constitution & Board Resolution | 24 | 21 | 0 | 24 | 0 |
| GST Registration / GST Return | 24 | 21 | 0 | 24 | 0 |
| Audited Financial Statements | 24 | 21 | 0 | 24 | 0 |

## Scenarios

| Scenario | Label | Macro-F1 | Min critical recall | Coverage | Projected ₹ | Max authorized ₹ | Flags |
|---|---|---:|---:|---:|---:|---:|---|
| baseline | diagnosis only | 0.9841 | 0.917 | 0.969 | 46,887 | 87,723 | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.857 |
| under_budget | diagnosis only | 0.9841 | 0.917 | 0.969 | 32,289 | 63,810 | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.840 |
| scan_heavy_unpaced | diagnosis only | 0.9841 | 0.917 | 0.969 | 63,227 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.876, Audited Financial Statements 0.897; unpaced: no authorization ledger; the cap is checked only by this projection |
| scan_heavy_paced | diagnosis only | 0.9795 | 0.833 | 0.961 | 65,537 | 93,774 | fits the budget but misses Proof of Identity 0.833; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.772 |
| low_duplicate | diagnosis only | 0.9841 | 0.917 | 0.969 | 50,979 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.857; unpaced: no authorization ledger; the cap is checked only by this projection |
| slower_throughput_unpaced | diagnosis only | 0.9841 | 0.917 | 0.969 | 123,495 | - | under the projected mix (weighted sensitivity estimate) misses Proof of Identity 0.857; over the INR 99,000 cap (projected 123,495); unpaced: no authorization ledger; the cap is checked only by this projection |
| slower_throughput_paced | diagnosis only | 0.8093 | 0.500 | 0.683 | 95,248 | 98,960 | fits the budget but misses Legal Contract 0.792, Proof of Identity 0.583, Proof of Address 0.500, Property & Collateral Documents 0.625, Company Constitution & Board Resolution 0.708, Audited Financial Statements 0.667, macro-F1 0.809; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Legal Contract 0.637, Proof of Identity 0.420, Proof of Address 0.428, Property & Collateral Documents 0.482, Company Constitution & Board Resolution 0.536, Audited Financial Statements 0.574, macro-F1 0.731 |
| higher_escalation | diagnosis only | 0.9841 | 0.917 | 0.969 | 62,588 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.857; unpaced: no authorization ledger; the cap is checked only by this projection |
| worst_unpaced | diagnosis only | 0.9841 | 0.917 | 0.969 | 94,935 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.876, Audited Financial Statements 0.897; unpaced: no authorization ledger; the cap is checked only by this projection |
| worst_paced | diagnosis only | 0.9489 | 0.833 | 0.906 | 88,493 | 98,802 | fits the budget but misses Legal Contract 0.833, Proof of Identity 0.833, Proof of Address 0.833, Property & Collateral Documents 0.875, Company Constitution & Board Resolution 0.833; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Legal Contract 0.703, Proof of Identity 0.787, Proof of Address 0.800, Property & Collateral Documents 0.806, Company Constitution & Board Resolution 0.745, Audited Financial Statements 0.897 |
| scan_heavy_slow_unpaced | diagnosis only | 0.9841 | 0.917 | 0.969 | 179,060 | - | under the projected mix (weighted sensitivity estimate) misses Proof of Identity 0.876, Audited Financial Statements 0.897; over the INR 99,000 cap (projected 179,060); unpaced: no authorization ledger; the cap is checked only by this projection |
| scan_heavy_slow_paced | diagnosis only | 0.7427 | 0.417 | 0.594 | 94,562 | 98,925 | fits the budget but misses Legal Contract 0.625, Proof of Identity 0.542, Proof of Address 0.417, Property & Collateral Documents 0.542, Company Constitution & Board Resolution 0.667, Audited Financial Statements 0.583, macro-F1 0.743; fits the budget but, under the projected mix (weighted sensitivity estimate), misses Legal Contract 0.369, Proof of Identity 0.400, Proof of Address 0.346, Property & Collateral Documents 0.425, Company Constitution & Board Resolution 0.523, Audited Financial Statements 0.398, macro-F1 0.609 |
| lean_mode_unpaced | diagnosis only | 0.9841 | 0.917 | 0.969 | 44,622 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.857; unpaced: no authorization ledger; the cap is checked only by this projection |
| extra_mode_unpaced | diagnosis only | 0.9855 | 0.917 | 0.972 | 45,293 | - | fits the budget but, under the projected mix (weighted sensitivity estimate), misses Proof of Identity 0.857; unpaced: no authorization ledger; the cap is checked only by this projection |

## Misses (baseline)

| True class | Decision | Reason | Format | Scan | Slot |
|---|---|---|---|---|---|
| Property & Collateral Documents | REVIEW | production_lease_timeout | tiff | image_only | general |
| Proof of Address | REVIEW | missing_identity_address_purpose | eml | native | general |
| Proof of Identity | REVIEW | missing_identity_address_purpose | tiff | image_only | general |
| Credit Card Application | REVIEW | critical_conflict | tiff | image_only | general |
| Salary Slip | REVIEW | encrypted | pdf | native | general |
| Credit Card Application | REVIEW | critical_conflict | tiff | image_only | general |
| Credit Card Statement | REVIEW | multi_primary_bundle | eml | native | general |
| Proof of Address | REVIEW | credential_not_evidenced | png | image_only | residence_check |
| Credit Card Application | REVIEW | critical_conflict | pdf | image_only | general |
| Legal Contract | REVIEW | critical_conflict | jpg | image_only | general |
| Proof of Identity | REVIEW | credential_not_evidenced | tiff | image_only | identity_check |
