"""Freeze id-profile-2 before it sees any held-out card or synthetic test document.

    python scripts/freeze_profile_2.py --run outputs/post_review_run --tuning outputs/review_aadhaar/tuning_rev2 \
        --record outputs/review_aadhaar/frozen_profile_2_rev2.json

The record binds everything that can change a decision or its scoring:

* the base run: SHA-256 of its frozen_model.joblib and of its frozen_config.json (gate set, policy
  configuration, rates), plus the selected gate set itself;
* code: every module on the decision path and the evaluation scripts;
* OCR assets: both Tesseract language files, the tesserocr and Tesseract versions;
* data: an image manifest (file name, SHA-256, card, side, transform, split for all 1,000 card images)
  and the grouped card split (card_split.csv, seed);
* the recipe chosen on tuning data and the tuning evidence files.

The hashes come from scripts/freeze_record.binding(); scripts/external_aadhaar.py and
scripts/identity_controls.py take the record explicitly (`--freeze-record`) and refuse to score unless
freeze_record.verify() finds every recorded hash unchanged. An existing record is never replaced: a
changed policy gets a new record.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT/"scripts"))

import pandas as pd  # noqa: E402
import tesserocr  # noqa: E402

import external_aadhaar as ea  # noqa: E402
import freeze_record as fr  # noqa: E402
import id_recovery  # noqa: E402

CODE = ["id_recovery.py", "id_profile.py", "extract.py", "pipeline.py", "model.py", "evaluate.py", "settings.py",
        "scripts/external_aadhaar.py", "scripts/identity_controls.py", "scripts/tune_recovery.py",
        "scripts/freeze_record.py"]
ASSETS = ["assets/eng.traineddata", "assets/hin.traineddata"]
SPLIT = "outputs/external_aadhaar_fix/card_split.csv"


def image_manifest(path):
    images = sorted(ea.DATA.joinpath("images", "new_generated_aadharcard_images").glob("*.jpg"))
    if len(images) != 1000:
        raise SystemExit(f"Expected 1,000 card images, found {len(images)}; run external_aadhaar.py --download.")
    split = ea.card_split(int(ea.NAME.match(q.name).group(1)) for q in images)
    rows = []
    for q in images:
        card, side, transform = ea.NAME.match(q.name).groups()
        rows.append(dict(file=q.name, sha256=ea.sha256(q), card=int(card),
                         side="front" if side == "front" else "back", transform=transform, split=split[int(card)]))
    pd.DataFrame(rows).to_csv(path, index=False)
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True, help="run whose frozen model and policy the profile uses")
    p.add_argument("--tuning", type=Path, required=True, help="folder with tuning_recipes.csv / tuning_selection.json")
    p.add_argument("--record", type=Path, required=True)
    a = p.parse_args()
    if a.record.exists():
        raise SystemExit(f"{a.record} already exists; a frozen record is never replaced.")
    selection = json.loads((a.tuning/"tuning_selection.json").read_text(encoding="utf-8"))
    if selection["chosen"] != id_recovery.RECOVER:
        raise SystemExit(f"id_recovery.RECOVER is {id_recovery.RECOVER!r} but tuning chose {selection['chosen']!r}.")
    manifest = image_manifest(a.record.parent/(a.record.stem + "_image_manifest.csv"))
    rel = lambda q: Path(q).resolve().relative_to(ROOT).as_posix()
    files = CODE + ASSETS + [SPLIT, rel(a.tuning/"tuning_selection.json"), rel(a.tuning/"tuning_recipes.csv")]
    record = dict(version=id_recovery.VERSION, frozen_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                  recover=id_recovery.RECOVER, profile=id_recovery.describe(),
                  ocr_engine=dict(tesserocr=tesserocr.__version__, tesseract=tesserocr.tesseract_version().split()[1]),
                  card_split_seed=ea.SPLIT_SEED, developed_on=selection["data"],
                  **fr.binding(a.run, files, rel(manifest)),
                  note="Hashes are of the files as stored on this machine (CRLF/LF as checked out).")
    a.record.parent.mkdir(parents=True, exist_ok=True)
    a.record.write_text(json.dumps(record, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k != "profile"}, indent=2, default=str))


if __name__ == "__main__":
    main()
