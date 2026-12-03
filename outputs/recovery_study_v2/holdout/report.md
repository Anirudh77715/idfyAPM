# Fresh holdout: frozen recovery policy

Policy `deep1` {"max_reads": 1}, frozen before this holdout was scored (`policy_freeze.json`); model SHA-256 `706f03edeed8…` (`pre_freeze_model`). Scored once; referrals count as misses.

**Scope and support.** Synthetic documents generated for this study (seed 20261203) on the benchmark's test-family layouts (families 9-11) with new content. 12 base credential documents (6 Proof of Identity, 6 Proof of Address), each in 8 media derivatives uploaded in its own slot (96 uploads), plus 64 unsafe uploads (blank and intake forms, instruction pages, cover notes; 4 media, both slots) and 36 other-class uploads in a known slot. Two of the eight derivatives blur the credential values themselves, so this is a stress mix, not a bank mix. Derivatives of one document are dependent: the effective support is 6 documents per class, and the intervals below (Clopper-Pearson, per upload) are optimistic.

**Repaired split (v2).** Grouped by checksum, normalized text, near-duplicate skeleton, template family and derivative group (`dataset/split_check.json`: no group spans two splits). The exposed v1 holdout cover notes were replaced with new wording; 16 of 196 holdout uploads are new. The other 180 are byte-identical to v1 holdout uploads that were scored once in the original study, so this holdout is not untouched; the untouched evaluation is the fresh all-class test set (`outputs/fresh_test`). Extra-mode policy `deep3_sharp` {"max_reads": 3, "recipe": "unsharp:4.0:400:2"} was frozen in the same record.

| Class | Without recovery | With recovery | Extra-mode recovery | 95% interval (with) |
|---|---:|---:|---:|---|
| Proof of Identity | 36/48 (75.0%) | 43/48 (89.6%) | 43/48 (89.6%) | 0.773-0.965 |
| Proof of Address | 36/48 (75.0%) | 42/48 (87.5%) | 42/48 (87.5%) | 0.748-0.953 |

Helped 13, harmed 0. Wrong credential accepts: unsafe 0 -> 0 of 64, other-class 0 -> 0 of 36. Other-class correct 27 -> 34.
Recovery attempted on 73 uploads (42 unsafe, 7 other-class), recovered 13; 43 recovery pages, 6.14 OCR s, ₹0.0546 at the CPU rate (local prototype seconds).
Extra-mode recovery: helped 13 / harmed 0 vs no recovery, helped 0 / harmed 0 vs the standard policy; wrong credential accepts unsafe 0, other-class 0; 83 recovery pages, 17.57 OCR s.

| Medium | PoI without | PoI with | PoI extra | PoA without | PoA with | PoA extra |
|---|---:|---:|---:|---:|---:|---:|
| jpg_partial_blur | 3/6 | 3/6 | 3/6 | 3/6 | 3/6 | 3/6 |
| pdf_mixed_blur | 4/6 | 4/6 | 4/6 | 3/6 | 3/6 | 3/6 |
| pdf_mixed_rotated | 3/6 | 6/6 | 6/6 | 3/6 | 6/6 | 6/6 |
| pdf_scan_clean_control | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| pdf_scan_low_resolution | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| png_low_resolution | 2/6 | 6/6 | 6/6 | 3/6 | 6/6 | 6/6 |
| png_noisy_control | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |
| tiff_rotated | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 | 6/6 |

Unsafe uploads, with recovery: credential_not_evidenced 38, application_form_not_credential 26.
