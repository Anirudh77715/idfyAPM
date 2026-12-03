"""Reproduce the two re-verification bugs end to end, with hard negatives and legitimate credentials.

    python scripts/review_regressions.py --label before --run outputs/final_run
    python scripts/review_regressions.py --label after  --run outputs/post_review_run

1. Batch reliability: one batch of three uploads through the full router (pipeline.run): an image-only
   PDF saved with a .jpg name (passes native signature detection), a truncated JPEG scan, and a valid
   native document after them. Records whether the batch completed, and each object's decision.
2. Credential evidence: native one-page PDFs that mention credentials without being one (a KYC
   checklist, a cover letter, a contract quoting an Aadhaar number) and a legitimate credential page,
   each in the identity_check, residence_check and general slots (identical bytes in every slot).
   Scored with the run's frozen model and its frozen gate set, with and without id-profile-2.

Writes outputs/post_review_checks/<label>/ (results.csv, summary.json); never overwrites.
Only file names, decisions and reasons are written (no OCR text).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitz  # noqa: E402
import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import id_recovery  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

IDENTITY = {"Proof of Identity", "Proof of Address"}
SLOTS = ("identity_check", "residence_check", "general")
TEXTS = {
    # The reviewer's probe text, verbatim.
    "kyc_checklist": ("KYC upload checklist. Please attach a copy of your Aadhaar card or passport "
                      "as proof of identity. This page is an instruction sheet only."),
    "kyc_checklist_address": ("Documents required for account opening. Proof of address: attach a self-attested "
                              "copy of any one of the following: Aadhaar card, passport, voter ID or a utility bill "
                              "not older than three months showing your residential address."),
    "cover_letter": ("Dear Sir or Madam, please find enclosed a copy of my passport and my Aadhaar card for the "
                     "KYC verification of my home loan application. Kindly acknowledge receipt. Regards, Applicant"),
    "contract_mentions_aadhaar": ("Service agreement between Example Entity and Demo Trust. The consultant, holder of "
                                  "Aadhaar 1234 5678 9012, shall perform the obligations below in consideration of the "
                                  "fees. Governing law: India. Termination: thirty days written notice. Disputes go to "
                                  "arbitration. Each party shall indemnify the other."),
    "credential_passport": ("Passport. Issuing authority: Demonstration Registry. Document holder: Fictional Citizen. "
                            "Date of birth: 01/01/1990. Residential address: Illustration Lane, Sample District. "
                            "Validity: 2031. Issued to the named holder for presentation to an authorised verifier."),
}
LEGITIMATE = {"credential_passport"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def row(path, fmt, slot, i, true_class="UNKNOWN", scan="native"):
    digest = sha(path)
    return dict(path=str(path), format=fmt, upload_context=slot, true_class=true_class, checksum=digest,
                duplicate_group_id=digest, size_bytes=Path(path).stat().st_size, document_id=f"d{i}",
                original_object_id=f"o{i}", template_family_id="probe", scan_status=scan)


def native_pdf(path, text):
    with fitz.open() as doc:
        doc.new_page().insert_textbox(fitz.Rect(36, 36, 560, 760), text, fontsize=11)
        doc.save(path)


def batch_case(tmp, run_dir, model, candidate, cfg, deep):
    manifest = pd.read_csv(run_dir/"manifest.csv")
    src = manifest[(manifest.format == "pdf") & (manifest.scan_status == "image_only")
                   & (manifest.degradation_type != "encrypted")].iloc[0]
    crossed = tmp/"scan.jpg"
    crossed.write_bytes((run_dir/src.path).read_bytes())
    corrupt = tmp/"corrupt_scan.jpg"
    good_jpeg = next((run_dir/p for p, f in zip(manifest.path, manifest.format) if f == "jpg"), None)
    data = good_jpeg.read_bytes()
    corrupt.write_bytes(data[:max(200, len(data)//6)])     # valid JPEG header, truncated scan data
    valid = tmp/"valid_after.pdf"
    native_pdf(valid, TEXTS["credential_passport"])
    rows = pd.DataFrame([row(crossed, "jpg", "general", 0, src.true_class, "image_only"),
                         row(corrupt, "jpg", "general", 1, "UNKNOWN", "image_only"),
                         row(valid, "pdf", "identity_check", 2, "Proof of Identity")])
    try:
        out = run(rows, model, candidate, cfg, store=ContentStore(), deep_enabled=deep)
    except Exception as exc:   # the "before" behaviour: one bad upload stops the batch
        return dict(completed=False, error=f"{type(exc).__name__}: {exc}"[:300],
                    traceback=traceback.format_exc().splitlines()[-3:], decisions=[])
    keep = ["original_object_id", "format", "true_class", "predicted_class", "review_reason", "route",
            "fast_pages", "deep_pages", "cpu_seconds"]
    extra = [c for c in ("content_type", "content_source", "processing_error") if c in out]
    decisions = out[keep+extra].assign(case=["crossed_extension_image_pdf", "truncated_jpeg_scan",
                                             "valid_document_after_failures"]).to_dict("records")
    return dict(completed=True, error="", objects_in=len(rows), decisions_out=len(out), decisions=decisions)


def credential_case(tmp, model, candidate, cfg, deep, profile):
    rows, i = [], 0
    for name, text in TEXTS.items():
        path = tmp/f"{name}.pdf"
        native_pdf(path, text)
        for slot in SLOTS:
            rows.append(dict(row(path, "pdf", slot, i), case=name))
            i += 1
    frame = pd.DataFrame(rows)
    out = run(frame.drop(columns="case"), model, candidate, cfg, store=ContentStore(), deep_enabled=deep)
    out["case"] = frame.case.to_numpy()
    expected = {"identity_check": "Proof of Identity", "residence_check": "Proof of Address", "general": "REVIEW"}

    def verdict(r):
        if r.case in LEGITIMATE:
            return "correct" if r.predicted_class == expected[r.upload_context] else (
                "referred" if r.predicted_class == "REVIEW" else "wrong")
        if r.predicted_class in IDENTITY:
            return "wrong_accept_as_identity"
        return "referred" if r.predicted_class == "REVIEW" else "accepted_other_class"
    out["verdict"] = [verdict(r) for r in out.itertuples(index=False)]
    out["profile"] = profile
    return out[["profile", "case", "upload_context", "predicted_class", "candidate_class", "calibrated_confidence",
                "review_reason", "route", "verdict"]]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    out_dir = a.output or ROOT/"outputs"/"post_review_checks"/a.label
    if (out_dir/"summary.json").exists():
        raise SystemExit(f"{out_dir} already holds results; choose another --label or --output.")
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    if sha(a.run/"frozen_model.joblib") != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    base = joblib.load(a.run/"frozen_model.joblib")
    cfg, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        batch = batch_case(tmp, a.run, base, candidate, cfg, deep)
        results = pd.concat([credential_case(tmp, base, candidate, cfg, deep, "frozen"),
                             credential_case(tmp, id_recovery.apply(base), candidate, id_recovery.config(cfg),
                                             deep, "id-profile-2")], ignore_index=True)
    results.to_csv(out_dir/"credential_cases.csv", index=False)
    pd.DataFrame(batch["decisions"]).to_csv(out_dir/"batch_case.csv", index=False)
    summary = dict(label=a.label, run=a.run.as_posix(), model_sha256=frozen["model_sha256"], batch=batch,
                   credential_verdicts=results.groupby(["profile", "verdict"]).size().unstack(fill_value=0)
                   .to_dict(orient="index"),
                   hard_negative_wrong_accepts=int((results.verdict == "wrong_accept_as_identity").sum()),
                   legitimate_correct=int(((results.case.isin(LEGITIMATE)) & (results.verdict == "correct")).sum()),
                   legitimate_total=int(results.case.isin(LEGITIMATE).sum()))
    (out_dir/"summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k != "batch"}, indent=2, default=str))
    print("batch completed:", batch["completed"], batch["error"])
    print(results.to_string())


if __name__ == "__main__":
    main()
