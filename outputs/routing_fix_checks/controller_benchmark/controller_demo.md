# Budget controller: one workload, several budget conditions

Run `outputs/routing_fix_run`; ledgers from `outputs/routing_fix_run`. Same objects, same order, one shared content store (a read costs the same measured seconds in every scenario); same INR 99,000 authorization cap. Reference: `unpaced` (no controller, normal mode). Rate-card INR here are the local prototype's measured seconds at INR 32 per CPU-hour; projected INR are the 5M projections (reference = the unpaced ledger projected with the same scenario parameters).

| Scenario | Modes used | Docs with more / less verification | Fast pages (ref) | Deep pages (ref) | Refusals | Lease timeouts | Reviews (ref) | Decisions improved / worsened | Macro-F1 (ref) | Min critical recall (ref) | Projected 5M INR (ref) | Max authorized INR | Cap held | Recall target |
|---|---|---|---|---|---:|---:|---|---|---|---|---|---:|---|---|
| baseline | extra 353, normal 7 | 1 / 0 | 305 (305) | 43 (41) | 0 | 0 | 6 (6) | 0 / 0 | 0.9914 (0.9914) | 0.917 (0.917) | 40,401 (39,018) | 87,757 | yes | met |
| under | extra 353, normal 7 | 1 / 0 | 305 (305) | 43 (41) | 0 | 0 | 6 (6) | 0 / 0 | 0.9914 (0.9914) | 0.917 (0.917) | 25,557 (25,623) | 64,141 | yes | met |
| scan_heavy | extra 334, lean 14, normal 12 | 1 / 0 | 305 (305) | 43 (41) | 0 | 0 | 6 (6) | 0 / 0 | 0.9914 (0.9914) | 0.917 (0.917) | 56,455 (56,209) | 97,208 | yes | met |
| slow | lean 360 | 1 / 18 | 289 (305) | 30 (41) | 18 | 0 | 24 (6) | 0 / 18 | 0.9650 (0.9914) | 0.875 (0.917) | 95,653 (106,686) | 98,993 | yes | FAILED |
| paced_worst | lean 335, normal 13, extra 12 | 1 / 20 | 301 (305) | 15 (41) | 23 | 0 | 27 (6) | 0 / 21 | 0.9595 (0.9914) | 0.792 (0.917) | 79,270 (84,445) | 98,974 | yes | FAILED |
| scan_heavy_slow | lean 342, normal 18 | 5 / 63 | 223 (305) | 13 (41) | 69 | 35 | 109 (6) | 0 / 103 | 0.8206 (0.9914) | 0.667 (0.917) | 91,749 (158,421) | 98,983 | yes | FAILED |

**Cap held but a recall or Macro-F1 target failed:** slow (min critical recall 0.875, Macro-F1 0.9650, 24 reviews), paced_worst (min critical recall 0.792, Macro-F1 0.9595, 27 reviews), scan_heavy_slow (min critical recall 0.667, Macro-F1 0.8206, 109 reviews).

## Loosening: under-budget condition (`under`) vs reference

1 documents got more verification (+0 fast, +2 deep pages, 0.54 OCR s, ₹0.0048 rate-card); 0 got less (0 fast, 0 deep pages). Decisions: same decision 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| 584d3c4c | Proof of Address | pdf mixed residence_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0048 |

## Loosening: baseline condition (`baseline`) vs reference

1 documents got more verification (+0 fast, +2 deep pages, 0.54 OCR s, ₹0.0048 rate-card); 0 got less (0 fast, 0 deep pages). Decisions: same decision 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| 584d3c4c | Proof of Address | pdf mixed residence_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0048 |

## Tightening: scan-heavy stress (`scan_heavy`) vs reference

1 documents got more verification (+0 fast, +2 deep pages, 0.54 OCR s, ₹0.0048 rate-card); 0 got less (0 fast, 0 deep pages). Decisions: same decision 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| 584d3c4c | Proof of Address | pdf mixed residence_check | extra | deep p2: credential evidence recovery: partial evidence after the deep read: sharpened re-read; deep p3: credential evidence recovery: partial evidence after the deep read: sharpened re-read | - | REVIEW (credential_not_evidenced) → REVIEW (credential_not_evidenced) | same decision | +0.0048 |

## Tightening: scan-heavy traffic on slow instances (`scan_heavy_slow`) vs reference

5 documents got more verification (+6 fast, +0 deep pages, 0.91 OCR s, ₹0.0080 rate-card); 63 got less (-88 fast, -28 deep pages). Decisions: worsened 103, same decision 1.

| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | Outcome | ₹ rate-card |
|---|---|---|---|---|---|---|---|---:|
| 584d3c4c | Proof of Address | pdf mixed residence_check | lean | - | deep p1: higher fidelity or unread interior evidence; deep p2: credential evidence recovery: partial credential evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | REVIEW (credential_not_evidenced) → REVIEW (budget_fast_interior) | same decision | -0.0035 |
| b8fdd60e | Property & Collateral Documents | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Property & Collateral Documents → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| 02e06373 | Legal Contract | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Legal Contract → REVIEW (budget_fast) | worsened | -0.0006 |
| 455107cf | Company Constitution & Board Resolution | tiff image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Company Constitution & Board Resolution → REVIEW (budget_fast_interior) | worsened | -0.0013 |
| 31086e80 | Class 10 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (budget_fast) | worsened | -0.0006 |
| 7a691255 | Class 12 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 12 Marksheet → REVIEW (budget_fast) | worsened | -0.0010 |
| b696c68f | Bank Statement | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Bank Statement → REVIEW (budget_fast_interior) | worsened | -0.0014 |
| 404bc6fd | Credit Card Application | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Credit Card Application → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| 9589be95 | Credit Card Statement | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Credit Card Statement → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| 235a39ee | Credit Card Statement | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Credit Card Statement → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| 49cd8f1d | Salary Slip | pdf mixed general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Salary Slip → REVIEW (budget_fast_interior) | worsened | -0.0039 |
| 5aeb1a50 | Credit Card Statement | tiff image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Credit Card Statement → REVIEW (budget_fast_interior) | worsened | -0.0034 |
| 88fd9ffc | Property & Collateral Documents | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Property & Collateral Documents → REVIEW (budget_fast) | worsened | -0.0007 |
| e8e31d41 | Class 12 Marksheet | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Class 12 Marksheet → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| af0b4fc3 | Proof of Address | tiff image_only residence_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| 88d93dc3 | Proof of Identity | jpg image_only identity_check | normal | - | fast p1: weak boundary or insufficient visual evidence | Proof of Identity → REVIEW (budget_fast) | worsened | -0.0006 |
| c08f5c05 | Salary Slip | jpg image_only general | normal | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Salary Slip → REVIEW (budget_fast) | worsened | -0.0011 |
| df54c5fb | Loan Application Form | pdf mixed general | normal | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0025 |
| 9f2e73bc | Credit Card Statement | pdf image_only general | normal | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Credit Card Statement → REVIEW (budget_fast_interior) | worsened | -0.0028 |
| d488e478 | ITR | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | ITR → REVIEW (budget_fast) | worsened | -0.0048 |
| 9ccf2e61 | Proof of Identity | jpg image_only identity_check | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Proof of Identity → REVIEW (budget_fast) | worsened | -0.0045 |
| 61a21261 | Credit Card Application | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Credit Card Application → REVIEW (budget_fast_interior) | worsened | -0.0022 |
| c2924e64 | Class 10 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (budget_fast) | worsened | -0.0010 |
| 7561d090 | Proof of Identity | tiff image_only identity_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Identity → REVIEW (budget_fast_interior) | worsened | -0.0017 |
| 47ace7ac | Loan Application Form | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| 36fe2970 | Proof of Address | pdf image_only residence_check | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| 4e77eeb9 | Audited Financial Statements | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Audited Financial Statements → REVIEW (budget_fast_interior) | worsened | -0.0020 |
| e27759a6 | Loan Application Form | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0020 |
| cf59699e | Proof of Address | pdf mixed residence_check | lean | - | deep p1: higher fidelity or unread interior evidence; deep p2: credential evidence recovery: fast read too garbled to judge; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | Proof of Address → REVIEW (budget_fast_interior) | worsened | -0.0071 |
| 1c2f1baf | Property & Collateral Documents | tiff image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Property & Collateral Documents → REVIEW (budget_fast_interior) | worsened | -0.0012 |
| 33c692df | Loan Application Form | pdf image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0019 |
| 55d65362 | GST Registration / GST Return | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | GST Registration / GST Return → REVIEW (budget_fast_interior) | worsened | -0.0016 |
| 9148a4ca | GST Registration / GST Return | pdf image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; deep p3: higher fidelity or unread interior evidence; fast p2: boundary blank, generic or inconclusive | GST Registration / GST Return → REVIEW (budget_fast_interior) | worsened | -0.0052 |
| 31d20e9b | GST Registration / GST Return | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | GST Registration / GST Return → REVIEW (budget_fast_interior) | worsened | -0.0020 |
| 1c0f38d9 | Class 12 Marksheet | jpg image_only general | lean | - | fast p1: weak boundary or insufficient visual evidence | Class 12 Marksheet → REVIEW (budget_fast) | worsened | -0.0004 |
| eb17aa39 | Loan Application Form | tiff image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Loan Application Form → REVIEW (budget_fast_interior) | worsened | -0.0009 |
| 2de62392 | Class 10 Marksheet | jpg image_only general | lean | - | deep p1: higher fidelity or unread interior evidence; fast p1: weak boundary or insufficient visual evidence | Class 10 Marksheet → REVIEW (budget_fast) | worsened | -0.0053 |
| 55bfbd68 | Bank Statement | pdf mixed general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Bank Statement → REVIEW (budget_fast_interior) | worsened | -0.0018 |
| 0ddfc00d | Proof of Identity | jpg image_only identity_check | lean | - | fast p1: weak boundary or insufficient visual evidence | Proof of Identity → REVIEW (budget_fast) | worsened | -0.0010 |
| d294ba04 | Bank Statement | tiff image_only general | lean | - | fast p2: boundary blank, generic or inconclusive; fast p3: page check: unread page could hold another primary document | Bank Statement → REVIEW (budget_fast_interior) | worsened | -0.0015 |
| … 64 more rows in controller_documents.csv | | | | | | | | |

