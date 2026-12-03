"""Choose id-profile-2's recovery recipe on development data only.

    python scripts/tune_recovery.py --run outputs/post_review_run --output outputs/review_aadhaar/tuning_rev2

Uses the tuning half of the Aadhaar card split (never the held-out cards) in the identity slot, and the
synthetic *validation* split's non-identity documents placed in the identity and address slots as
negative controls (never the test split). Every recipe runs on top of id-profile-1 with one shared OCR
cache, so the id-profile-1 reads are paid once and each recipe adds only its own recovery reads.

Selection rule, fixed before the grid ran: most correct identity-slot decisions on tuning cards, with
no wrong automatic decision on the tuning cards and no non-identity document accepted as Proof of
Identity / Proof of Address in the negative controls; ties go to the fewer recovery OCR seconds.
Writes tuning_recipes.csv, tuning_predictions.csv (per image / document, no OCR text) and
tuning_selection.json to --output, and refuses a folder that already holds a selection.
"""
from __future__ import annotations

import argparse
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"scripts"))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import external_aadhaar as ea  # noqa: E402
import id_profile  # noqa: E402
import id_recovery  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

GRID = ["unsharp:1.5:200:2", "unsharp:2.0:250:2", "unsharp:3.0:300:2", "unsharp:4.0:400:2",
        "unsharp:2.0:250:1", "unsharp:3.0:200:1"]
OUT = ROOT/"outputs"/"review_aadhaar"
IDENTITY = {"Proof of Identity", "Proof of Address"}


def negatives(run_dir, split):
    m = pd.read_csv(run_dir/"manifest.csv").fillna({"upload_context": "general"})
    rows = m[(m.split == split) & ~m.true_class.isin(IDENTITY)].reset_index(drop=True)
    rows["path"] = [str(run_dir/p) for p in rows.path]
    return pd.concat([rows.assign(upload_context=slot) for slot in id_profile.SLOT_UPLOADS], ignore_index=True)


def main():
    global OUT
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, default=ROOT/"outputs"/"final_run", help="base run (frozen model + policy)")
    p.add_argument("--output", type=Path, default=OUT)
    a = p.parse_args()
    OUT = a.output
    if (OUT/"tuning_selection.json").exists():
        raise SystemExit(f"{OUT} already holds a tuning selection; choose another --output.")
    run_dir = a.run
    frozen = json.loads((run_dir/"frozen_config.json").read_text(encoding="utf-8"))
    base = joblib.load(run_dir/"frozen_model.joblib")
    cfg0, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    images = sorted(ea.DATA.joinpath("images", "new_generated_aadharcard_images").glob("*.jpg"))
    split = ea.card_split(int(ea.NAME.match(q.name).group(1)) for q in images)
    tuning = [q for q in images if split[int(ea.NAME.match(q.name).group(1))] == "tuning"]
    cards = ea.rows_for(tuning, "identity_check")
    neg = negatives(run_dir, "val")
    model = id_recovery.apply(base)
    store, records, saved = ContentStore(), [], []

    def score(name, cfg):
        c = run(cards, model, candidate, cfg, store=store, deep_enabled=deep)
        c = c.merge(cards[["document_id", "side", "transform"]], on="document_id")
        n = run(neg, model, candidate, cfg, store=store, deep_enabled=deep)
        wrong_id = n[n.predicted_class.isin(IDENTITY)]
        blurred_back = c[(c["side"] == "back") & (c["transform"] == "blurred")]
        rec = dict(recipe=name,
                   cards_correct=int((c.predicted_class == "Proof of Identity").sum()),
                   cards_review=int((c.predicted_class == "REVIEW").sum()),
                   cards_wrong=int(((c.predicted_class != "REVIEW") & (c.predicted_class != "Proof of Identity")).sum()),
                   blurred_backs_correct=int((blurred_back.predicted_class == "Proof of Identity").sum()),
                   blurred_backs=len(blurred_back), card_images=len(c),
                   cards_recovery_pages=int(c.recovery_pages.sum()), cards_deep_seconds=float(c.deep_seconds.sum()),
                   negatives=len(n), negatives_accepted_as_identity=len(wrong_id),
                   negatives_wrong_other=int(((n.predicted_class != "REVIEW") & (n.predicted_class != n.true_class)
                                               & ~n.predicted_class.isin(IDENTITY)).sum()),
                   negatives_review=int((n.predicted_class == "REVIEW").sum()),
                   negatives_recovery_pages=int(n.recovery_pages.sum()),
                   negatives_deep_seconds=float(n.deep_seconds.sum()))
        print(rec, flush=True)
        records.append(rec)
        keep = ["predicted_class", "review_reason", "recovery_pages", "deep_pages", "deep_seconds"]
        saved.append(c[["document_id", "side", "transform", *keep]].assign(recipe=name, kind="tuning_card",
                                                                           upload_context="identity_check"))
        saved.append(n[["original_object_id", "upload_context", "true_class", *keep]]
                     .rename(columns={"original_object_id": "document_id"}).assign(recipe=name, kind="val_negative"))

    score("id-profile-1 (no recovery)", id_profile.config(cfg0))
    for recipe in GRID:
        cfg = id_profile.config(cfg0)
        cfg["ocr_profile"] = dict(copy.deepcopy(cfg["ocr_profile"]),
                                  recover_by_slot={s: recipe for s in id_profile.SLOT_UPLOADS})
        score(recipe, cfg)
    table = pd.DataFrame(records)
    ref = table.iloc[0]
    # Seconds a recipe adds = its deep seconds minus id-profile-1's (cached reads are not re-billed).
    table["recovery_seconds"] = (table.cards_deep_seconds + table.negatives_deep_seconds
                                 - ref.cards_deep_seconds - ref.negatives_deep_seconds)
    OUT.mkdir(parents=True, exist_ok=True)
    table.to_csv(OUT/"tuning_recipes.csv", index=False)
    pd.concat(saved, ignore_index=True).to_csv(OUT/"tuning_predictions.csv", index=False)
    ok = table.iloc[1:][(table.cards_wrong == 0) & (table.negatives_accepted_as_identity == 0)]
    chosen = ok.sort_values(["cards_correct", "recovery_seconds"], ascending=[False, True]).iloc[0] if len(ok) else None
    selection = dict(rule=__doc__.split("Selection rule, fixed before the grid ran: ")[1].split("\nWrites")[0],
                     data=dict(cards="tuning half of the card split, identity_check slot",
                               card_images=int(len(cards)), negatives="synthetic val split, non-identity classes, "
                               "identity_check and residence_check slots", negative_documents=int(len(neg))),
                     chosen=None if chosen is None else chosen.recipe,
                     chosen_row=None if chosen is None else {k: (v.item() if hasattr(v, "item") else v)
                                                             for k, v in chosen.items()})
    (OUT/"tuning_selection.json").write_text(json.dumps(selection, indent=2), encoding="utf-8")
    print(table.to_string())
    print("chosen:", selection["chosen"])


if __name__ == "__main__":
    main()
