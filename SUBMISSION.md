# Submission: classify 5M bank documents on ₹1,00,000

Three deliverables, as the assignment asks, published as the assets of release [`v1.0-submission`](https://github.com/Anirudh77715/idfyAPM/releases/tag/v1.0-submission) (SHA-256 checksums on the release page).

| # | Deliverable | File | Status |
|---|---|---|---|
| 1 | Pipeline design (flowchart, accept-vs-spend rule per stage, threshold reasoning) | [docs/APM_Part1_Pipeline_Design_and_Unit_Economics.pdf](docs/APM_Part1_Pipeline_Design_and_Unit_Economics.pdf) (6 pages, SHA-256 `95430986…f66c`) | Illustrated edition of the approved design |
| 2 | Working prototype: runnable code, measured accuracy and cost per document | This folder at source digest `549876b7da04…`; submission run [outputs/routing_fix_run/](outputs/routing_fix_run/summary.md); fresh test set scored once [outputs/fresh_test/evaluation/](outputs/fresh_test/evaluation/summary.md); notebook [colab_demo.ipynb](colab_demo.ipynb) | Runs and verified locally; published at tag `v1.0-submission`, which the notebook's hosted mode checks out and verifies |
| 3 | Two-page approach document | [docs/APM_Part3_Approach_final.pdf](docs/APM_Part3_Approach_final.pdf) (A4, exactly 2 pages) | Final for this run: names `outputs/routing_fix_run` and reports the fresh-set result |

## Checklist

- [x] **Part 1 PDF**: six-page illustrated edition. The standalone release asset contains the current design note.
- [x] **Prototype at one revision, with its matching results**:
  - [x] the run records the revision it came from (`summary.json → reproduction.source_digest`, also in
    [commands.txt](outputs/routing_fix_run/commands.txt)); [revision_check.txt](outputs/routing_fix_checks/revision_check.txt): MATCH;
  - [x] tests: 79 of 79, none skipped ([log](outputs/routing_fix_checks/unit_tests.txt));
    from the published repository or release ZIP, 78 pass and the split-integrity test on the saved study manifests
    skips, because those manifests (Windows paths) are not published; its result is kept in
    [split_check_v2.json](outputs/recovery_study_v2/split_check_v2.json);
  - [x] `check_run.py` PASS ([output](outputs/routing_fix_checks/check_run_routing_fix_run.txt)); `verify_projection.py`
    14 of 14 at ₹0.00 ([output](outputs/routing_fix_checks/verify_projection_routing_fix_run.txt)); independent audit PASS
    on the benchmark replay and the fresh set ([audit](outputs/routing_fix_checks/audit_fresh/audit.md));
  - [x] routing bug probes 17 / 17 after, 7 / 17 before ([before/after](outputs/routing_bug_checks/after/before_after.md));
    credential probe 0 / 90 wrong accepts, 48 / 48 positives ([summary](outputs/routing_fix_checks/credential_probe/summary.json));
  - [x] recovery-study split repaired and checked ([v2 report](outputs/recovery_study_v2/holdout/report.md));
  - [x] fresh grouped all-15-class test set built before the run and scored once ([summary](outputs/fresh_test/evaluation/summary.md));
  - [x] notebook: both modes verify the source digest of `outputs/routing_fix_run` before running; hosted mode
    checks out tag `v1.0-submission`;
  - [x] **published**: committed, pushed and tagged `v1.0-submission`; the three deliverables are release assets.
- [x] **Approach PDF**: `docs/APM_Part3_Approach_final.pdf` rendered with `scripts/render_pdf.py --pages 2`: exactly 2 pages, both checked visually.

## Results (synthetic data; referrals count as misses)

| Target | Fresh test set (360 uploads, 315 distinct files) | Benchmark replay (`routing_fix_run`) |
|---|---|---|
| Macro-F1 ≥ 0.85 | 0.9841 balanced / 0.9773 projected mix | 0.9914 / 0.9915 projected mix |
| Recall ≥ 0.90, each critical class | lowest 0.917 (Proof of Identity, Proof of Address 22/24); projected-mix Proof of Identity **0.857**; individual 95% lower bound 0.730, simultaneous lower bound 0.661 | lowest 0.917 / 0.903 |
| < ₹1,00,000 for 5M | ₹46,887 at baseline; largest authorization ₹98,960 | ₹40,401; largest ₹98,993 |
| Human review | 11 of 360 (3.1%); 194,777 of 5M | 6 of 360; 74,671 of 5M |
| Label | diagnosis only (projected-mix Proof of Identity) | meets prototype criteria |

Money, kept apart (fresh test pipeline): local time 35.8 CPU-s; rate-card equivalent ₹0.3289 (₹0.000914 per upload)
at the assignment rates. Actual cash was ₹0 and the simulated API charge was ₹0.0096. The fresh 5M projection is ₹0.00938 per original. Completing the projected review queue within ₹1,00,000 allows about ₹0.27 per referral.

**Unresolved.** Projected-mix Proof of Identity recall on fresh data (0.857). Degraded credential scans whose blur
covers the values stay in review (recovery-study holdout 43/48 and 42/48). Paced stress scenarios hold the cap by
referring and miss recall. Certified recall needs labelled bank data (at least 53 independent examples per class with zero misses for the simultaneous six-class recall bound, or 73 per class with one miss each). The
page check reads at most 2 unread raster pages (4 in extra mode); later pages are logged as unverified but do not
block acceptance. Hidden text inside DOCX files is not filtered. Aadhaar id-profile-2 stays opt-in; its external
validation is open. The real LLM, human review price and real scan mix are untested.

## Reproduce (Windows, from this folder; Python 3.12)

```powershell
& '..\.venv\Scripts\python.exe' revision.py --check outputs/routing_fix_run
& '..\.venv\Scripts\python.exe' -m unittest discover -s tests -v
& '..\.venv\Scripts\python.exe' run_experiment.py --config configs/final.yaml --bench-workers 1,4 --bench-timeout 125 --output outputs/my_run
& '..\.venv\Scripts\python.exe' scripts/check_run.py outputs/final_run outputs/my_run
& '..\.venv\Scripts\python.exe' scripts/verify_projection.py outputs/my_run
```

The README’s **Run locally** section gives the benchmark rerun and fresh-results audit commands. Accuracy reproduces from the seeds; rupee
figures move with machine speed. All commands of this round and their outputs:
[commands_and_results.md](outputs/routing_fix_checks/commands_and_results.md).

## Deliverables package

Built by `deliverables/build_deliverables.py --run outputs/routing_fix_run --out <new folder>`, which refuses a checkout
whose source digest differs from the run's. Release [`v1.0-submission`](https://github.com/Anirudh77715/idfyAPM/releases/tag/v1.0-submission) carries:

- `APM_Part1_Pipeline_Design_and_Unit_Economics.pdf`: the current illustrated design note. The prototype ZIP also includes this edition.
- `APM_Part2_Prototype_549876b7da04.zip`: source, tests, configs, OCR assets with their licence, notebook, README / SUBMISSION /
  IMPLEMENTATION, the submission run, the fresh test set with its documents, every check of this round and the earlier
  evidence it cites; `PACKAGE_MANIFEST.json` inside lists the SHA-256 of every file.
- `APM_Part3_Approach.pdf`: the two-page approach document for this run.

Left out: regenerable benchmark datasets, OCR cache pickles, draft PDFs and HTML sources, the company brief and every
third-party Aadhaar image.
