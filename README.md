# Classifying 5M bank documents on ₹1,00,000

[![CI](https://github.com/Anirudh77715/idfyAPM/actions/workflows/ci.yml/badge.svg)](https://github.com/Anirudh77715/idfyAPM/actions/workflows/ci.yml)
[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Anirudh77715/idfyAPM/blob/v1.0-submission/colab_demo.ipynb)

## Assignment and approach

The task is to sort 5,000,000 uploaded bank documents into 15 types for under ₹1,00,000, with high recall on six critical classes. Each document goes through a cheap path (native text, then fast OCR and a calibrated classifier) and is escalated to deeper OCR, a simulated LLM or human review only when a stage cannot accept it safely. A budget controller keeps the spend under a ₹99,000 cap.

## Deliverables

Release [`v1.0-submission`](https://github.com/Anirudh77715/idfyAPM/releases/tag/v1.0-submission):

1. [Pipeline design PDF](https://github.com/Anirudh77715/idfyAPM/releases/download/v1.0-submission/APM_Part1_Pipeline_Design_and_Unit_Economics.pdf) (six-page illustrated research note on routing, budget control and unit economics)
2. [Runnable prototype ZIP](https://github.com/Anirudh77715/idfyAPM/releases/download/v1.0-submission/APM_Part2_Prototype_549876b7da04.zip): source, tests, configs, OCR assets, the notebook and all saved evidence, including the fresh test documents
3. [Two-page approach PDF](https://github.com/Anirudh77715/idfyAPM/releases/download/v1.0-submission/APM_Part3_Approach.pdf)

SHA-256 checksums are listed on the release page. [SUBMISSION.md](SUBMISSION.md) is the checklist.

## Results

The frozen policy was evaluated on 360 fresh synthetic uploads across 15 classes (315 distinct files, three new layouts). Referrals count as misses. The production-mix column reweights these same predictions by expected file format and scan share. [Saved predictions and evaluation](outputs/fresh_test/evaluation/summary.md)

| Measure | Balanced fresh test | Estimated production mix |
|---|---:|---:|
| Macro-F1 (target ≥ 0.85) | **0.9841** | **0.9773** |
| Proof of Identity recall (target ≥ 0.90) | 22/24 = 0.917 | **0.857 · below target** |
| Proof of Address recall (target ≥ 0.90) | 22/24 = 0.917 | 0.936 |
| Automatic coverage | 349/360 = 96.9% | 96.1% |
| Sent to review | 11 uploads | 194,777 of 5M |

All 349 automatic labels were correct on this sample. The generator reuses class-specific wording, and 23 of 24 uploads in each identity/address class had the matching submission slot. Real-bank recall remains unmeasured.

### Cost at five million uploads

| Basis | Projected processing cost | Projected referrals |
|---|---:|---:|
| Part 1 design assumptions with T4 OCR | ₹78,797 | 50,000 |
| Earlier benchmark replay with CPU OCR | ₹40,401 | 74,671 |
| Fresh test with CPU OCR | **₹46,887** | **194,777** |

The small test cost ₹0.000914 per upload at the supplied rates (₹0 cash). The production estimate is ₹0.00938 per upload after scaling for page size, workload mix and fixed costs. If human completion also falls under the ₹1,00,000 contract, the remaining budget allows about **₹0.27 per referral**. [Fresh cost ledger](outputs/fresh_test/evaluation/final/cost_ledger.csv) · [Production projection](outputs/fresh_test/evaluation/projections.csv)

## Run locally

Tested on Windows 11 with Python 3.12.10, CPU only, using the code at tag `v1.0-submission` or the unpacked ZIP:

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe revision.py --check outputs/routing_fix_run
.venv\Scripts\python.exe -m unittest discover -s tests
.venv\Scripts\python.exe run_experiment.py --config configs/final.yaml --bench-workers 1,4 --bench-timeout 125 --output outputs/my_run
.venv\Scripts\python.exe scripts/check_run.py outputs/final_run outputs/my_run
.venv\Scripts\python.exe scripts/verify_projection.py outputs/my_run
```

On macOS or Linux, use `.venv/bin/python` instead. The experiment command reruns the earlier benchmark (329 s in the recorded run). To verify the fresh headline, recount its saved predictions and reprice the ledger with the command below. It stopped with out-of-memory errors when only about 1.3 GB of memory was free. Accuracy reproduces from the seeds; rupee figures shift with machine speed.

```powershell
.venv\Scripts\python.exe scripts/independent_audit.py --run outputs/routing_fix_run --evaluation outputs/fresh_test/evaluation --output outputs/my_audit
```

## Limitations

- **Simulated LLM.** The LLM stage is simulated: its cost is priced from the rate card and no real API is called.
- **Sample size.** At 22/24, the per-class 95% recall interval spans 0.730–0.990. A bank pilot needs independent documents from multiple sources.
