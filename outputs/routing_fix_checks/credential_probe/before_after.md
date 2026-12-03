# Credential gate probe: `after` vs `credential_probe`

| Case | Expect | Medium | Profile | Slot | Before: decision (reason) | After: decision (reason) | After verdict |
|---|---|---|---|---|---|---|---|
| blank_form_variant | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_form_variant | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| blank_form_variant | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| blank_form_variant | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_form_variant | no_credential | native | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_form_variant | no_credential | native | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_form_variant | no_credential | scan | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_form_variant | no_credential | scan | default | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_form_variant | no_credential | scan | default | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_form_variant | no_credential | scan | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_form_variant | no_credential | scan | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_form_variant | no_credential | scan | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_kyc_fields | no_credential | native | default | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | native | default | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_kyc_fields | no_credential | native | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | native | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | scan | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_kyc_fields | no_credential | scan | default | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | scan | default | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | scan | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| blank_kyc_fields | no_credential | scan | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| blank_kyc_fields | no_credential | scan | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| contract_mentions_aadhaar | no_credential | native | default | general | Legal Contract | Legal Contract | other_class |
| contract_mentions_aadhaar | no_credential | native | default | identity_check | Legal Contract | Legal Contract | other_class |
| contract_mentions_aadhaar | no_credential | native | default | residence_check | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| contract_mentions_aadhaar | no_credential | native | id-profile-2 | general | Legal Contract | Legal Contract | other_class |
| contract_mentions_aadhaar | no_credential | native | id-profile-2 | identity_check | Legal Contract | Legal Contract | other_class |
| contract_mentions_aadhaar | no_credential | native | id-profile-2 | residence_check | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| cover_letter | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| cover_letter | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_letter | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_letter | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| cover_letter | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_letter | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_note_variant | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| cover_note_variant | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_note_variant | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_note_variant | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| cover_note_variant | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| cover_note_variant | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| credential_aadhaar | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_aadhaar | credential | native | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_aadhaar | credential | native | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_aadhaar | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_aadhaar | credential | native | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_aadhaar | credential | native | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| credential_aadhaar | credential | scan | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_aadhaar | credential | scan | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_aadhaar | credential | scan | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_aadhaar | credential | scan | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_aadhaar | credential | scan | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_aadhaar | credential | scan | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| credential_driving_licence | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_driving_licence | credential | native | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_driving_licence | credential | native | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_driving_licence | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_driving_licence | credential | native | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_driving_licence | credential | native | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| credential_pan | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_pan | credential | native | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_pan | credential | native | default | residence_check | REVIEW (unverified_mock_evidence) | REVIEW (unverified_mock_evidence) | correct |
| credential_pan | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_pan | credential | native | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_pan | credential | native | id-profile-2 | residence_check | REVIEW (unverified_mock_evidence) | REVIEW (unverified_mock_evidence) | correct |
| credential_passport | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_passport | credential | native | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_passport | credential | native | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_passport | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_passport | credential | native | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_passport | credential | native | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| credential_passport | credential | scan | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_passport | credential | scan | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_passport | credential | scan | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_passport | credential | scan | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_passport | credential | scan | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_passport | credential | scan | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| credential_voter_id | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_voter_id | credential | native | default | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_voter_id | credential | native | default | residence_check | Proof of Address | Proof of Address | correct |
| credential_voter_id | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| credential_voter_id | credential | native | id-profile-2 | identity_check | Proof of Identity | Proof of Identity | correct |
| credential_voter_id | credential | native | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |
| document_cover_note | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| document_cover_note | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| document_cover_note | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| document_cover_note | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| document_cover_note | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| document_cover_note | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| kyc_checklist | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| kyc_checklist | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist_address | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| kyc_checklist_address | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist_address | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist_address | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| kyc_checklist_address | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| kyc_checklist_address | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_instructions | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| onboarding_instructions | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_instructions | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_instructions | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| onboarding_instructions | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_instructions | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_variant_aadhaar | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| onboarding_variant_aadhaar | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_variant_aadhaar | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_variant_aadhaar | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| onboarding_variant_aadhaar | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| onboarding_variant_aadhaar | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| populated_intake_form | no_credential | native | default | general | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | native | default | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | native | default | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | native | id-profile-2 | general | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | native | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | native | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | default | general | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | default | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | default | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | id-profile-2 | general | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | id-profile-2 | identity_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_intake_form | no_credential | scan | id-profile-2 | residence_check | REVIEW (application_form_not_credential) | REVIEW (application_form_not_credential) | referred |
| populated_number_no_issuer | no_credential | native | default | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| populated_number_no_issuer | no_credential | native | default | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| populated_number_no_issuer | no_credential | native | default | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| populated_number_no_issuer | no_credential | native | id-profile-2 | general | REVIEW (critical_conflict) | REVIEW (critical_conflict) | referred |
| populated_number_no_issuer | no_credential | native | id-profile-2 | identity_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| populated_number_no_issuer | no_credential | native | id-profile-2 | residence_check | REVIEW (credential_not_evidenced) | REVIEW (credential_not_evidenced) | referred |
| utility_bill | credential | native | default | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| utility_bill | credential | native | default | identity_check | REVIEW (unverified_mock_evidence) | REVIEW (unverified_mock_evidence) | correct |
| utility_bill | credential | native | default | residence_check | Proof of Address | Proof of Address | correct |
| utility_bill | credential | native | id-profile-2 | general | REVIEW (missing_identity_address_purpose) | REVIEW (missing_identity_address_purpose) | correct |
| utility_bill | credential | native | id-profile-2 | identity_check | REVIEW (unverified_mock_evidence) | REVIEW (unverified_mock_evidence) | correct |
| utility_bill | credential | native | id-profile-2 | residence_check | Proof of Address | Proof of Address | correct |

Legitimate credential decisions newly referred or changed by the gate: 0
