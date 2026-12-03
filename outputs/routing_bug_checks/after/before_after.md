# Routing bug probes: before vs after

Before: source digest `c3bb925461c4…`, config sha `6f84af4b2b3d…`. After: source digest `549876b7da04…`, config sha `63410288dafb…`. Same frozen model `cd274f2c38e3…` and gates [0.88, 0.8, 0.66, 0.7, 0.2].

Rows meeting the post-fix expectation: before 7 / 17, after 17 / 17.

| Group | Case | Original | Before | After | Fast pages before → after | Page-check pages after | Extractions in batch (before → after) | Meets expectation (before → after) |
|---|---|---|---|---|---|---|---|---|
| mixed_pdf | scan_contract | mixed_scan_contract | Bank Statement 99.86% | REVIEW (mixed_primary_documents) | 0 → 1 | 1 | 1 → 1 | False → True |
| mixed_pdf | scan_contract_check_denied | mixed_scan_contract | Bank Statement 99.86% | REVIEW (budget_page_check) | 0 → 0 | 0 | 1 → 1 | False → True |
| mixed_pdf | all_native_conflict | mixed_all_native | REVIEW (mixed_primary_documents) | REVIEW (mixed_primary_documents) | 0 → 0 | 0 | 1 → 1 | True → True |
| mixed_pdf | blank_separator | mixed_blank_separator | Bank Statement 99.86% | Bank Statement 99.86% | 0 → 1 | 1 | 1 → 1 | False → True |
| mixed_pdf | supporting_schedule | mixed_supporting_schedule | Legal Contract 99.91% | Legal Contract 99.90% | 0 → 1 | 1 | 1 → 1 | False → True |
| hidden_xlsx | hidden_sheet_contract | hidden_contract | Legal Contract 99.91% | REVIEW (unverified_mock_evidence) | 0 → 0 | 0 | 1 → 1 | False → True |
| hidden_xlsx | veryhidden_sheet_contract | veryhidden_contract | Legal Contract 99.91% | REVIEW (unverified_mock_evidence) | 0 → 0 | 0 | 1 → 1 | False → True |
| hidden_xlsx | visible_only_control | visible_only | REVIEW (unverified_mock_evidence) | REVIEW (unverified_mock_evidence) | 0 → 0 | 0 | 1 → 1 | True → True |
| hidden_xlsx | visible_contract_control | visible_contract | Legal Contract 99.90% | Legal Contract 99.90% | 0 → 0 | 0 | 1 → 1 | True → True |
| duplicate_order | txt_first | statement_txt | Bank Statement 99.87% | Bank Statement 99.87% | 0 → 0 | 0 | 1 → 1 | False → True |
| duplicate_order | txt_first | statement_pdf | Bank Statement 99.88% | Bank Statement 99.88% | 0 → 0 | 0 | 1 → 1 | False → True |
| duplicate_order | pdf_first | statement_pdf | REVIEW (unsupported_format) | Bank Statement 99.88% | 0 → 0 | 0 | 1 → 1 | False → True |
| duplicate_order | pdf_first | statement_txt | REVIEW (unsupported_format) | Bank Statement 99.87% | 0 → 0 | 0 | 1 → 1 | False → True |
| credential_slots | identity_first | credential_identity_check | Proof of Identity 99.97% | Proof of Identity 99.97% | 0 → 0 | 0 | 1 → 1 | True → True |
| credential_slots | identity_first | credential_residence_check | Proof of Address 99.96% | Proof of Address 99.96% | 0 → 0 | 0 | 1 → 1 | True → True |
| credential_slots | residence_first | credential_residence_check | Proof of Address 99.96% | Proof of Address 99.96% | 0 → 0 | 0 | 1 → 1 | True → True |
| credential_slots | residence_first | credential_identity_check | Proof of Identity 99.97% | Proof of Identity 99.97% | 0 → 0 | 0 | 1 → 1 | True → True |
