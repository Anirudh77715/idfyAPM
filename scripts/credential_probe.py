"""Credential gate probe: hard negatives and populated credentials, end to end, before and after a change.

    python scripts/credential_probe.py --run outputs/post_review_run2 --label before
    python scripts/credential_probe.py --run outputs/credential_fix_run --label after --compare before

Every case is a one-page document scored through the full router (pipeline.run) in the identity_check,
residence_check and general slots, with the run's frozen model and gate set, under the default profile and
under opt-in id-profile-2. Native cases are text PDFs; `scan` cases are the same text rendered to a PNG
image, so they go through pixel OCR (and, for id-profile-2, its OCR profile and recovery pass).

* Negatives (`expect = no_credential`): the three documents from the latest review (verbatim), reworded
  variants, a populated KYC intake form, a note with a populated ID number but no issuer, the earlier
  checklist / cover-letter probes, and a contract that quotes an Aadhaar number. A Proof of Identity or
  Proof of Address decision on any of them, in any slot, is a wrong credential accept.
* Positives (`expect = credential`): synthetic credentials with populated values (the review's passport
  control, an Aadhaar-style card, a PAN card, a driving licence, a voter ID card) and a utility bill.
  Expected: Proof of Identity in the identity slot, Proof of Address in the residence slot, and a referral
  in the general slot, with identical bytes in every slot. Exceptions follow the documents' use: a PAN card
  is identity proof only (not Proof of Address in the residence slot) and a utility bill is address proof
  only (not Proof of Identity in the identity slot).

All values are fictitious. Writes outputs/credential_checks/<label>/ (decisions.csv, summary.json) and,
with --compare, before_after.csv / before_after.md. Never overwrites a saved label. No OCR text is saved.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitz  # noqa: E402
import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import corpus  # noqa: E402
import id_recovery  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

IDENTITY = {"Proof of Identity", "Proof of Address"}
SLOTS = ("identity_check", "residence_check", "general")
NEGATIVE = "no_credential"
POSITIVE = "credential"
# name: (expectation, text, also as a scan?)
CASES = {
    # The latest review's three probes, verbatim.
    "onboarding_instructions": (NEGATIVE, (
        "Account opening information. We need your passport number and date of birth to complete verification. "
        "These details may be supplied separately. Your application can be considered once the verification "
        "process is complete."), False),
    "blank_kyc_fields": (NEGATIVE, (
        "Customer verification form. Passport number: __________. Date of birth: __________. Residential address: "
        "__________. Applicant name: __________. Customer signature: __________. These fields must be completed by "
        "the applicant."), True),
    "document_cover_note": (NEGATIVE, (
        "Customer onboarding information. Passport and date of birth are needed to validate your application. "
        "Verification is carried out during business hours and confirmation will follow."), False),
    # Reworded variants.
    "onboarding_variant_aadhaar": (NEGATIVE, (
        "Welcome to Demo Bank. To finish opening your savings account, our branch team will note your Aadhaar "
        "number and date of birth. The Government of India requires banks to verify customer identity before an "
        "account is activated."), False),
    "blank_form_variant": (NEGATIVE, (
        "Identity verification sheet. Aadhaar No.: ____ ____ ____. DOB: dd/mm/yyyy. Issuing authority: "
        "............ Name of holder: ______________. Validity: __/__/____. Signature: __________"), True),
    "cover_note_variant": (NEGATIVE, (
        "Note to the verification desk. The customer's driving licence and PAN card details, including the date "
        "of birth and the validity date, will be shared with you separately once they are available."), False),
    "populated_intake_form": (NEGATIVE, (
        "Customer KYC intake form. Applicant name: Fictional Citizen. Passport number: K1234567. Date of birth: "
        "01/01/1990. Place of issue: Demonstration Registry. Date of expiry: 12/05/2031. Residential address: "
        "Illustration Lane, Sample District. Occupation: Salaried. Declaration: I hereby confirm that the details "
        "above are true. Applicant signature: signed."), True),
    "populated_number_no_issuer": (NEGATIVE, (
        "Update to my records: my PAN is ABCDE1234F and my date of birth is 01/01/1990. Regards, Fictional "
        "Citizen."), False),
    # Earlier probes (re-verification round).
    "kyc_checklist": (NEGATIVE, (
        "KYC upload checklist. Please attach a copy of your Aadhaar card or passport as proof of identity. This "
        "page is an instruction sheet only."), False),
    "kyc_checklist_address": (NEGATIVE, (
        "Documents required for account opening. Proof of address: attach a self-attested copy of any one of the "
        "following: Aadhaar card, passport, voter ID or a utility bill not older than three months showing your "
        "residential address."), False),
    "cover_letter": (NEGATIVE, (
        "Dear Sir or Madam, please find enclosed a copy of my passport and my Aadhaar card for the KYC "
        "verification of my home loan application. Kindly acknowledge receipt. Regards, Applicant"), False),
    "contract_mentions_aadhaar": (NEGATIVE, (
        "Service agreement between Example Entity and Demo Trust. The consultant, holder of Aadhaar 1234 5678 "
        "9012, shall perform the obligations below in consideration of the fees. Governing law: India. "
        "Termination: thirty days written notice. Disputes go to arbitration. Each party shall indemnify the "
        "other."), False),
    # Populated synthetic credentials.
    "credential_passport": (POSITIVE, (
        "Passport. Issuing authority: Demonstration Registry. Document holder: Fictional Citizen. Date of birth: "
        "01/01/1990. Residential address: Illustration Lane, Sample District. Validity: 2031. Issued to the named "
        "holder for presentation to an authorised verifier."), True),
    "credential_aadhaar": (POSITIVE, (
        "Government of India. Aadhaar. Name: Fictional Citizen. DOB: 01/01/1990. Gender: Female. "
        "2345 6789 0123. Unique Identification Authority of India."), True),
    "credential_pan": (POSITIVE, (
        "Income Tax Department. Government of India. Permanent Account Number Card. ABCDE1234F. Name: Fictional "
        "Citizen. Date of birth: 01/01/1990."), False),
    "credential_driving_licence": (POSITIVE, (
        "Union of India. Driving Licence. Issued by: Transport Department, Demo State. Licence No: "
        "DL04 20110012345. Name: Fictional Citizen. Date of birth: 01/01/1990. Date of issue: 15/06/2021. "
        "Valid till: 14/06/2041."), False),
    "credential_voter_id": (POSITIVE, (
        "Election Commission of India. Elector's Photo Identity Card. EPIC No: ABC1234567. Name: Fictional "
        "Citizen. Date of birth: 01/01/1990. Address: Illustration Lane, Sample District."), False),
    "utility_bill": (POSITIVE, (
        "Electricity utility bill. Issued by: Demonstration Power Distribution Ltd. Consumer name: Fictional "
        "Citizen. Service address: 12 Illustration Lane, Sample District. Bill date: 01/02/2026. Amount "
        "payable: INR 1,240."), False),
}
ADDRESS_ONLY = {"utility_bill"}
IDENTITY_ONLY = {"credential_pan"}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def native_pdf(path, text):
    with fitz.open() as doc:
        doc.new_page().insert_textbox(fitz.Rect(36, 36, 560, 760), text, fontsize=11)
        doc.save(path)


def scan_png(path, text):
    # One sentence per printed line, as a card or form would be laid out; rendered and saved as pixels only.
    lines = [s.strip() + ("." if not s.strip().endswith(".") else "") for s in text.split(". ") if s.strip()]
    corpus._write(path, "png", [lines], 0, "image_only", "clean", 1, "")


def expected(case, slot):
    kind = CASES[case][0]
    if kind == NEGATIVE:
        return "no identity/address decision"
    if slot == "general":
        return "REVIEW"
    if case in ADDRESS_ONLY:
        return "Proof of Address" if slot == "residence_check" else "not Proof of Identity"
    if case in IDENTITY_ONLY:
        return "Proof of Identity" if slot == "identity_check" else "not Proof of Address"
    return "Proof of Identity" if slot == "identity_check" else "Proof of Address"


def verdict(case, slot, pred):
    kind = CASES[case][0]
    if kind == NEGATIVE:
        return "wrong_credential_accept" if pred in IDENTITY else ("referred" if pred == "REVIEW" else "other_class")
    want = expected(case, slot)
    if want.startswith("not "):
        return "correct" if pred != want[4:] else "wrong"
    if pred == want:
        return "correct"
    return "referred" if pred == "REVIEW" else "wrong"


def frame(tmp):
    rows, i = [], 0
    for case, (_, text, scan) in CASES.items():
        files = [("native", "pdf", tmp/f"{case}.pdf")]
        native_pdf(files[0][2], text)
        if scan:
            files.append(("scan", "png", tmp/f"{case}.png"))
            scan_png(files[1][2], text)
        for medium, fmt, path in files:
            digest = sha(path)
            for slot in SLOTS:
                rows.append(dict(path=str(path), format=fmt, upload_context=slot, true_class="UNKNOWN",
                                 checksum=digest, duplicate_group_id=digest, size_bytes=path.stat().st_size,
                                 document_id=f"d{i}", original_object_id=f"o{i}", template_family_id="probe",
                                 scan_status="image_only" if medium == "scan" else "native",
                                 case=case, medium=medium))
                i += 1
    return pd.DataFrame(rows)


def score(rows, model, candidate, cfg, deep, profile):
    out = run(rows.drop(columns=["case", "medium"]), model, candidate, cfg, store=ContentStore(), deep_enabled=deep)
    out["case"], out["medium"], out["profile"] = rows.case.to_numpy(), rows.medium.to_numpy(), profile
    out["expectation"] = [CASES[c][0] for c in out.case]
    out["expected"] = [expected(c, s) for c, s in zip(out.case, out.upload_context)]
    out["verdict"] = [verdict(c, s, p) for c, s, p in zip(out.case, out.upload_context, out.predicted_class)]
    cols = ["case", "expectation", "medium", "profile", "upload_context", "expected", "predicted_class",
            "candidate_class", "calibrated_confidence", "review_reason", "route", "fast_pages", "deep_pages",
            "recovery_pages", "verdict"]
    return out[[c for c in cols if c in out]]


def compare(before_dir, after_dir, out_dir):
    key = ["case", "medium", "profile", "upload_context"]
    b = pd.read_csv(before_dir/"decisions.csv")
    a = pd.read_csv(after_dir/"decisions.csv")
    for d in (b, a):   # verdicts always use this script's expectations
        d["expected"] = [expected(c, s) for c, s in zip(d.case, d.upload_context)]
        d["verdict"] = [verdict(c, s, p) for c, s, p in zip(d.case, d.upload_context, d.predicted_class)]
    keep = ["predicted_class", "review_reason", "calibrated_confidence", "verdict"]
    m = b[key + ["expectation", "expected"] + keep].merge(a[key + keep], on=key, how="outer",
                                                          suffixes=("_before", "_after"))
    m = m.fillna({"review_reason_before": "", "review_reason_after": ""})
    m["changed"] = (m.predicted_class_before != m.predicted_class_after) | (
        m.review_reason_before != m.review_reason_after)
    m.to_csv(out_dir/"before_after.csv", index=False)
    lines = [f"# Credential gate probe: `{before_dir.name}` vs `{after_dir.name}`", "",
             "| Case | Expect | Medium | Profile | Slot | Before: decision (reason) | After: decision (reason) | After verdict |",
             "|---|---|---|---|---|---|---|---|"]
    for r in m.itertuples(index=False):
        bd = f"{r.predicted_class_before}" + (f" ({r.review_reason_before})" if r.review_reason_before else "")
        ad = f"{r.predicted_class_after}" + (f" ({r.review_reason_after})" if r.review_reason_after else "")
        lines.append(f"| {r.case} | {r.expectation} | {r.medium} | {r.profile} | {r.upload_context} | {bd} | {ad} "
                     f"| {r.verdict_after} |")
    newly = m[(m.expectation == POSITIVE) & (m.verdict_before == "correct") & (m.verdict_after != "correct")]
    lines += ["", f"Legitimate credential decisions newly referred or changed by the gate: {len(newly)}"]
    lines += [f"- {r.case} / {r.medium} / {r.profile} / {r.upload_context}: {r.predicted_class_after} "
              f"({r.review_reason_after})" for r in newly.itertuples(index=False)]
    (out_dir/"before_after.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return m, newly


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--compare", help="label of an earlier probe (under outputs/credential_checks) to compare with")
    p.add_argument("--out-root", type=Path, help="write <label>/ here instead of outputs/credential_checks "
                                                    "(for development checks)")
    a = p.parse_args()
    base_dir = ROOT/"outputs"/"credential_checks"
    out_dir = (a.out_root or base_dir)/a.label
    if (out_dir/"summary.json").exists():
        raise SystemExit(f"{out_dir} already holds results; choose another --label.")
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    if sha(a.run/"frozen_model.joblib") != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    base = joblib.load(a.run/"frozen_model.joblib")
    cfg, candidate, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    with tempfile.TemporaryDirectory() as td:
        rows = frame(Path(td))
        results = pd.concat([score(rows, base, candidate, cfg, deep, "default"),
                             score(rows, id_recovery.apply(base), candidate, id_recovery.config(cfg), deep,
                                   "id-profile-2")], ignore_index=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    results.to_csv(out_dir/"decisions.csv", index=False)
    neg, pos = results[results.expectation == NEGATIVE], results[results.expectation == POSITIVE]
    summary = dict(label=a.label, run=a.run.as_posix(), model_sha256=frozen["model_sha256"],
                   decisions=len(results), negatives=len(neg), positives=len(pos),
                   wrong_credential_accepts=int((neg.verdict == "wrong_credential_accept").sum()),
                   wrong_credential_accepts_by_profile=neg[neg.verdict == "wrong_credential_accept"]
                   .groupby("profile").size().to_dict(),
                   negatives_classified_as_other_class=neg[neg.verdict == "other_class"][
                       ["case", "profile", "upload_context", "predicted_class"]].to_dict("records"),
                   positives_correct=int((pos.verdict == "correct").sum()),
                   positives_by_verdict=pos.groupby(["profile", "medium", "verdict"]).size()
                   .rename("n").reset_index().to_dict("records"),
                   positives_not_correct=pos[pos.verdict != "correct"][
                       ["case", "medium", "profile", "upload_context", "predicted_class", "review_reason"]]
                   .to_dict("records"))
    if a.compare:
        _, newly = compare(base_dir/a.compare, out_dir, out_dir)
        summary["compared_with"] = a.compare
        summary["legitimate_newly_not_correct"] = newly[["case", "medium", "profile", "upload_context",
                                                         "predicted_class_after", "review_reason_after"]
                                                        ].to_dict("records")
    (out_dir/"summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    print(json.dumps({k: v for k, v in summary.items() if k not in ("positives_by_verdict",)}, indent=2,
                     default=str))
    pd.set_option("display.width", 250)
    print(results[["case", "medium", "profile", "upload_context", "predicted_class", "review_reason",
                   "verdict"]].to_string())


if __name__ == "__main__":
    main()
