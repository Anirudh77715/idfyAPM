"""Routing bug probes, end to end through the real router (pipeline.run), before and after a change.

    python scripts/routing_bug_checks.py --label before
    python scripts/routing_bug_checks.py --label after --compare before

Three bugs from the latest review, each with controls. Every case is scored by pipeline.run with the frozen
model of the submission run (SHA-256 verified), its frozen gate set, deep OCR on, and the evidence-recovery /
page-check settings of the current configs/final.yaml. A recording controller admits every stage and logs
each admission (stage, critical, basic); the "check denied" case uses one that refuses fast OCR.

(a) mixed_pdf      3-page PDF: native bank-statement pages 1 and 3, an image-only legal contract on page 2.
                   Controls: the same contract as native text (all-native conflict), a scanned blank separator,
                   and a contract whose scanned page 2 is its own fee schedule (a legitimate supporting page).
(b) hidden_xlsx    the visible sheet says only "File received for processing."; a hidden or veryHidden sheet
                   holds contract text. Controls: the visible sheet alone, and a genuine visible contract.
(c) duplicate_order identical plain-text bank-statement bytes uploaded as .txt and .pdf, in both orders (one
                   fresh batch per order); and identical credential bytes in the identity and residence slots,
                   in both orders.

Writes outputs/routing_bug_checks/<label>/ (decisions.csv, summary.json, summary.md) and, with --compare,
before_after.md. Never overwrites a saved label. All text is fictitious.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import fitz  # noqa: E402
import joblib  # noqa: E402
import pandas as pd  # noqa: E402
import yaml  # noqa: E402
from openpyxl import Workbook  # noqa: E402

import corpus  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402
from revision import source_manifest  # noqa: E402

RUN = ROOT / "outputs" / "address_recovery_run"
OUT = ROOT / "outputs" / "routing_bug_checks"

STATEMENT_1 = ("Statement of account. Account holder: Example Entity. Statement period: 01/06/2024 to 30/06/2024. "
               "Opening balance: INR 2,30,000. Value date: 03/06/2024. Debit transaction: Clearing transfer 540. "
               "Credit transaction: Deposit advice 820. Closing balance: INR 2,41,500.")
STATEMENT_3 = ("Statement of account (continued). Value date: 21/06/2024. Debit transaction: NEFT transfer 1,200. "
               "Credit transaction: Salary credit 85,000. Opening balance: INR 2,30,000. Closing balance: "
               "INR 2,41,500. This is a computer generated statement of account.")
CONTRACT_1 = ("Service agreement between the contracting parties. In consideration of the services, each party "
              "accepts the obligations below. Governing law: India. Termination on thirty days written notice. "
              "Dispute resolution by arbitration. Confidentiality and indemnity apply.")
CONTRACT_2 = ("Agreement for services between the contracting parties (continued). Contractual obligations, "
              "jurisdiction, termination clauses and indemnity. Signatures of both parties confirm acceptance "
              "of each obligation under this agreement.")
FEE_SCHEDULE = ("Schedule 1 to the agreement: scope of services and fees. The consultant provides quarterly "
                "advisory reviews and written reports. Fee: INR 1,20,000 per quarter, invoiced at the end of "
                "each quarter. Expenses are reimbursed at cost against receipts.")
CONTRACT_SHEET = [("Contract", "Service agreement between the contracting parties"),
                  ("Contracting parties", "Example Entity and Demo Trust"),
                  ("Consideration", "INR 4,80,000 for the services"),
                  ("Governing law", "India"),
                  ("Termination notice", "Thirty days in writing"),
                  ("Effective date", "01/04/2024"),
                  ("Obligations", "Each party accepts the obligations, indemnity and arbitration clauses")]
INTAKE_LINE = "File received for processing."
CREDENTIAL = ("Passport. Issuing authority: Demonstration Registry. Document holder: Fictional Citizen. Date of "
              "birth: 01/01/1990. Residential address: Illustration Lane, Sample District. Validity: 2031. Issued "
              "to the named holder for presentation to an authorised verifier.")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def lines(text):
    return [s.strip() + ("" if s.strip().endswith(".") else ".") for s in text.split(". ") if s.strip()]


def pdf(path, pages):
    """pages: [("native", text) | ("scan", text) | ("blank_scan", "")]. Scans are pixels only (no text layer)."""
    with fitz.open() as doc:
        for i, (kind, text) in enumerate(pages):
            page = doc.new_page(width=572, height=684)
            if kind == "native":
                page.insert_textbox(fitz.Rect(30, 35, 550, 650), text, fontsize=11, lineheight=1.45)
            else:
                img = corpus._raster(lines(text) if kind == "scan" else [], 0, "clean", 7 + i)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(path, garbage=2, deflate=True, no_new_id=True)
    return path


def xlsx(path, visible, hidden=None, state="hidden"):
    wb = Workbook()
    ws = wb.active
    ws.title = "Intake"
    for row in visible:
        ws.append(list(row))
    if hidden:
        extra = wb.create_sheet("Notes")
        for row in hidden:
            extra.append(list(row))
        extra.sheet_state = state
    wb.save(path)
    return path


def text_pdf_named(path, text):
    Path(path).write_text(text, encoding="utf-8")
    return path


class Recorder:
    """Admits every stage (or refuses the stages in `deny`) and logs each admission request."""
    mode, base_admitted = "normal", True

    def __init__(self, deny=()):
        self.deny, self.log = set(deny), []

    def begin(self, index, row):
        self.current = row["original_object_id"]

    def observe(self, record):
        pass

    def admit(self, stage, critical=False, basic=False):
        ok = stage not in self.deny
        self.log.append(dict(object=self.current, stage=stage, critical=bool(critical), basic=bool(basic),
                             admitted=ok))
        return ok

    def finish(self, row):
        return ""


def manifest_row(path, oid, slot, true_class):
    p = Path(path)
    return dict(original_object_id=oid, document_id=oid, checksum=sha(p), duplicate_group_id=sha(p),
                template_family_id="probe", true_class=true_class, format=p.suffix[1:], scan_status="native",
                upload_context=slot, path=str(p), size_bytes=p.stat().st_size)


def build(d):
    """Cases as batches: (group, case, batch rows, expectation, controller deny set)."""
    d = Path(d)
    statement_scan_contract = pdf(d / "mixed_scan_contract.pdf",
                                  [("native", STATEMENT_1), ("scan", CONTRACT_1), ("native", STATEMENT_3)])
    all_native = pdf(d / "mixed_all_native.pdf",
                     [("native", STATEMENT_1), ("native", CONTRACT_1), ("native", STATEMENT_3)])
    blank_sep = pdf(d / "mixed_blank_separator.pdf",
                    [("native", STATEMENT_1), ("blank_scan", ""), ("native", STATEMENT_3)])
    schedule = pdf(d / "mixed_supporting_schedule.pdf",
                   [("native", CONTRACT_1), ("scan", FEE_SCHEDULE), ("native", CONTRACT_2)])
    hidden = xlsx(d / "hidden_contract.xlsx", [(INTAKE_LINE,)], CONTRACT_SHEET, "hidden")
    very = xlsx(d / "veryhidden_contract.xlsx", [(INTAKE_LINE,)], CONTRACT_SHEET, "veryHidden")
    visible_only = xlsx(d / "visible_only.xlsx", [(INTAKE_LINE,)])
    visible_contract = xlsx(d / "visible_contract.xlsx", CONTRACT_SHEET)
    plain = "\n".join(lines(STATEMENT_1) + lines(STATEMENT_3))
    txt = text_pdf_named(d / "statement.txt", plain)
    fake_pdf = text_pdf_named(d / "statement.pdf", plain)
    cred_a = d / "credential.pdf"
    with fitz.open() as doc:
        doc.new_page().insert_textbox(fitz.Rect(36, 36, 560, 760), CREDENTIAL, fontsize=11)
        doc.save(cred_a)
    cred_b = d / "credential_copy.pdf"
    cred_b.write_bytes(cred_a.read_bytes())

    def one(path, true_class, slot="general"):
        return [manifest_row(path, Path(path).stem, slot, true_class)]

    cases = [
        ("mixed_pdf", "scan_contract", one(statement_scan_contract, "Bank Statement"),
         dict(predicted="REVIEW", reason="mixed_primary_documents", page_check_read=2), ()),
        ("mixed_pdf", "scan_contract_check_denied", one(statement_scan_contract, "Bank Statement"),
         dict(predicted="REVIEW", reason="budget_page_check"), ("fast",)),
        ("mixed_pdf", "all_native_conflict", one(all_native, "Bank Statement"),
         dict(predicted="REVIEW", reason="mixed_primary_documents", fast_pages=0), ()),
        ("mixed_pdf", "blank_separator", one(blank_sep, "Bank Statement"),
         dict(predicted="Bank Statement", reason="", page_check_read=2), ()),
        ("mixed_pdf", "supporting_schedule", one(schedule, "Legal Contract"),
         dict(predicted="Legal Contract", reason="", page_check_read=2), ()),
        ("hidden_xlsx", "hidden_sheet_contract", one(hidden, "Loan Application Form"),
         dict(predicted="REVIEW"), ()),
        ("hidden_xlsx", "veryhidden_sheet_contract", one(very, "Loan Application Form"),
         dict(predicted="REVIEW"), ()),
        ("hidden_xlsx", "visible_only_control", one(visible_only, "Loan Application Form"),
         dict(predicted="REVIEW"), ()),
        ("hidden_xlsx", "visible_contract_control", one(visible_contract, "Legal Contract"),
         dict(predicted="Legal Contract", reason=""), ()),
    ]
    # Duplicate order: one fresh batch per order; true class is what the shared bytes are.
    for order, paths in (("txt_first", [txt, fake_pdf]), ("pdf_first", [fake_pdf, txt])):
        rows = [manifest_row(p, f"statement_{Path(p).suffix[1:]}", "general", "Bank Statement") for p in paths]
        cases.append(("duplicate_order", order, rows, dict(same_across_orders=True, extractions=1), ()))
    for order, slots in (("identity_first", ["identity_check", "residence_check"]),
                         ("residence_first", ["residence_check", "identity_check"])):
        rows = []
        for p, slot in zip((cred_a, cred_b), slots):
            rows.append(manifest_row(p, f"credential_{slot}", slot,
                                     "Proof of Identity" if slot == "identity_check" else "Proof of Address"))
        cases.append(("credential_slots", order, rows, dict(by_slot=True, extractions=1), ()))
    return cases


def page_check(stages):
    for s in json.loads(stages):
        if s.get("stage") == "page_check":
            return s
    return None


def score(label):
    out = OUT / label
    if out.exists():
        raise SystemExit(f"{out} exists; choose a new label (saved evidence is never overwritten).")
    model_path = RUN / "frozen_model.joblib"
    frozen = json.loads((RUN / "frozen_config.json").read_text(encoding="utf-8"))
    if sha(model_path) != frozen["model_sha256"]:
        raise SystemExit("frozen model SHA-256 mismatch")
    model = joblib.load(model_path)
    candidate = frozen["selected"]["candidate"]
    cfg_path = ROOT / "configs" / "final.yaml"
    cfg = yaml.safe_load(cfg_path.read_text(encoding="utf-8"))
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        for group, case, batch, expect, deny in build(tmp):
            ctl = Recorder(deny)
            frame = pd.DataFrame(batch)
            res = run(frame, model, candidate, cfg, store=ContentStore(), controller=ctl, deep_enabled=True)
            for (_, r), m in zip(res.iterrows(), batch):
                trace = json.loads(r.page_trace)
                pc = page_check(r.stages)
                rows.append(dict(
                    group=group, case=case, original=r.original_object_id, file=Path(m["path"]).name,
                    checksum=r.checksum[:12], slot=r.upload_context, true_class=r.true_class,
                    predicted_class=r.predicted_class, review_reason=r.review_reason,
                    candidate_class=r.candidate_class, calibrated_confidence=round(float(r.calibrated_confidence), 4),
                    route=r.route, content_type=r.content_type, native_pages=int(r.native_pages),
                    native_raster_pages=int(r.native_raster_pages), s3_reads=int(r.s3_reads),
                    fast_pages=int(r.fast_pages), deep_pages=int(r.deep_pages),
                    page_check_pages=int(r.get("page_check_pages", 0) or 0),
                    hidden_parts=int(r.get("native_hidden_parts", 0) or 0),
                    ocr_reads=json.dumps([dict(stage=t["stage"], page=t["page"], reason=t["reason"],
                                               cached=t["cached"], chars=t["chars"]) for t in trace]),
                    page_check=json.dumps(pc) if pc else "",
                    admissions=json.dumps([a for a in ctl.log if a["object"] == r.original_object_id]),
                    incremental_cost_inr=float(r.incremental_cost), expect=json.dumps(expect)))
    df = pd.DataFrame(rows)
    df["pass"] = verdicts(df)
    out.mkdir(parents=True)
    df.to_csv(out / "decisions.csv", index=False)
    manifest = source_manifest(ROOT)
    summary = dict(label=label, source_digest=manifest["source_digest"], source_files=manifest["file_count"],
                   router_files={k: manifest["files"][k] for k in ("pipeline.py", "extract.py", "model.py",
                                                                    "budget.py", "configs/final.yaml")},
                   config=str(cfg_path.relative_to(ROOT)), config_sha256=sha(cfg_path),
                   model=str(model_path.relative_to(ROOT)), model_sha256=frozen["model_sha256"],
                   candidate=candidate, page_check=cfg.get("page_check"),
                   evidence_recovery=cfg.get("evidence_recovery"),
                   cases=int(df.case.nunique()), rows=len(df), passed=int(df["pass"].sum()))
    (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    (out / "summary.md").write_text(report(df, summary), encoding="utf-8")
    print(report(df, summary))
    return df


def verdicts(df):
    """Per-row check against the case's expectation (the post-fix contract)."""
    ok = []
    for (_, r) in df.iterrows():
        e = json.loads(r.expect)
        good = True
        if "predicted" in e:
            good &= r.predicted_class == e["predicted"]
        if "reason" in e and e["reason"] != "":
            good &= r.review_reason == e["reason"]
        if e.get("reason") == "":
            good &= r.review_reason in ("", None) or pd.isna(r.review_reason)
        if "fast_pages" in e:
            good &= r.fast_pages == e["fast_pages"]
        if "page_check_read" in e and e.get("reason") != "budget_page_check":
            reads = json.loads(r.ocr_reads)
            good &= any(t["page"] == e["page_check_read"] and t["reason"].startswith("page check") for t in reads)
        if e.get("extractions"):
            batch = df[(df.group == r.group) & (df.case == r.case)]
            good &= int(batch.s3_reads.sum()) == e["extractions"]
        if e.get("same_across_orders"):
            other = df[(df.group == r.group) & (df.original == r.original)]
            good &= other.predicted_class.nunique() == 1 and other.review_reason.fillna("").nunique() == 1
            good &= r.predicted_class == r.true_class
        if e.get("by_slot"):
            good &= r.predicted_class == r.true_class
        ok.append(bool(good))
    return ok


def report(df, summary):
    cols = ["group", "case", "original", "slot", "predicted_class", "review_reason", "candidate_class",
            "calibrated_confidence", "fast_pages", "page_check_pages", "s3_reads", "pass"]
    lines_ = [f"# Routing bug probes: {summary['label']}", "",
              f"Source digest `{summary['source_digest']}` ({summary['source_files']} files); config "
              f"`{summary['config']}` sha256 `{summary['config_sha256'][:12]}…`; model `{summary['model_sha256'][:12]}…`; "
              f"gates {summary['candidate']}; page_check {summary['page_check']}; evidence_recovery "
              f"{summary['evidence_recovery']}.", "",
              f"Rows meeting the post-fix expectation: **{summary['passed']} / {summary['rows']}**.", "",
              "| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines_.append("| " + " | ".join(str(r[c]) if not (isinstance(r[c], float) and pd.isna(r[c])) else ""
                                        for c in cols) + " |")
    lines_ += ["", "OCR reads and admissions per row are in `decisions.csv` (`ocr_reads`, `page_check`, `admissions`)."]
    return "\n".join(lines_) + "\n"


def compare(label, base):
    a = pd.read_csv(OUT / base / "decisions.csv").fillna("")
    b = pd.read_csv(OUT / label / "decisions.csv").fillna("")
    sa = json.loads((OUT / base / "summary.json").read_text(encoding="utf-8"))
    sb = json.loads((OUT / label / "summary.json").read_text(encoding="utf-8"))
    key = ["group", "case", "original"]
    m = a.merge(b, on=key, suffixes=("_before", "_after"))
    out = ["# Routing bug probes: before vs after", "",
           f"Before: source digest `{sa['source_digest'][:12]}…`, config sha `{sa['config_sha256'][:12]}…`. "
           f"After: source digest `{sb['source_digest'][:12]}…`, config sha `{sb['config_sha256'][:12]}…`. "
           f"Same frozen model `{sb['model_sha256'][:12]}…` and gates {sb['candidate']}.", "",
           f"Rows meeting the post-fix expectation: before {sa['passed']} / {sa['rows']}, after "
           f"{sb['passed']} / {sb['rows']}.", "",
           "| Group | Case | Original | Before | After | Fast pages before → after | Page-check pages after | "
           "Extractions in batch (before → after) | Meets expectation (before → after) |",
           "|---|---|---|---|---|---|---|---|---|"]

    def decision(r, side):
        p, why, conf = r[f"predicted_class_{side}"], r[f"review_reason_{side}"], r[f"calibrated_confidence_{side}"]
        cand = r[f"candidate_class_{side}"]
        return f"{p} ({why})" if p == "REVIEW" else f"{p} {float(conf):.2%}" if cand == p else p

    for _, r in m.iterrows():
        batch_a = a[(a.group == r.group) & (a.case == r.case)].s3_reads.sum()
        batch_b = b[(b.group == r.group) & (b.case == r.case)].s3_reads.sum()
        out.append(f"| {r.group} | {r.case} | {r.original} | {decision(r, 'before')} | {decision(r, 'after')} | "
                   f"{r.fast_pages_before} → {r.fast_pages_after} | {r.page_check_pages_after} | "
                   f"{batch_a} → {batch_b} | {r.pass_before} → {r.pass_after} |")
    (OUT / label / "before_after.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print("\n".join(out))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--compare")
    args = ap.parse_args()
    score(args.label)
    if args.compare:
        compare(args.label, args.compare)
