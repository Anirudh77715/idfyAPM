# Routing fixes, frozen policy and fresh evaluation: commands and results

Revision tested: **source digest `549876b7da042885eea08ab5d19fe90c0cdf8afed221b3b891f6b80420a233be`** (39 files:
every `*.py`, `scripts/*.py`, `tests/*.py`, `configs/*.yaml`, `requirements.txt`, `assets/*`; line endings
normalised; `revision.py`). Git HEAD `bd65c9d` with 61 uncommitted paths at the start of the run
(`outputs/routing_fix_run/commands.txt`): the revision is **not committed or published**. Windows 11, Python 3.12.10,
`..\.venv\Scripts\python.exe`, run from `apm_part2`. All times UTC, 2026-12-03. Nothing below overwrote an earlier
output folder.

## 1. Routing bugs (before / after through the real router)

```powershell
& '..\.venv\Scripts\python.exe' scripts/routing_bug_checks.py --label before            # earlier code, digest c3bb9254…
& '..\.venv\Scripts\python.exe' scripts/routing_bug_checks.py --label after --compare before
```

Result: 7 of 17 rows met the post-fix expectation before, **17 of 17 after** (same frozen model `cd274f2c…` and
gates). [before_after.md](../routing_bug_checks/after/before_after.md), [after/summary.md](../routing_bug_checks/after/summary.md),
per-row OCR reads, page-check record and admissions in [after/decisions.csv](../routing_bug_checks/after/decisions.csv).

| Bug | Before | After |
|---|---|---|
| Mixed PDF (native p1, p3; image-only contract p2) | Bank Statement 99.86%, 0 OCR pages, ₹0.000316 | REVIEW `mixed_primary_documents`; page check read p2 (fast, 1 page, admitted, 266 chars), page primaries Bank Statement p1 / Legal Contract p2 / Bank Statement p3; ₹0.001698 |
| Same, page-check read refused by the controller | Bank Statement 99.86% | REVIEW `budget_page_check`; record `selected [2], outcome refused` |
| Controls: all-native conflict / blank separator / supporting schedule | REVIEW / Bank Statement / Legal Contract | unchanged decisions; blank and schedule pages now read (1 fast page each) and found consistent |
| Hidden / veryHidden sheet holding a contract; visible sheet "File received for processing." | Legal Contract 99.91% (both) | REVIEW `unverified_mock_evidence` (both), `hidden_parts = 1`; visible-only control REVIEW; genuine visible contract Legal Contract 99.90% |
| Identical plain-text bytes as .txt and .pdf | .txt first: both Bank Statement; .pdf first: both REVIEW `unsupported_format` | Bank Statement in both orders, `content_type = text`, one extraction per checksum (`s3_reads` 1 then 0), separate decision rows per original |
| Identical credential bytes in identity / residence slots, both orders | correct | unchanged: Proof of Identity / Proof of Address by slot in both orders |

Regression tests through `pipeline.run` with real OCR: `RoutingBugRegressionTests` (8 tests, including the page-check
bound with logged unverified pages, hidden slides, and duplicate order with a .csv copy).

## 2. Recovery-study split repair

```powershell
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py check-split --study v1     # exit 1: overlap found
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py build --study v2           # aborts on any overlap
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py check-split --study v2     # exit 0
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py compare --study v2 --run outputs/pre_freeze_model --splits dev,val --policies none,deep1,deep3_sharp
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py freeze --study v2 --policy deep1 --extra-policy deep3_sharp --run outputs/pre_freeze_model
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py holdout --study v2
& '..\.venv\Scripts\python.exe' scripts/recovery_study.py report --study v2
```

- v1 (`outputs/recovery_study`, kept unchanged): [split_check_v1.json](../recovery_study_v2/split_check_v1.json) finds one
  group spanning splits (linked by checksum, normalized text and skeleton): holdout cover notes 5 and 6 = **16 exposed
  holdout uploads**.
- v2 (`outputs/recovery_study_v2`): grouped by checksum, normalized text, digit/credential-name skeleton, template
  family and derivative group; cover notes 3-6 rewritten. [split_check_v2.json](../recovery_study_v2/split_check_v2.json):
  no overlap. Automated check: `SplitIntegrityTests` (fails on any overlap; detects the v1 exposure).
- Dev / val (v2): deep1 168 → 184 / 90 → 93, deep3_sharp 184 / 94, 0 harmed, 0 wrong credential accepts.
  [selection.md](../recovery_study_v2/compare_sequential/selection.md). Frozen: deep1 standard, deep3_sharp extra mode
  ([policy_freeze.json](../recovery_study_v2/policy_freeze.json)).
- Holdout, scored once: Proof of Identity 36 → **43/48**, Proof of Address 36 → **42/48** (stress mix: 2 of 8 media
  blur the values), helped 13, harmed 0, **0 wrong credential accepts** in 64 unsafe (16 new cover notes) and 36
  other-class uploads. 16 of 196 holdout uploads are new; the other 180 were scored once in v1, so this holdout is
  not untouched. [report.md](../recovery_study_v2/holdout/report.md).

## 3. Policy freeze and the clean run

```powershell
& '..\.venv\Scripts\python.exe' scripts/mode_lever_check.py --run outputs/pre_freeze_model --output outputs/mode_lever_check
& '..\.venv\Scripts\python.exe' -m unittest discover -s tests -v
& '..\.venv\Scripts\python.exe' run_experiment.py --config configs/final.yaml --bench-workers 1,4 --bench-timeout 125 --output outputs/routing_fix_run
```

- Extra-mode lever chosen on dev / val only ([lever_comparison.md](../mode_lever_check/lever_comparison.md)):
  threshold-only and recovery-only sets changed 0 decisions; adding a deep re-read before referral improved 4 / 0
  (dev) and 2 / 0 (val), reviews 9 → 5 and 7 → 5, 0 wrong accepts.
- Unit tests: **79 of 79**, none skipped, digest `549876b7…` ([unit_tests.txt](unit_tests.txt)).
- Run: **329 s**, throughput measured fresh, model `706f03ed…` (= `outputs/pre_freeze_model`), gates
  [0.88, 0.8, 0.66, 0.7, 0.2], deep on. "Quality checks failed: none" ([experiment.log](experiment.log)).

## 4. Verifiers on the new run

```powershell
& '..\.venv\Scripts\python.exe' revision.py --check outputs/routing_fix_run
& '..\.venv\Scripts\python.exe' scripts/check_run.py outputs/final_run outputs/routing_fix_run
& '..\.venv\Scripts\python.exe' scripts/verify_projection.py outputs/routing_fix_run
& '..\.venv\Scripts\python.exe' scripts/credential_probe.py --run outputs/routing_fix_run --out-root outputs/routing_fix_checks --label credential_probe --compare after
```

| Check | Result |
|---|---|
| `revision.py --check` | **MATCH** ([revision_check.txt](revision_check.txt)) |
| `check_run.py` | **PASS** ([check_run_routing_fix_run.txt](check_run_routing_fix_run.txt)) |
| `verify_projection.py` | 14 of 14 scenarios reprice exactly (max difference ₹0.00), 5,000,000 originals each ([verify_projection_routing_fix_run.txt](verify_projection_routing_fix_run.txt)) |
| Credential probe | 0 wrong credential accepts in 90 negative decisions; 48 of 48 positives; none newly wrong ([summary](credential_probe/summary.json)) |

Benchmark replay (360 test uploads, already inspected in earlier rounds, so a regression replay, not a fresh
estimate): Macro-F1 0.9914 / 0.9915 (balanced / projected mix), lowest critical recall Proof of Address 0.917 /
0.903, coverage 98.33%, 6 referrals, baseline ₹40,401 for 5M (max authorization ₹87,757), label "meets prototype
criteria". [summary.md](../routing_fix_run/summary.md), [scenario_eligibility.csv](../routing_fix_run/scenario_eligibility.csv).

## 5. Fresh grouped all-15-class test set (scored once)

```powershell
& '..\.venv\Scripts\python.exe' scripts/fresh_test.py build --output outputs/fresh_test                       # 01:07, before the run
& '..\.venv\Scripts\python.exe' scripts/fresh_test.py score --run outputs/routing_fix_run --output outputs/fresh_test
```

Built before the final freeze from layout families 12-14 and seed 20261205; overlap check against every earlier
dataset passed ([overlap_check.json](../fresh_test/overlap_check.json)). Scored 01:28 with the frozen run after its
digest, freeze hash and model hash were verified ([fresh_test_score.log](fresh_test_score.log)).

**360 uploads of 315 distinct files**: 21 distinct documents per class plus 3 byte copies, except Proof of Identity
and Proof of Address (24 files each, 6 of them the same credential uploaded in the other identity slot; 42 distinct
across the two).

| Target | Fresh result (baseline, referrals are misses) | |
|---|---|---|
| Macro-F1 ≥ 0.85 | 0.9841 | met |
| Recall ≥ 0.90, six critical classes | Legal Contract 23/24, Proof of Identity 22/24, Proof of Address 22/24, Property & Collateral 23/24, Constitution & Board 24/24, Audited Financials 24/24 (lowest 0.917; 95% lower bound 0.730) | met as balanced point estimates; **projected-mix weighting: Proof of Identity 0.857, missed** |
| Baseline cost < ₹1,00,000 for 5M | ₹46,887 (largest authorization in any paced scenario ₹98,960) | met |
| Human review | 11 of 360 (3.06%); 194,777 of 5M projected | reported |

Every miss is a referral (accepted accuracy 100%, 0 wrong automatic decisions): 3 Credit Card Application and 1
Legal Contract `critical_conflict` (image scans), 2 credentials in the general slot `missing_identity_address_purpose`
(by design), 2 `credential_not_evidenced` (degraded PNG / TIFF scans), 1 Property & Collateral
`production_lease_timeout` (its basic-stage seconds exceeded the controller's per-object grant), 1 encrypted PDF, 1
multi-document email bundle. The prototype's own label for the fresh baseline is therefore **"diagnosis only"**.
[summary.md](../fresh_test/evaluation/summary.md), [predictions](../fresh_test/evaluation/final/predictions.csv),
[ledger](../fresh_test/evaluation/final/cost_ledger.csv), [per_class_counts.csv](../fresh_test/evaluation/per_class_counts.csv).

## 6. Independent audit (own metric code, own rate card, own apportionment)

```powershell
& '..\.venv\Scripts\python.exe' scripts/independent_audit.py --run outputs/routing_fix_run --output outputs/routing_fix_checks/audit_benchmark
& '..\.venv\Scripts\python.exe' scripts/independent_audit.py --run outputs/routing_fix_run --evaluation outputs/fresh_test/evaluation --output outputs/routing_fix_checks/audit_fresh
```

Both **PASS**: recounted metrics equal the reported ones; every ledger row reprices at ₹32/CPU-h, ₹0.033/1,000 GETs,
₹22 / ₹88 per M tokens, ₹80/T4-h; strata re-apportioned with exact fractions reconcile; every scenario's routes sum
to exactly 5,000,000 and totals reprice with ₹0.0000 difference. [audit_fresh/audit.md](audit_fresh/audit.md),
[audit_benchmark/audit.md](audit_benchmark/audit.md).

Money, kept apart (fresh baseline, 360 uploads): local time 35.8 CPU-s; rate-card equivalent ₹0.3289 (₹0.000914 per
upload); actual cash ₹0; simulated API ₹0.0096 (mock adjudicator tokens priced at LLM rates, hypothetical).
Benchmark replay: 32.8 CPU-s, ₹0.3019, ₹0, ₹0.0048.

## 7. Budget controller in both directions

```powershell
& '..\.venv\Scripts\python.exe' scripts/controller_demo.py --run outputs/routing_fix_run --output outputs/routing_fix_checks/controller_benchmark
& '..\.venv\Scripts\python.exe' scripts/controller_demo.py --run outputs/routing_fix_run --evaluation outputs/fresh_test/evaluation --output outputs/routing_fix_checks/controller_fresh
```

Same 360 fresh uploads, same order, one content store, same ₹99,000 cap; reference = unpaced normal mode.

| Condition | Modes | More / less verification | Refusals / lease timeouts | Decisions improved / worsened | Min critical recall | 5M ₹ (unpaced, same parameters) | Max authorized | Cap | Recall |
|---|---|---|---|---|---|---|---|---|---|
| under budget | extra 357, normal 3 | 6 / 0 (+9 deep pages, 1.26 OCR s, ₹0.0112) | 0 / 1 | 1 / 1 | 0.917 | 32,289 (29,693) | 63,810 | held | met |
| baseline | extra 356, normal 4 | 6 / 0 (same documents) | 0 / 1 | 1 / 1 | 0.917 | 46,887 (44,785) | 87,723 | held | met |
| scan-heavy | extra 344, normal 9, lean 7 | 6 / 1 | 1 / 3 | 1 / 4 | 0.833 | 65,537 (63,227) | 93,774 | held | **failed** |
| scan-heavy on slow instances | lean 325, normal 25, extra 10 | 4 / 62 | 64 / 74 | 0 / 135 | 0.417 | 94,562 (179,060) | 98,925 | held | **failed** |

Loosening: the improved document is an image-only Audited Financial Statements JPEG that normal mode referred
(`unverified_mock_evidence`); extra mode's deep re-read before referral accepted it correctly. Four others got deep
re-reads or sharpened recovery reads and stayed referred. The worsened document got no extra read: a Property &
Collateral TIFF hit `production_lease_timeout`. Tightening: under scan-heavy traffic on slow instances the controller
moved to lean mode, refused 64 optional reads and timed out 74 objects to hold ₹98,925 against an unpaced ₹179,060.
**Cap held but recall failed** (fresh): scan_heavy_paced (0.833), slower_throughput_paced (0.500), worst_paced
(0.833), scan_heavy_slow_paced (0.417); benchmark: slower_throughput_paced, worst_paced, scan_heavy_slow_paced. The
critical-class safeguards are unchanged: `budget.py` was not edited in this round (critical rescue reserve, hard
₹99,000 authorization), and in all nine ledgers of both test sets there are **0 wrong automatic decisions**; every
stress miss is a referral. [controller_fresh/controller_demo.md](controller_fresh/controller_demo.md),
[controller_benchmark/controller_demo.md](controller_benchmark/controller_demo.md).
