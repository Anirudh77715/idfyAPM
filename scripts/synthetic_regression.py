"""Does the opt-in identity profile change anything on the synthetic benchmark?

    python scripts/synthetic_regression.py --split val
    python scripts/synthetic_regression.py --split test

Historical results (outputs/external_aadhaar_fix/synthetic_*) were written by the frozen copy of this
script (outputs/external_aadhaar_fix/frozen_code/). This version writes to
outputs/review_aadhaar/synthetic_regression_<split>/ by default and refuses any folder that already
holds a summary, so a rerun can never overwrite saved evidence.

Scores one split of the frozen run's own documents twice, both unpaced (no budget controller): with
the frozen model, and with id_profile applied. Writes metrics for both, every changed decision, and
the extra OCR time the profile adds to identity/address-slot uploads. Needs the generated dataset in
outputs/final_run/dataset (re-create it with run_experiment.py if it is missing).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import id_profile  # noqa: E402
from evaluate import metrics  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

KEYS = ("macro_f1", "min_critical_recall", "coverage", "reviews", "accepted_accuracy", "seconds")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", choices=("val", "test"), required=True)
    p.add_argument("--run", type=Path, default=ROOT/"outputs"/"final_run")
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    out = a.output or ROOT/"outputs"/"review_aadhaar"/f"synthetic_regression_{a.split}"
    if (out/"summary.json").exists() or (out/"changed_decisions.csv").exists():
        raise SystemExit(f"{out} already holds results; choose another --output (saved runs are never overwritten).")
    out.mkdir(parents=True, exist_ok=True)
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    m = pd.read_csv(a.run/"manifest.csv").fillna({"upload_context": "general"})
    rows = m[m.split == a.split].reset_index(drop=True)
    rows["path"] = [str(a.run/p) for p in rows.path]
    if not all(Path(p).exists() for p in rows.path):
        raise SystemExit(f"Generated documents missing under {a.run/'dataset'}; re-run run_experiment.py.")
    base = joblib.load(a.run/"frozen_model.joblib")
    cfg, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    store = ContentStore()
    print(f"Scoring {len(rows)} {a.split} documents with the frozen model ...", flush=True)
    before = run(rows, base, candidate, cfg, store=store, deep_enabled=deep)
    print("... and with the identity profile", flush=True)
    after = run(rows, id_profile.apply(base), candidate, id_profile.config(cfg), store=store, deep_enabled=deep)
    sb, sa = metrics(before)[0], metrics(after)[0]
    cols = ["original_object_id", "true_class", "format", "upload_context", "predicted_class", "review_reason", "route"]
    both = before[cols].merge(after[cols], on=cols[:4], suffixes=("_frozen", "_profile"))
    changed = both[(both.predicted_class_frozen != both.predicted_class_profile) |
                   (both.review_reason_frozen != both.review_reason_profile)]
    changed.to_csv(out/"changed_decisions.csv", index=False)
    slot_images = (before.upload_context.isin(id_profile.SLOT_UPLOADS) & before.format.isin(["jpg", "png", "tiff", "pdf"]))
    ocr = lambda r, mask=slot_images: float((r.fast_seconds + r.deep_seconds)[mask].sum())
    every = pd.Series(True, index=before.index)
    wrong = lambda r: int(((r.predicted_class != "REVIEW") & (r.predicted_class != r.true_class)).sum())
    summary = dict(split=a.split, documents=len(rows), profile=id_profile.describe(),
                   frozen={k: sb[k] for k in KEYS} | {"critical_recall": sb["critical_recall"], "wrong_accepts": wrong(before)},
                   profile_run={k: sa[k] for k in KEYS} | {"critical_recall": sa["critical_recall"], "wrong_accepts": wrong(after)},
                   changed_decisions=len(changed),
                   slot_upload_ocr_seconds=dict(frozen=ocr(before), profile=ocr(after),
                                                documents=int(slot_images.sum())),
                   all_ocr_seconds=dict(frozen=ocr(before, every), profile=ocr(after, every)))
    (out/"summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    lines = [f"# Identity profile on the synthetic {a.split} split ({len(rows)} documents, unpaced)", "",
             "| | Frozen model | With identity profile |", "|---|---|---|",
             f"| Macro-F1 | {sb['macro_f1']:.4f} | {sa['macro_f1']:.4f} |",
             f"| Lowest critical recall | {sb['min_critical_recall']:.4f} | {sa['min_critical_recall']:.4f} |",
             f"| Automatic coverage | {sb['coverage']:.2%} | {sa['coverage']:.2%} |",
             f"| Wrong automatic decisions | {wrong(before)} | {wrong(after)} |",
             f"| OCR seconds on identity/address-slot uploads ({int(slot_images.sum())} docs) | "
             f"{ocr(before):.1f} | {ocr(after):.1f} |",
             f"| OCR seconds, all {len(rows)} documents | {ocr(before, every):.1f} | {ocr(after, every):.1f} |", "",
             f"Changed decisions: {len(changed)} (listed in `changed_decisions.csv`)."]
    (out/"summary.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
