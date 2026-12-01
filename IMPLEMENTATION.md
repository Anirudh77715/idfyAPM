# Part 1 → Part 2 implementation matrix

Status key: **Implemented** = runs on real files in the prototype. **Simulated** = decision logic runs, but the resource is mocked or modelled. **Production** = recommendation only, not exercised here.

| Part 1 design requirement | Prototype component | Status | Evidence in a run folder |
|---|---|---|---|
| Free manifest; group by trusted full-content checksum + length; keep every original key and context | `build_manifest.py` (`inventory`, `dedup_stats`); `corpus.build_dataset` | Implemented (checksums computed locally; S3 gives them free) | `inventory.csv`, `manifest.csv`, `summary.json → dataset.inventory` |
| Extract once per checksum group, decide once per original | `pipeline.ContentStore` keyed by (digest, length); one output row per original | Implemented | `cost_ledger.csv` (`s3_reads` = 1 per group), `duplicate_role_decisions.csv`, quality check `duplicates_reuse_extraction` |
| True-format dispatch, native text first | `extract.native` (magic bytes for PDF/images/OOXML; EML, TXT, CSV) | Implemented | `routing_decisions.csv → stages` |
| Detect missing / unreliable text; 80-alnum usability screen | `pipeline.text_quality` + validated `quality` floor in each candidate | Implemented (threshold chosen on validation, not copied) | `validation_candidates.csv` |
| Multi-page: first + last, then page 2 / midpoint / penultimate if blank, generic or inconsistent | `pipeline.boundaries`, `pipeline.interior`, capped by `max_fast_pages` | Implemented | `routing_decisions.csv → page_trace` (page + reason per OCR read), check `multipage_sampling_beyond_page_1` |
| Fast OCR on selected pages (T4 in Part 1) | `extract.ocr` — Tesseract 5 on CPU over rasterised pixels | Implemented on CPU; T4 not used | `page_trace`, `throughput_benchmark.json` |
| Targeted OCR: rerender, deskew/rotate, contrast, ≤ 3 extra pages | `extract.ocr(deep=True)`: 1.8× render, autocontrast, rotation chosen by OCR confidence; ≤ `max_deep_pages` | Implemented; enabled only because it restored more validation errors than it caused | `validation_candidates.csv → restored/harmed` |
| Local classifier + bank evidence rules | `model.Model`: word + char TF-IDF, 15-class logistic regression, regex evidence with precedence rules | Implemented | `final/predictions.csv → evidence` |
| Calibrated gates | Temperature scaling (multiclass) on calibration families; ECE/Brier on validation | Implemented | `calibration.json`, `calibration_bins.csv`, `calibration.png` |
| Independent high-sensitivity screen per critical class; no early exit with competing alert | Six one-vs-rest heads with Platt mapping; `competing()` blocks acceptance | Implemented | `alerts` column; unit test `test_confident_ordinary_label_cannot_exit_with_critical_alert` |
| Bounded LLM adjudication with span verification; LLM confidence never trusted | `Model._mock`: page-indexed redacted spans, ≤ 1,200/32 (lean 1,000/24) tokens, one call, local span check, separate Platt gate | **Simulated** (deterministic local mock; token charges hypothetical) | `stages` (`verified`), `simulated_api_cost` kept apart from `incremental_cost` |
| Abstention with explicit reasons | `review_reason` (encrypted, bundle, missing slot, conflict, no evidence, below gate, unverified, budget, lease timeout) | Implemented | `final/review_reasons.csv` |
| Fit / calibrate / select / audit separation; template families never cross splits | Splits dev / cal / val / test by template family; policy frozen and hashed before the first test read | Implemented | `frozen_config.json`, `split_support.csv`, check `no_split_leakage` |
| Referrals count as misses in critical recall | `evaluate.metrics` (REVIEW is never correct) | Implemented | `final/per_class.csv`, unit test `test_referrals_count_as_misses` |
| Reforecast every 50,000 objects; lean / normal / extra; hard cap ₹99,000 | `budget.Controller` (100 checkpoints, forecast formula, mode switch, lean quotas, rescue reserve, authorization guard) | **Simulated** at production scale over the measured ledger; single-process | `checkpoints.csv`, `controller_effects.csv`, check `hard_cap_respected` |
| Distributed atomic leases, expiry, retries | — | Production | — |
| Unit economics at the rate card; 5M reconciliation | `budget.project` + `benchmark.measure` (production-size OCR/native/scoring time, parallel credit) | Projection (measured unit times, imported workload shares) | `projections.csv`, `projection_detail.csv`, `scenario_costs.png` |
| Release gate on labelled bank data | — | Production (synthetic benchmark only) | `summary.json → family_uncertainty`, recall intervals |
