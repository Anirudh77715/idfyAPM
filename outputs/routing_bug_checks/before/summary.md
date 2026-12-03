# Routing bug probes: before

Source digest `c3bb925461c484eedfe8719fc97816d93a2b4656eeccc313c95c9468065c44cc` (35 files); config `configs\final.yaml` sha256 `6f84af4b2b3d…`; model `cd274f2c38e3…`; gates [0.88, 0.8, 0.66, 0.7, 0.2]; page_check None; evidence_recovery {'max_reads': 1}.

Rows meeting the post-fix expectation: **7 / 17**.

| group | case | original | slot | predicted_class | review_reason | candidate_class | calibrated_confidence | fast_pages | page_check_pages | s3_reads | pass |
|---|---|---|---|---|---|---|---|---|---|---|---|
| mixed_pdf | scan_contract | mixed_scan_contract | general | Bank Statement |  | Bank Statement | 0.9986 | 0 | 0 | 1 | False |
| mixed_pdf | scan_contract_check_denied | mixed_scan_contract | general | Bank Statement |  | Bank Statement | 0.9986 | 0 | 0 | 1 | False |
| mixed_pdf | all_native_conflict | mixed_all_native | general | REVIEW | mixed_primary_documents | Bank Statement | 0.9986 | 0 | 0 | 1 | True |
| mixed_pdf | blank_separator | mixed_blank_separator | general | Bank Statement |  | Bank Statement | 0.9986 | 0 | 0 | 1 | False |
| mixed_pdf | supporting_schedule | mixed_supporting_schedule | general | Legal Contract |  | Legal Contract | 0.9991 | 0 | 0 | 1 | False |
| hidden_xlsx | hidden_sheet_contract | hidden_contract | general | Legal Contract |  | Legal Contract | 0.9991 | 0 | 0 | 1 | False |
| hidden_xlsx | veryhidden_sheet_contract | veryhidden_contract | general | Legal Contract |  | Legal Contract | 0.9991 | 0 | 0 | 1 | False |
| hidden_xlsx | visible_only_control | visible_only | general | REVIEW | unverified_mock_evidence | Salary Slip | 0.0 | 0 | 0 | 1 | True |
| hidden_xlsx | visible_contract_control | visible_contract | general | Legal Contract |  | Legal Contract | 0.999 | 0 | 0 | 1 | True |
| duplicate_order | txt_first | statement_txt | general | Bank Statement |  | Bank Statement | 0.9987 | 0 | 0 | 1 | False |
| duplicate_order | txt_first | statement_pdf | general | Bank Statement |  | Bank Statement | 0.9988 | 0 | 0 | 0 | False |
| duplicate_order | pdf_first | statement_pdf | general | REVIEW | unsupported_format | Salary Slip | 0.296 | 0 | 0 | 1 | False |
| duplicate_order | pdf_first | statement_txt | general | REVIEW | unsupported_format | Salary Slip | 0.2888 | 0 | 0 | 0 | False |
| credential_slots | identity_first | credential_identity_check | identity_check | Proof of Identity |  | Proof of Identity | 0.9997 | 0 | 0 | 1 | True |
| credential_slots | identity_first | credential_residence_check | residence_check | Proof of Address |  | Proof of Address | 0.9996 | 0 | 0 | 0 | True |
| credential_slots | residence_first | credential_residence_check | residence_check | Proof of Address |  | Proof of Address | 0.9996 | 0 | 0 | 1 | True |
| credential_slots | residence_first | credential_identity_check | identity_check | Proof of Identity |  | Proof of Identity | 0.9997 | 0 | 0 | 0 | True |

OCR reads and admissions per row are in `decisions.csv` (`ocr_reads`, `page_check`, `admissions`).
