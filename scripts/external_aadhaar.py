"""Out-of-distribution check: score third-party synthetic Aadhaar cards with the frozen model.

    python scripts/external_aadhaar.py --download            # fetch + verify the Mendeley zip once
    python scripts/external_aadhaar.py                        # score it with outputs/final_run

Data: "Custom-Generated Synthetic Aadhar Card Dataset for Robust Identity Authentication Research",
S. B. Javeriya and A. Makandar, Mendeley Data V1 (2024), doi:10.17632/wk6n8fhx3c.1, CC BY 4.0.
1,000 JPEGs: 105 app-generated fake cards (95 with both sides, 10 with one) x 5 image transformations. The card details
are fictitious, but the face photos appear to be photographs of real people, so the images are never
committed: they stay in the git-ignored external_data/ folder, and this script writes only file names,
labels, routes and aggregate counts (no OCR text, evidence spans or images).

Nothing is refitted or re-tuned. The script loads outputs/final_run/frozen_model.joblib (verified
against the SHA-256 recorded at freeze) and the frozen gate set, and runs the same staged pipeline
without the budget controller. The cards were never seen during development, calibration or
selection, so this measures how the prototype behaves on documents it was not designed around.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402
from scipy.stats import beta  # noqa: E402

from pipeline import ContentStore, run  # noqa: E402
from settings import CRITICAL  # noqa: E402

URL = ("https://data.mendeley.com/public-files/datasets/wk6n8fhx3c/files/"
       "82705509-d955-41d0-be5e-a03e180f5079/file_downloaded")
SHA256 = "72db4a9c9938e2fdf83c84c7eb6682b61eec9e86d7f5f8af43c975bba47d4deb"
DATA = ROOT/"external_data"/"mendeley_synthetic_aadhaar"
CITATION = ("Javeriya, S. B. and Makandar, A. (2024). Custom-Generated Synthetic Aadhar Card Dataset for "
            "Robust Identity Authentication Research. Mendeley Data, V1. doi:10.17632/wk6n8fhx3c.1 (CC BY 4.0)")
# Upload slot -> the class a correct automatic decision must give.
CONDITIONS = {"identity_check": "Proof of Identity", "residence_check": "Proof of Address", "general": None}
IDENTITY_FAMILY = {"Proof of Identity", "Proof of Address"}
# Generic printed labels on the card (no personal data), counted to explain evidence misses.
LABELS = {"DOB": r"\bdob\b", "Government of India": r"government\s+of\s+ind",
          "Unique Identification Authority": r"unique\s+identification", "uidai.gov.in": r"uidai",
          "Address": r"\baddress\b", "Male/Female": r"\b(?:male|female)\b",
          "Aadhaar (Latin script)": r"aadhaa?r|adhar\b", "date of birth": r"date of birth"}
NAME = re.compile(r"^(\d+)(front|backside)_(.+)\.jpg$", re.I)


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def download():
    DATA.mkdir(parents=True, exist_ok=True)
    archive = DATA/"aadhaar.zip"
    if not archive.exists() or sha256(archive) != SHA256:
        print("Downloading 58.6 MB from Mendeley Data ...", flush=True)
        urllib.request.urlretrieve(URL, archive)
    if sha256(archive) != SHA256:
        raise SystemExit("Checksum mismatch: the download is not the published file.")
    target = (DATA/"images").resolve()
    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            if not (target/member).resolve().is_relative_to(target):
                raise SystemExit(f"Unsafe path in archive: {member}")
        z.extractall(target)
    print("Verified and extracted to", target)


def rows_for(images, context):
    records = []
    for path in images:
        card, side, transform = NAME.match(path.name).groups()
        digest = sha256(path)
        records.append(dict(document_id=path.stem, original_object_id=path.stem, checksum=digest,
                            duplicate_group_id=digest, near_duplicate_group_id=f"card-{card}",
                            template_family_id=f"card-{card}", true_class=CONDITIONS[context] or "Proof of Identity",
                            format="jpg", number_of_pages=1, scan_status="image_only", upload_context=context,
                            degradation_type=transform, split="external", path=str(path),
                            size_bytes=path.stat().st_size, card=int(card),
                            side="front" if side == "front" else "back", transform=transform))
    return pd.DataFrame(records)


def upper(k, n, alpha=.05):
    """One-sided Clopper-Pearson upper bound."""
    return 1. if k >= n else float(beta.ppf(1-alpha, k+1, n-k))


def lower(k, n, alpha=.05):
    return 0. if k <= 0 else float(beta.ppf(alpha, k, n-k+1))


def outcome(row, expected):
    if row.predicted_class == "REVIEW":
        return "review"
    if expected is None:
        return "accepted_identity_family" if row.predicted_class in IDENTITY_FAMILY else "accepted_wrong"
    return "accepted_correct" if row.predicted_class == expected else "accepted_wrong"


def summarize(frame, expected, rate):
    n, cards = len(frame), frame.card.nunique()
    out = frame.outcome.value_counts().to_dict()
    good = out.get("accepted_correct", 0) + out.get("accepted_identity_family", 0)
    wrong = frame[frame.outcome == "accepted_wrong"]
    wrong_cards = wrong.card.nunique()
    non_critical = int((~wrong.predicted_class.isin(CRITICAL)).sum())
    return dict(
        images=n, cards=cards, accepted_correct=good, reviews=out.get("review", 0), accepted_wrong=len(wrong),
        accepted_wrong_as_non_critical=non_critical,
        auto_accept_correct_rate=good/n, auto_accept_correct_lower95=lower(good, n),
        wrong_accept_rate=len(wrong)/n, wrong_accept_upper95=upper(len(wrong), n),
        # The 1,000 images are 10 variants of 100 cards, so the honest sample size for a safety bound is 100.
        cards_with_any_wrong_accept=wrong_cards, card_level_wrong_upper95=upper(wrong_cards, cards),
        review_reasons=frame[frame.predicted_class == "REVIEW"].review_reason.value_counts().to_dict(),
        routes=frame.route.value_counts().to_dict(), last_stage=frame.last_stage.value_counts().to_dict(),
        wrong_predictions=wrong.predicted_class.value_counts().to_dict(),
        candidate_classes=frame.candidate_class.value_counts().to_dict(),
        critical_alerts=pd.Series([a for v in frame.alerts for a in json.loads(v)]).value_counts().to_dict(),
        cpu_seconds_per_image=float(frame.cpu_seconds.mean()),
        inr_per_1000_images_prototype=float(frame.cpu_seconds.mean()*rate/3600*1000))


def breakdown(frame):
    table = (frame.assign(ok=frame.outcome.isin(["accepted_correct", "accepted_identity_family"]),
                          wrong=frame.outcome == "accepted_wrong", review=frame.outcome == "review")
             .groupby(["side", "transform"])[["ok", "review", "wrong"]].sum().astype(int))
    return table.reset_index()


def report(summary, frames, out):
    lines = ["# Out-of-distribution check: third-party synthetic Aadhaar cards", "",
             f"Data: {CITATION}. {summary['images']:,} JPEGs from {summary['cards']} fake cards (front and/or back) "
             "x 5 transformations (blur, contrast, hue/saturation, scale up, scale down). "
             "Images are not redistributed.", "",
             f"Model: frozen `outputs/final_run` (model SHA-256 `{summary['model_sha256'][:12]}...` verified), "
             f"gate set {summary['candidate']}, deep OCR {'on' if summary['deep_enabled'] else 'off'}, "
             "no budget controller. Nothing was refitted or re-tuned.", "",
             "| Upload slot | Correct automatic decisions | Sent to review | Wrong automatic decisions | "
             "Wrong-accept 95% upper bound (cards) | CPU s / image |", "|---|---|---|---|---|---|"]
    for ctx, s in summary["conditions"].items():
        lines.append(f"| `{ctx}` | {s['accepted_correct']} of {s['images']} ({s['auto_accept_correct_rate']:.1%}) | "
                     f"{s['reviews']} | {s['accepted_wrong']} ({s['accepted_wrong_as_non_critical']} as a non-critical class) | "
                     f"{s['card_level_wrong_upper95']:.1%} (n={s['cards']}) | {s['cpu_seconds_per_image']:.2f} |")
    lines += ["", "`general` counts either Proof of Identity or Proof of Address as correct: the taxonomy separates "
              "them by the upload slot's purpose, and an Aadhaar card serves both.", "",
              "## Review reasons", ""]
    for ctx, s in summary["conditions"].items():
        reasons = ", ".join(f"{k or 'none'} {v}" for k, v in s["review_reasons"].items()) or "none"
        lines.append(f"- `{ctx}`: {reasons}")
    lines += ["", "## What the model guessed before the gates referred it", "",
              "| Upload slot | Top class (count) | Critical screens that fired (count) |", "|---|---|---|"]
    fmt = lambda d: ", ".join(f"{k} {v}" for k, v in d.items())
    for ctx, s in summary["conditions"].items():
        lines.append(f"| `{ctx}` | {fmt(s['candidate_classes'])} | {fmt(s['critical_alerts'])} |")
    lines += ["", "## Printed card labels found by OCR (share of images)", "",
              "| Label | Front | Back | Covered by the frozen evidence rules? |", "|---|---|---|---|"]
    covered = {"Aadhaar (Latin script)", "date of birth"}
    for label, share in summary["label_presence"].items():
        lines.append(f"| {label} | {share['front']:.0%} | {share['back']:.0%} | {'yes' if label in covered else 'no'} |")
    lines += ["", "## By side and transformation (`identity_check` slot)", "",
              "| Side | Transformation | Correct | Review | Wrong |", "|---|---|---|---|---|"]
    for r in breakdown(frames["identity_check"]).itertuples(index=False):
        lines.append(f"| {r.side} | {r.transform} | {r.ok} | {r.review} | {r.wrong} |")
    (out/"summary.md").write_text("\n".join(lines)+"\n", encoding="utf-8")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--download", action="store_true", help="download and verify the dataset, then exit")
    p.add_argument("--run", type=Path, default=ROOT/"outputs"/"final_run")
    p.add_argument("--images", type=Path, default=DATA/"images"/"new_generated_aadharcard_images")
    p.add_argument("--output", type=Path, default=ROOT/"outputs"/"external_aadhaar")
    p.add_argument("--limit", type=int, default=0, help="score only the first N images (smoke test)")
    a = p.parse_args()
    if a.download:
        return download()
    images = sorted(a.images.glob("*.jpg"), key=lambda q: (int(NAME.match(q.name).group(1)), q.name))
    if not images:
        raise SystemExit(f"No images in {a.images}. Run with --download first.")
    images = images[:a.limit] if a.limit else images
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    artifact = a.run/"frozen_model.joblib"
    if sha256(artifact) != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    model = joblib.load(artifact)
    cfg, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    a.output.mkdir(parents=True, exist_ok=True)
    store, frames, conditions = ContentStore(), {}, {}
    for ctx, expected in CONDITIONS.items():
        print(f"Scoring {len(images)} images in the {ctx} slot ...", flush=True)
        rows = rows_for(images, ctx)
        scored = run(rows, model, candidate, cfg, store=store, deep_enabled=deep)
        scored = scored.merge(rows[["document_id", "card", "side", "transform"]], on="document_id")
        scored["outcome"] = [outcome(r, expected) for r in scored.itertuples(index=False)]
        frames[ctx] = scored
        conditions[ctx] = summarize(scored, expected, cfg["rates"]["cpu"])
        s = conditions[ctx]
        print(f"  correct {s['accepted_correct']} · review {s['reviews']} · wrong {s['accepted_wrong']}", flush=True)
    # Label presence from cached OCR text (best text per image); the text itself is never written out.
    presence = {k: {"front": 0, "back": 0} for k in LABELS}
    sides = {"front": 0, "back": 0}
    for path in images:
        texts = [v[0] for key, v in store.values.items() if key[0] == sha256(path) and len(key) == 4]
        text = " ".join(texts)
        side = "front" if "front" in path.name else "back"
        sides[side] += 1
        for label, pattern in LABELS.items():
            presence[label][side] += bool(re.search(pattern, text, re.I))
    presence = {k: {s: v[s]/max(sides[s], 1) for s in v} for k, v in presence.items()}
    keep = ["document_id", "card", "side", "transform", "upload_context", "predicted_class", "candidate_class",
            "outcome", "review_reason", "alerts", "route", "last_stage", "calibrated_confidence", "fast_pages", "deep_pages",
            "mock_calls", "cpu_seconds"]
    pd.concat(frames.values())[keep].to_csv(a.output/"predictions.csv", index=False)
    breakdown(frames["identity_check"]).to_csv(a.output/"breakdown_identity_slot.csv", index=False)
    summary = dict(dataset=CITATION, archive_sha256=SHA256, images=len(images),
                   cards=int(frames["identity_check"].card.nunique()), model_sha256=frozen["model_sha256"],
                   frozen_config=(a.run.resolve()/"frozen_config.json").relative_to(ROOT).as_posix()
                   if a.run.resolve().is_relative_to(ROOT) else "frozen_config.json",
                   candidate=candidate, deep_enabled=deep,
                   controller="none (unpaced)", conditions=conditions, label_presence=presence)
    (a.output/"summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    report(summary, frames, a.output)
    print((a.output/"summary.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
