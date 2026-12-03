"""Synthetic test split: regression and negative controls for the opt-in identity profiles.

    python scripts/identity_controls.py --run outputs/post_review_run         --freeze-record outputs/review_aadhaar/frozen_profile_2_rev2.json --output outputs/review_aadhaar/rev2/synthetic_test

Scores the frozen run's untouched *test* documents three times, unpaced (no budget controller), on the
current code: frozen model, id-profile-1 and id-profile-2 (each a separate run with its own OCR cache,
so each profile's OCR seconds are its own).

* Regression: every test document in its own upload slot. Metrics, wrong automatic decisions,
  changed decisions against the frozen model, and OCR seconds.
* Negative controls: every test document that is not Proof of Identity / Proof of Address, placed in
  the identity_check and the residence_check slot. A correct outcome is its own class or a referral;
  an automatic Proof of Identity / Proof of Address is a wrong accept caused by the slot.

The test split is scored only through an explicit freeze record (`--freeze-record`, enforced by
scripts/freeze_record.py): the run's model and policy configuration, code, OCR assets and the run's
manifest.csv must match the record, and every scored document must match its manifest checksum. The
summary records the identity of the documents actually scored. Writes outputs/review_aadhaar/
synthetic_<split>/ (or --output) and refuses to overwrite an existing summary.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"scripts"))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import external_aadhaar as ea  # noqa: E402
import freeze_record as fr  # noqa: E402
from evaluate import metrics  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

IDENTITY = {"Proof of Identity", "Proof of Address"}
SLOTS = ("identity_check", "residence_check")


def wrong(r):
    return int(((r.predicted_class != "REVIEW") & (r.predicted_class != r.true_class)).sum())


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, default=ROOT/"outputs"/"final_run")
    p.add_argument("--split", default="test", choices=("val", "test"))
    p.add_argument("--output", type=Path)
    p.add_argument("--freeze-record", type=Path, help="required for the test split")
    a = p.parse_args()
    out = a.output or ROOT/"outputs"/"review_aadhaar"/f"synthetic_{a.split}"
    if (out/"summary.json").exists():
        raise SystemExit(f"{out} already holds results; choose another --output.")
    m = pd.read_csv(a.run/"manifest.csv").fillna({"upload_context": "general"})
    rows = m[m.split == a.split].reset_index(drop=True)
    rows["path"] = [str(a.run/q) for q in rows.path]
    if not all(Path(q).exists() for q in rows.path):
        raise SystemExit(f"Generated documents missing under {a.run/'dataset'}; re-run run_experiment.py.")
    # The freeze record is checked before any model is loaded or any document scored.
    record, evaluated = None, dict(documents=len(rows), documents_sha256=fr.digest(zip(rows.document_id, rows.checksum)))
    if a.split == "test" or a.freeze_record is not None:
        record, evaluated = fr.verify(a.freeze_record, a.run, documents=rows)
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    if ea.sha256(a.run/"frozen_model.joblib") != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    base = joblib.load(a.run/"frozen_model.joblib")
    cfg0, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    neg = rows[~rows.true_class.isin(IDENTITY)]
    controls = pd.concat([neg.assign(upload_context=s) for s in SLOTS], ignore_index=True)
    out.mkdir(parents=True, exist_ok=True)
    summary, regression = dict(split=a.split, documents=len(rows), negative_documents=len(neg),
                               negative_slot_uploads=len(controls), frozen_profile_2=record,
                               evaluated_data=evaluated,
                               note="unpaced; mock adjudicator decisions count, its charges are hypothetical"), {}
    for name, module in ea.PROFILES.items():
        model, cfg = (base, cfg0) if module is None else (module.apply(base), module.config(cfg0))
        store = ContentStore()
        print(f"{name}: regression on {len(rows)} documents ...", flush=True)
        r = run(rows, model, candidate, cfg, store=store, deep_enabled=deep)
        print(f"{name}: negative controls on {len(controls)} slot uploads ...", flush=True)
        c = run(controls, model, candidate, cfg, store=store, deep_enabled=deep)
        s = metrics(r)[0]
        slot_mask = r.upload_context.isin(SLOTS)
        summary[name] = dict(
            regression=dict(macro_f1=s["macro_f1"], min_critical_recall=s["min_critical_recall"],
                            critical_recall=s["critical_recall"], reviews=int(s["reviews"]),
                            wrong_accepts=wrong(r), ocr_seconds=float((r.fast_seconds + r.deep_seconds).sum()),
                            slot_upload_ocr_seconds=float((r.fast_seconds + r.deep_seconds)[slot_mask].sum()),
                            recovery_pages=int(r.recovery_pages.sum())),
            negative_controls=dict(
                uploads=len(c), accepted_own_class=int((c.predicted_class == c.true_class).sum()),
                referrals=int((c.predicted_class == "REVIEW").sum()),
                wrong_accepted_as_identity=int(c.predicted_class.isin(IDENTITY).sum()),
                wrong_accepted_other=int(((c.predicted_class != "REVIEW") & (c.predicted_class != c.true_class)
                                          & ~c.predicted_class.isin(IDENTITY)).sum()),
                review_reasons=c.loc[c.predicted_class == "REVIEW", "review_reason"].value_counts().to_dict(),
                ocr_seconds=float((c.fast_seconds + c.deep_seconds).sum()),
                recovery_pages=int(c.recovery_pages.sum())))
        regression[name] = r
        cols = ["original_object_id", "true_class", "format", "upload_context", "predicted_class", "review_reason",
                "route", "fast_pages", "deep_pages", "recovery_pages", "fast_seconds", "deep_seconds"]
        r[cols].to_csv(out/f"regression_{name}.csv", index=False)
        c[cols].to_csv(out/f"negative_controls_{name}.csv", index=False)
    key = ["original_object_id", "upload_context"]
    for name in ("id-profile-1", "id-profile-2"):
        both = regression["frozen"][key+["predicted_class"]].merge(regression[name][key+["predicted_class"]],
                                                                   on=key, suffixes=("_frozen", "_profile"))
        summary[name]["regression"]["changed_vs_frozen"] = int((both.predicted_class_frozen
                                                                != both.predicted_class_profile).sum())
    (out/"summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    lines = [f"# Identity profiles on the synthetic {a.split} split (unpaced, current code)", "",
             "| | Frozen model | id-profile-1 | id-profile-2 |", "|---|---|---|---|"]
    get = lambda part, k, f="{}": " | ".join(f.format(summary[n][part][k]) for n in ea.PROFILES)
    lines += [f"| Macro-F1 | {get('regression', 'macro_f1', '{:.4f}')} |",
              f"| Lowest critical recall | {get('regression', 'min_critical_recall', '{:.4f}')} |",
              f"| Reviews ({len(rows)} documents) | {get('regression', 'reviews')} |",
              f"| Wrong automatic decisions | {get('regression', 'wrong_accepts')} |",
              f"| OCR seconds, all documents | {get('regression', 'ocr_seconds', '{:.1f}')} |",
              f"| Recovery OCR pages | {get('regression', 'recovery_pages')} |",
              f"| Negative controls: {len(neg)} non-identity documents x 2 slots | | | |",
              f"| - accepted as their own class | {get('negative_controls', 'accepted_own_class')} |",
              f"| - referred | {get('negative_controls', 'referrals')} |",
              f"| - wrongly accepted as Proof of Identity / Address | {get('negative_controls', 'wrong_accepted_as_identity')} |",
              f"| - wrongly accepted as another class | {get('negative_controls', 'wrong_accepted_other')} |",
              f"| - OCR seconds | {get('negative_controls', 'ocr_seconds', '{:.1f}')} |",
              f"| - recovery OCR pages | {get('negative_controls', 'recovery_pages')} |"]
    (out/"summary.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
