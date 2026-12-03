# Recovery policy selection, repaired split (v2)

Same rule as the original study (`outputs/recovery_study/compare_sequential/selection.md`), fixed before scoring:
on development uploads, maximise correct own-slot credential decisions subject to zero wrong credential accepts on
unsafe documents (blank / intake forms, instruction pages, cover notes) and on other-class uploads; break ties by
lower recovery OCR seconds, then by the smaller read limit. Validation must then show no harm. The holdout is
scored only after `policy_freeze.json` exists.

What changed from v1: the split is now grouped by checksum, normalized text, digit/credential-name skeleton,
template family and derivative group (`dataset/split_check.json`: no group spans two splits). Cover notes 3-6
(validation and holdout) have new wording, so no holdout cover note reuses a development or validation text
(`../split_check_v1.json` shows the 16 exposed v1 holdout uploads; `../split_check_v2.json` shows none). Model
and gates: `outputs/pre_freeze_model` (model `706f03ed…`, stopped at its freeze before any test document was
read). Only three policies were rescored: `none`, the v1 choice `deep1`, and `deep3_sharp`, the candidate for the
controller's extra mode.

Development (192 credentials, 96 unsafe, 72 other-class uploads):

| Policy | Correct credentials | Helped / harmed | Wrong credential accepts (unsafe / other) | Recovery pages | Recovery OCR s |
|---|---:|---:|---:|---:|---:|
| none | 168 | - | 0 / 0 | 0 | 0.00 |
| deep1 | 184 | 16 / 0 | 0 / 0 | 53 | 8.61 |
| deep3_sharp | 184 | 16 / 0 | 0 / 0 | 99 | 20.57 |

Validation (96 credentials, 64 unsafe, 36 other-class):

| Policy | Correct credentials | Helped / harmed | Wrong credential accepts (unsafe / other) | Recovery pages | Recovery OCR s |
|---|---:|---:|---:|---:|---:|
| none | 90 | - | 0 / 0 | 0 | 0.00 |
| deep1 | 93 | 3 / 0 | 0 / 0 | 22 | 3.03 |
| deep3_sharp | 94 | 4 / 0 | 0 / 0 | 48 | 10.16 |

Chosen for the standard modes (lean / normal): **deep1** (`evidence_recovery: {max_reads: 1}`), by the tie-break
on development, unchanged from v1. Confirmed on validation: helped 3, harmed 0, no wrong credential accept.

Chosen for the controller's extra mode: **deep3_sharp** (`{max_reads: 3, recipe: unsharp:4.0:400:2}`), the
policy with the most correct credentials on development + validation (278 vs 277) with zero wrong credential
accepts and zero harm. Extra mode is entered only when the budget forecast has room (`budget.Controller`), so the
higher OCR cost (20.57 vs 8.61 s on development) is the price paid for that one extra recovered credential.
This is the policy already wired into `configs/final.yaml` under `mode_verification.extra`
(see `outputs/mode_lever_check/lever_comparison.md`).

Timing: `none` read 516 pages fresh and reused 1,301 reads seeded from the v1 development / validation cache for
unchanged uploads (`cache_seed.json`); later policies timed only their new reads (`timing.json`). Recovery seconds
come from each recovery read's own trace entry.
