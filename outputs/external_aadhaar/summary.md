# Out-of-distribution check: third-party synthetic Aadhaar cards

Data: Javeriya, S. B. and Makandar, A. (2024). Custom-Generated Synthetic Aadhar Card Dataset for Robust Identity Authentication Research. Mendeley Data, V1. doi:10.17632/wk6n8fhx3c.1 (CC BY 4.0). 1,000 JPEGs = 100 fake cards x front/back x 5 transformations (blur, contrast, hue/saturation, scale up, scale down). Images are not redistributed.

Model: frozen `outputs/final_run` (model SHA-256 `cfded6e3b221...` verified), gate set [0.88, 0.8, 0.66, 0.7, 0.2], deep OCR on, no budget controller. Nothing was refitted or re-tuned.

| Upload slot | Correct automatic decisions | Sent to review | Wrong automatic decisions | Wrong-accept 95% upper bound (cards) | CPU s / image |
|---|---|---|---|---|---|
| `identity_check` | 0 of 1000 (0.0%) | 1000 | 0 (0 as a non-critical class) | 2.8% (n=105) | 0.16 |
| `residence_check` | 0 of 1000 (0.0%) | 1000 | 0 (0 as a non-critical class) | 2.8% (n=105) | 0.16 |
| `general` | 0 of 1000 (0.0%) | 1000 | 0 (0 as a non-critical class) | 2.8% (n=105) | 0.16 |

`general` counts either Proof of Identity or Proof of Address as correct: the taxonomy separates them by the upload slot's purpose, and an Aadhaar card serves both.

## Review reasons

- `identity_check`: unverified_mock_evidence 976, critical_conflict 24
- `residence_check`: unverified_mock_evidence 976, critical_conflict 24
- `general`: critical_conflict 626, unverified_mock_evidence 374

## Printed card labels found by OCR (share of images)

| Label | Front | Back | Covered by the frozen evidence rules? |
|---|---|---|---|
| DOB | 96% | 4% | no |
| Government of India | 9% | 1% | no |
| Unique Identification Authority | 0% | 0% | no |
| uidai.gov.in | 0% | 0% | no |
| Address | 4% | 96% | no |
| Male/Female | 58% | 2% | no |
| Aadhaar (Latin script) | 0% | 0% | yes |
| date of birth | 0% | 0% | yes |

## By side and transformation (`identity_check` slot)

| Side | Transformation | Correct | Review | Wrong |
|---|---|---|---|---|
| back | blurred | 0 | 100 | 0 |
| back | contrast_adjusted | 0 | 100 | 0 |
| back | hue_sat_adjusted | 0 | 100 | 0 |
| back | scaled_down | 0 | 100 | 0 |
| back | scaled_up | 0 | 100 | 0 |
| front | blurred | 0 | 100 | 0 |
| front | contrast_adjusted | 0 | 100 | 0 |
| front | hue_sat_adjusted | 0 | 100 | 0 |
| front | scaled_down | 0 | 100 | 0 |
| front | scaled_up | 0 | 100 | 0 |
