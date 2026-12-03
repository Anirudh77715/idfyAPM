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

These results come from a fresh, grouped test set covering all 15 classes, scored once ([summary](outputs/fresh_test/evaluation/summary.md)). Referrals to review count as misses.

| Measure | Result |
|---|---|
| Test size | 360 uploads (315 distinct files) |
| Macro-F1 (target ≥ 0.85) | **0.9841** |
| Lowest critical-class recall (target ≥ 0.90) | **0.917**: Proof of Identity and Proof of Address, each 22/24 |
| Automatic coverage | 96.9% (0 wrong automatic decisions) |
| Referred to review | 11 of 360 |
| Measured cost per upload (rate-card equivalent) | ₹0.000914 |
| Projected cost for 5M (target < ₹1,00,000) | **₹46,887** |

Reweighted to the projected production mix, Proof of Identity recall is **0.857, below the 0.90 target**. The run is therefore labelled "diagnosis only".

The earlier benchmark replay is a separate result ([`outputs/routing_fix_run`](outputs/routing_fix_run/summary.md)): Macro-F1 0.9914, lowest critical recall 0.917, ₹40,401 projected.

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

On macOS or Linux, use `.venv/bin/python` instead. The full run took 329 s here. It stopped with out-of-memory errors when only about 1.3 GB of memory was free. Accuracy reproduces from the seeds; rupee figures shift with machine speed.

## Limitations

- **Synthetic data.** All documents are generated, so recall on real bank uploads is unmeasured.
- **Simulated LLM.** The LLM stage is simulated: its cost is priced from the rate card and no real API is called.
- **Recall shortfall.** Under the projected production mix, Proof of Identity recall falls to 0.857, short of the 0.90 target.
