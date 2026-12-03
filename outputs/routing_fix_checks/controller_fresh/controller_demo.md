# Budget controller: one workload, several budget conditions

Run `outputs/routing_fix_run`; ledgers from `outputs/fresh_test/evaluation`. Same objects, same order, one shared content store (a read costs the same measured seconds in every scenario); same INR 99,000 authorization cap. Reference: `unpaced` (no controller, normal mode). Rate-card INR here are the local prototype's measured seconds at INR 32 per CPU-hour; projected INR are the 5M projections (reference = the unpaced ledger projected with the same scenario parameters).

| Scenario | Modes used | Docs with more / less verification | Fast pages (ref) | Deep pages (ref) | Refusals | Lease timeouts | Reviews (ref) | Decisions improved / worsened | Macro-F1 (ref) | Min critical recall (ref) | Projected 5M INR (ref) | Max authorized INR | Cap held | Recall target |
|---|---|---|---|---|---:|---:|---|---|---|---|---|---:|---|---|
| baseline | extra 356, normal 4 | 6 / 0 | 298 (298) | 46 (37) | 0 | 1 | 11 (11) | 1 / 1 | 0.9841 (0.9841) | 0.917 (0.917) | 46,887 (44,785) | 87,723 | yes | met |
| under | extra 357, normal 3 | 6 / 0 | 298 (298) | 46 (37) | 0 | 1 | 11 (11) | 1 / 1 | 0.9841 (0.9841) | 0.917 (0.917) | 32,289 (29,693) | 63,810 | yes | met |
| scan_heavy | extra 344, normal 9, lean 7 | 6 / 1 | 298 (298) | 44 (37) | 1 | 3 | 14 (11) | 1 / 4 | 0.9795 (0.9841) | 0.833 (0.917) | 65,537 (63,227) | 93,774 | yes | FAILED |
| slow | lean 360 | 1 / 45 | 234 (298) | 20 (37) | 47 | 59 | 114 (11) | 0 / 103 | 0.8093 (0.9841) | 0.500 (0.917) | 95,248 (123,495) | 98,960 | yes | FAILED |
| paced_worst | lean 323, extra 23, normal 14 | 0 / 22 | 292 (298) | 12 (37) | 24 | 2 | 34 (11) | 0 / 23 | 0.9489 (0.9841) | 0.833 (0.917) | 88,493 (94,935) | 98,802 | yes | FAILED |
| scan_heavy_slow | lean 325, normal 25, extra 10 | 4 / 62 | 208 (298) | 18 (37) | 64 | 74 | 146 (11) | 0 / 135 | 0.7427 (0.9841) | 0.417 (0.917) | 94,562 (179,060) | 98,925 | yes | FAILED |

**Cap held but a recall or Macro-F1 target failed:** scan_heavy (min critical recall 0.833, Macro-F1 0.9795, 14 reviews), slow (min critical recall 0.500, Macro-F1 0.8093, 114 reviews), paced_worst (min critical recall 0.833, Macro-F1 0.9489, 34 reviews), scan_heavy_slow (min critical recall 0.417, Macro-F1 0.7427, 146 reviews).

## Loosening: under-budget condition (`under`) vs reference

6 documents got more verification (+0 fast, +9 deep pages, 1.26 OCR s, ₹0.0112 rate-card); 0 got less (0 fast, 0 deep pages). Decisions: same decision 5, worsened 1, improved 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| c9f304bf | Audited Financial Statements | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (unverified_mock_evidence) → Audited Financial Statements | improved | +0.0011 |
| fe38ed2d | Proof of Identity | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (missing_identity_address_purpose) | same decision | +0.0018 |
| 23a59f03 | Credit Card Application | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0012 |
| 4ac68d0f | Proof of Address | png image_only residence_check | extra | deep p1: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0022 |
| a9e3fe66 | Legal Contract | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0009 |
| d22e1c4c | Proof of Identity | tiff image_only identity_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0039 |
| e29ba106 | Property & Collateral Documents | tiff image_only general | extra | - | - | Property & Collateral Documents → REVIEW (production_lease_timeout) | worsened | +0.0000 |

## Loosening: baseline condition (`baseline`) vs reference

6 documents got more verification (+0 fast, +9 deep pages, 1.26 OCR s, ₹0.0112 rate-card); 0 got less (0 fast, 0 deep pages). Decisions: same decision 5, worsened 1, improved 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| c9f304bf | Audited Financial Statements | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (unverified_mock_evidence) → Audited Financial Statements | improved | +0.0011 |
| fe38ed2d | Proof of Identity | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (missing_identity_address_purpose) | same decision | +0.0018 |
| 23a59f03 | Credit Card Application | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0012 |
| 4ac68d0f | Proof of Address | png image_only residence_check | extra | deep p1: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0022 |
| a9e3fe66 | Legal Contract | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0009 |
| d22e1c4c | Proof of Identity | tiff image_only identity_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0039 |
| e29ba106 | Property & Collateral Documents | tiff image_only general | normal | - | - | Property & Collateral Documents → REVIEW (production_lease_timeout) | worsened | +0.0000 |

## Tightening: scan-heavy stress (`scan_heavy`) vs reference

6 documents got more verification (+0 fast, +9 deep pages, 1.26 OCR s, ₹0.0112 rate-card); 1 got less (0 fast, -2 deep pages). Decisions: same decision 5, worsened 4, improved 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| c9f304bf | Audited Financial Statements | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (unverified_mock_evidence) → Audited Financial Statements | improved | +0.0011 |
| fe38ed2d | Proof of Identity | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (missing_identity_address_purpose) | same decision | +0.0018 |
| 23a59f03 | Credit Card Application | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0012 |
| 4ac68d0f | Proof of Address | png image_only residence_check | extra | deep p1: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0022 |
| a9e3fe66 | Legal Contract | jpg image_only general | extra | deep p1: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (critical_conflict) | same decision | +0.0009 |
| d22e1c4c | Proof of Identity | tiff image_only identity_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0039 |
| 1ab011b7 | Company Constitution & Board Resolution | pdf mixed general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence | Company Constitution & Board Resolution → REVIEW (budget_deep) | worsened | -0.0023 |
| e29ba106 | Property & Collateral Documents | tiff image_only general | normal | - | - | Property & Collateral Documents → REVIEW (production_lease_timeout) | worsened | +0.0000 |
| 67d2c0a6 | Proof of Identity | pdf image_only identity_check | extra | - | - | Proof of Identity → REVIEW (production_lease_timeout) | worsened | +0.0000 |
| a9f19446 | Proof of Identity | pdf mixed identity_check | extra | - | - | Proof of Identity → REVIEW (production_lease_timeout) | worsened | +0.0000 |

## Tightening: scan-heavy traffic on slow instances (`scan_heavy_slow`) vs reference

4 documents got more verification (+3 fast, +4 deep pages, 0.94 OCR s, ₹0.0083 rate-card); 62 got less (-93 fast, -23 deep pages). Decisions: worsened 135, same decision 4.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| c9f304bf | Audited Financial Statements | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | REVIEW (unverified_mock_evidence) → REVIEW (budget_fast) | same decision | -0.0005 |
| a9e3fe66 | Legal Contract | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | REVIEW (critical_conflict) → REVIEW (budget_fast) | same decision | -0.0009 |
| d22e1c4c | Proof of Identity | tiff image_only identity_check | lean | - | deep p1: higher fidelity or unread interior evidence; deep p2: credential evidence recovery: partial credential evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | REVIEW (credential_not_evidenced) → REVIEW (budget_fast_interior) | same decision | -0.0021 |
| fe38ed2d | Proof of Identity | tiff image_only general | extra | deep p1: extra verification: deep re-read before referral; deep p2: extra verification: deep re-read before referral | - | REVIEW (critical_conflict) → REVIEW (missing_identity_address_purpose) | same decision | +0.0018 |
| daa9cb1f | Loan Application Form | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Loan Application Form → REVIEW (budget_fast) | worsened | -0.0014 |
| af5e9b45 | Bank Statement | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Bank Statement → REVIEW (budget_fast) | worsened | -0.0011 |
| 658e270d | Class 10 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (production_lease_timeout) | worsened | -0.0009 |
| f8a8642c | Proof of Address | tiff image_only residence_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| 3f43c267 | Company Constitution & Board Resolution | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Company Constitution & Board Resolution → REVIEW (budget_fast_interior) | worsened | -0.0020 |
| 4e5a8903 | GST Registration / GST Return | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | GST Registration / GST Return → REVIEW (budget_fast) | worsened | -0.0046 |
| 30ede288 | Loan Application Form | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0021 |
| 465f3af8 | Credit Card Statement | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Credit Card Statement → REVIEW (budget_fast) | worsened | -0.0012 |
| e6ff9298 | Proof of Identity | pdf image_only identity_check | extra | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Identity → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| 27f5bbe1 | Audited Financial Statements | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Audited Financial Statements → REVIEW (budget_fast) | worsened | -0.0008 |
| 177418cf | Class 10 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (budget_fast) | worsened | -0.0005 |
| 7922f604 | Proof of Address | pdf mixed residence_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0019 |
| 45e8cf14 | Class 12 Marksheet | tiff image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Class 12 Marksheet → REVIEW (budget_fast_interior) | worsened | -0.0033 |
| 648fcee0 | Class 12 Marksheet | pdf mixed general | normal | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Class 12 Marksheet → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| bc1963fc | Property & Collateral Documents | pdf mixed general | normal | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Property & Collateral Documents → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| ffbe9e0e | Company Constitution & Board Resolution | pdf mixed general | normal | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Company Constitution & Board Resolution → REVIEW (budget_fast_interior) | worsened | -0.0022 |
| a4f6d01a | Class 12 Marksheet | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Class 12 Marksheet → REVIEW (budget_fast) | worsened | -0.0043 |
| ec57ff77 | Salary Slip | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Salary Slip → REVIEW (budget_fast) | worsened | -0.0008 |
| 0ee8481f | GST Registration / GST Return | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | GST Registration / GST Return → REVIEW (production_lease_timeout) | worsened | -0.0018 |
| b8ffb4a4 | GST Registration / GST Return | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | GST Registration / GST Return → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| 00a3c844 | ITR | tiff image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | ITR → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| e1ba5d0e | ITR | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | ITR → REVIEW (budget_fast_interior) | worsened | -0.0017 |
| 754e6a58 | ITR | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | ITR → REVIEW (budget_fast_interior) | worsened | -0.0017 |
| d0e5888d | Credit Card Statement | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Credit Card Statement → REVIEW (budget_fast) | worsened | -0.0035 |
| 3b328ad0 | Proof of Address | pdf image_only residence_check | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0056 |
| 8cf2976c | Legal Contract | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Legal Contract → REVIEW (budget_fast_interior) | worsened | -0.0020 |
| e7da5753 | Credit Card Application | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Credit Card Application → REVIEW (budget_fast_interior) | worsened | -0.0019 |
| 88fd9b8b | Credit Card Application | pdf mixed general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Credit Card Application → REVIEW (production_lease_timeout) | worsened | -0.0045 |
| 1ec2e003 | Company Constitution & Board Resolution | tiff image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Company Constitution & Board Resolution → REVIEW (budget_fast_interior) | worsened | -0.0017 |
| 758acb34 | Proof of Address | pdf mixed residence_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0022 |
| f4a78298 | Bank Statement | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Bank Statement → REVIEW (budget_fast) | worsened | -0.0066 |
| b6b36bfb | Class 10 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (budget_fast) | worsened | -0.0009 |
| 1ab011b7 | Company Constitution & Board Resolution | pdf mixed general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Company Constitution & Board Resolution → REVIEW (budget_fast_interior) | worsened | -0.0047 |
| ace3d340 | Loan Application Form | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Loan Application Form → REVIEW (budget_fast) | worsened | -0.0010 |
| b9f06f16 | Legal Contract | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Legal Contract → REVIEW (budget_fast) | worsened | -0.0009 |
| 614ad1c4 | Property & Collateral Documents | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Property & Collateral Documents → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| … 99 more rows in controller_documents.csv | | | | | | | | |

