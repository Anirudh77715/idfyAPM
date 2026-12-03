"""Routing and accounting rules. Run from apm_part2/:  python -m unittest discover -s tests -v"""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import budget  # noqa: E402
import corpus  # noqa: E402
import extract  # noqa: E402
from build_manifest import dedup_stats, inventory  # noqa: E402
from evaluate import metrics  # noqa: E402
from pipeline import boundaries, interior, policy, run, text_quality  # noqa: E402
from settings import CLASSES, CRITICAL  # noqa: E402

RATES = {"cpu": 32, "t4": 80, "a100": 320, "input_m": 22, "output_m": 88, "get_k": 0.033}
CFG = {"seed": 1, "objects": 5_000_000, "cap": 99000, "rates": RATES, "max_fast_pages": 3, "max_deep_pages": 2}
CANDIDATE = [0.9, 0.9, 0.7, 0.5, 0.2]


class FakeModel:
    """Returns a fixed score so routing rules can be tested without training."""
    def __init__(self, pred, conf=.99, alerts=(), reason="", evidence=True):
        self.s = dict(pred=pred, raw=conf, conf=conf, margin=.5, probs=[conf]*15, alerts=list(alerts),
                      evidence=[{"page": 1, "text": "x"}] if evidence else [], reason=reason, quality=1.,
                      candidate_evidence={})
        self.calls = 0

    def score(self, pages, context, fmt):
        self.calls += 1
        return dict(self.s)

    def adjudicate(self, *a, **k):
        return dict(pred=self.s["pred"], conf=0., evidence=[], verified=False, input_tokens=10, output_tokens=5)


def rows_for(paths, contexts, true_class="Salary Slip"):
    out = []
    for i, (p, ctx) in enumerate(zip(paths, contexts)):
        inv = inventory([p]).iloc[0]
        out.append(dict(original_object_id=f"o{i}", document_id=f"o{i}", checksum=inv.checksum_sha256,
                        duplicate_group_id=inv.checksum_sha256, template_family_id="t", true_class=true_class,
                        format=Path(p).suffix[1:], scan_status="native", upload_context=ctx,
                        path=str(p), size_bytes=int(inv.size_bytes)))
    return pd.DataFrame(out)


class AccountingTests(unittest.TestCase):
    def test_rate_card_arithmetic(self):
        u = dict(reads=1000, basic_sec=3600, fast_sec=3600, deep_sec=0, in_tokens=1e6, out_tokens=1e6)
        c = budget._charges(u, RATES)
        self.assertAlmostEqual(c["basic"], 32 + 0.033)
        self.assertAlmostEqual(c["fast"], 32)
        self.assertAlmostEqual(c["mock"], 22 + 88)
        self.assertAlmostEqual(budget._fixed(RATES), 64*32 + 12*80 + 10*22 + .25*88 + 2000)

    def test_apportion_is_exact(self):
        for n in (5_000_000, 7, 0):
            parts = budget.apportion(n, [.45, .18, .1, .08, .06, .05, .04, .02, .015, .005])
            self.assertEqual(int(parts.sum()), n)
        self.assertEqual(budget.apportion(10, [1, 1, 1]).tolist(), [4, 3, 3])

    def test_mix_sums_to_one(self):
        self.assertAlmostEqual(sum(budget.MIX.values()), 1.0)

    def test_projection_reconciles_to_five_million(self):
        rng = np.random.default_rng(0)
        fmts = ["pdf", "pdf", "jpg", "tiff", "docx", "png", "eml", "xlsx", "txt", "pptx", "csv"]
        led = pd.DataFrame(dict(format=fmts*3, scan_status=["native", "image_only"]*16 + ["native"],
                                checksum=[f"c{i}" for i in range(33)], route=(["native", "fast", "review"]*11),
                                s3_reads=1, native_seconds=rng.random(33)/10, decision_seconds=.01,
                                fast_seconds=rng.random(33), deep_seconds=0., mock_input_tokens=0,
                                mock_output_tokens=0))
        ledgers = {k: led for k in ("baseline", "under", "unpaced", "scan_heavy", "slow", "paced_worst")}
        proj, _ = budget.project(ledgers, CFG)
        routes = [c for c in proj if c.startswith("route_")]
        self.assertTrue((proj[routes].sum(axis=1) == 5_000_000).all())
        self.assertTrue((proj.originals == 5_000_000).all())


class ControllerTests(unittest.TestCase):
    def frames(self):
        fmts = list(budget.MIX)
        m = pd.DataFrame(dict(format=fmts*2, scan_status="native", checksum=[f"k{i}" for i in range(20)]))
        p = m.assign(native_seconds=.05, decision_seconds=.01, fast_seconds=.8, deep_seconds=1.5,
                     s3_reads=1, mock_input_tokens=600, mock_output_tokens=20)
        return m, p

    def test_hard_cap_blocks_discretionary_work(self):
        m, p = self.frames()
        cfg = dict(CFG, cap=budget._fixed(RATES) + 3500)  # barely above fixed + rescue reserve
        ctl = budget.Controller(p, m, "baseline", cfg)
        ctl.begin(0, {})
        self.assertFalse(ctl.admit("deep", critical=False))
        self.assertLessEqual(ctl.max_authorized, cfg["cap"] + 1e-6)

    def test_critical_work_can_use_rescue_reserve(self):
        m, p = self.frames()
        cfg = dict(CFG, cap=budget._fixed(RATES) + 3500)
        ctl = budget.Controller(p, m, "baseline", cfg)
        ctl.begin(0, {})
        ordinary = ctl.admit("mock", critical=False)
        ctl2 = budget.Controller(p, m, "baseline", cfg)
        ctl2.begin(0, {})
        critical = ctl2.admit("mock", critical=True)
        self.assertTrue(critical or not ordinary)  # critical is never worse off than ordinary

    def test_discretionary_stop_keeps_basic_and_critical(self):
        m, p = self.frames()
        ctl = budget.Controller(p, m, "baseline", CFG)
        ctl.begin(0, {})
        ctl.mode = "normal"   # isolate the stop rule from lean quotas (one fixture row = 900k objects)
        ctl.stop = True       # as set at a checkpoint when no validated mode fits under the cap
        self.assertFalse(ctl.admit("deep", critical=False))
        self.assertFalse(ctl.admit("mock", critical=False))
        self.assertTrue(ctl.admit("fast", critical=False, basic=True))
        self.assertTrue(ctl.admit("deep", critical=True))

    def test_lean_quota_never_blocks_basic_ocr(self):
        m, p = self.frames()
        ctl = budget.Controller(p, m, "baseline", CFG)
        ctl.begin(0, {})
        ctl.mode = "lean"
        ctl.caps["fast"] = 10**9   # discretionary fast-OCR pool exhausted
        self.assertFalse(ctl.admit("fast", critical=False))
        self.assertTrue(ctl.admit("fast", critical=False, basic=True))

    def test_basic_flag_only_for_fast(self):
        m, p = self.frames()
        ctl = budget.Controller(p, m, "baseline", CFG)
        ctl.begin(0, {})
        with self.assertRaises(ValueError):
            ctl.admit("deep", basic=True)

    def test_modes_shift_ordinary_threshold_but_not_critical(self):
        lean, normal, extra = (policy(CANDIDATE, m) for m in ("lean", "normal", "extra"))
        self.assertLess(lean["ordinary"], normal["ordinary"])
        self.assertGreater(extra["ordinary"], normal["ordinary"])
        self.assertEqual(lean["critical"], normal["critical"])
        self.assertEqual(extra["critical"], normal["critical"])


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def txt(self, name, body="Payroll advice. Net pay. Gross earnings. Basic pay. Employee reference."):
        p = self.dir / name
        p.write_text(body, encoding="utf-8")
        return p

    def test_page_sampling(self):
        self.assertEqual(boundaries(1), [0])
        self.assertEqual(boundaries(4), [0, 3])
        self.assertEqual(interior(4), [1, 2])
        self.assertEqual(interior(2), [])
        self.assertEqual(interior(7), [1, 3, 5])

    def test_generic_and_blank_pages_are_not_usable_text(self):
        self.assertEqual(text_quality(""), 0.)
        self.assertEqual(text_quality("Generic cover sheet - documents enclosed"), 0.)
        self.assertGreater(text_quality("Opening balance value date debit transaction credit transaction "
                                        "closing balance account statement for the savings account holder"), .5)

    def test_confident_ordinary_label_cannot_exit_with_critical_alert(self):
        rows = rows_for([self.txt("a.txt")], ["general"])
        model = FakeModel("Salary Slip", alerts=["Legal Contract"])
        out = run(rows, model, CANDIDATE, CFG, cheap=True)
        self.assertEqual(out.predicted_class[0], "REVIEW")
        self.assertEqual(out.review_reason[0], "critical_conflict")

    def test_missing_evidence_goes_to_review(self):
        rows = rows_for([self.txt("a.txt")], ["general"])
        out = run(rows, FakeModel("Salary Slip", evidence=False), CANDIDATE, CFG, cheap=True)
        self.assertEqual(out.review_reason[0], "missing_evidence")

    def test_duplicates_share_extraction_but_get_separate_decisions(self):
        a = self.txt("a.txt")
        b = self.dir / "b.txt"
        b.write_bytes(a.read_bytes())
        rows = rows_for([a, b], ["identity_check", "residence_check"])
        out = run(rows, FakeModel("Salary Slip"), CANDIDATE, CFG)
        self.assertEqual(len(out), 2)
        self.assertEqual(out.s3_reads.tolist(), [1, 0])
        self.assertEqual(out.content_cache_hit.tolist(), [False, True])
        self.assertEqual(out.upload_context.tolist(), ["identity_check", "residence_check"])

    def test_referrals_count_as_misses(self):
        rows = pd.DataFrame(dict(true_class=["Legal Contract"]*4 + CLASSES,
                                 predicted_class=["Legal Contract", "Legal Contract", "REVIEW", "REVIEW"] + CLASSES,
                                 cpu_seconds=0., incremental_cost=0., simulated_api_cost=0.))
        s, table = metrics(rows)
        self.assertAlmostEqual(s["critical_recall"]["Legal Contract"], 3/5)
        self.assertEqual(s["reviews"], 2)

    def test_dedup_stats(self):
        a = self.txt("a.txt")
        (self.dir / "b.txt").write_bytes(a.read_bytes())
        self.txt("c.txt", "different")
        st = dedup_stats(inventory(self.dir.iterdir()))
        self.assertEqual((st["original_objects"], st["unique_contents"], st["content_reads_avoided"]), (3, 2, 1))


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_encrypted_pdf_is_flagged(self):
        p = self.dir / "x.pdf"
        corpus._write(p, "pdf", [["Payroll advice", "Net pay: INR 1"]], 0, "native", "clean", 1, "encrypted")
        self.assertEqual(extract.native(p)["error"], "encrypted")

    def test_multi_document_email_bundle_is_flagged(self):
        p = self.dir / "x.eml"
        corpus._write(p, "eml", [["Payroll advice", "Net pay: INR 1"]], 0, "native", "clean", 1, "bundle")
        self.assertEqual(extract.native(p)["error"], "multi_primary_bundle")

    def test_image_only_pdf_has_no_native_text_and_ocr_reads_pixels(self):
        p = self.dir / "x.pdf"
        corpus._write(p, "pdf", [["Monthly billing advice", "Minimum amount due: INR 850"]], 0,
                      "image_only", "clean", 1, "")
        rec = extract.native(p)
        self.assertTrue(rec["visual"])
        self.assertEqual(rec["pages"][0].strip(), "")
        text = extract.ocr(p, 0)
        self.assertIn("minimum amount due", text.lower())

    def test_rotated_scan_is_corrected_in_deep_ocr(self):
        p = self.dir / "x.png"
        corpus._write(p, "png", [["Sale deed", "Survey number: EX-123456", "Market value: INR 50,000"]], 0,
                      "image_only", "rotated", 1, "")
        self.assertIn("survey number", extract.ocr(p, 0, deep=True).lower())


class IdentityProfileTests(unittest.TestCase):
    """The post-freeze identity profile (id_profile.py) is opt-in and slot-bound."""
    CARD = ["भारत सरकार GOVERNMENT OF INDIA", "नाम / Name: Test Holder", "DOB: 01-01-1990", "आधार - आदमी का अधिकार"]

    def test_aadhaar_terms_ground_evidence_only_with_matching_slot(self):
        import model
        import id_profile
        regex = [[re.compile(s, re.I) for s in p] for p in id_profile.patterns()]
        # One card image is one page: the credential name and its fields are on the same page.
        grounded = lambda ctx, rx=None: model._signature(["\n".join(self.CARD)], ctx, "jpg", rx)[2]
        self.assertTrue(grounded("identity_check", regex)[2])
        # The card's name on a page of its own, without any credential field, is not evidence.
        self.assertFalse(model._signature([self.CARD[3]], "identity_check", "jpg", regex)[2][2])
        self.assertFalse(grounded("identity_check", regex)[3])
        self.assertTrue(grounded("residence_check", regex)[3])
        self.assertFalse(any(grounded("general", regex)[2:4]))
        self.assertFalse(grounded("identity_check")[2])  # the frozen rules do not know these labels

    def test_profile_leaves_other_classes_untouched(self):
        import model
        import id_profile
        changed = [ci for ci, (a, b) in enumerate(zip(model.PATTERNS, id_profile.patterns())) if list(a) != list(b)]
        self.assertEqual(changed, [2, 3])
        self.assertNotIn("ocr_profile", CFG)  # frozen configs carry no OCR profile

    def test_upright_option_reads_a_landscape_card_as_it_is(self):
        from PIL import Image, ImageDraw, ImageFont
        p = Path(tempfile.mkdtemp()) / "card.png"
        img = Image.new("L", (1100, 640), 255)
        ImageDraw.Draw(img).text((60, 260), "Unique Identification Authority", fill=0,
                                 font=ImageFont.load_default(size=52))
        img.save(p)
        self.assertIn("identification", extract.ocr(p, 0, deep=True, upright=True).lower())


class StubController:
    """Admits everything and records admissions; optionally simulates a lease timeout at finish."""
    mode, base_admitted = "normal", True

    def __init__(self, timeout=""):
        self.admits, self.timeout = [], timeout

    def begin(self, index, row):
        pass

    def observe(self, record):
        pass

    def admit(self, stage, critical=False, basic=False):
        self.admits.append(stage)
        return True

    def finish(self, row):
        return self.timeout


class PageModel:
    """Keyword stand-in for the classifier: each page's class comes from its own words."""
    RULES = (("billing cycle", "Credit Card Statement"), ("sale deed", "Property & Collateral Documents"),
             ("agreement", "Legal Contract"))

    def score(self, pages, context, fmt):
        text = " ".join(pages).lower()
        hits = [c for k, c in self.RULES if k in text]
        # The whole document follows its first page; a single page follows its own words.
        pred = next((c for k, c in self.RULES if k in pages[0].lower()), hits[0] if hits else "Salary Slip")
        if "sale deed" in text and pred == "Legal Contract":
            pred = "Property & Collateral Documents"   # precedence once all pages are read
        return dict(pred=pred, raw=.99, conf=.99, margin=.5, probs=[.99]*15, alerts=[], quality=1.,
                    evidence=[{"page": 1, "text": "x"}] if hits else [], reason="", candidate_evidence={})


def native_pdf(path, bodies):
    import fitz
    doc = fitz.open()
    for body in bodies:
        doc.new_page().insert_textbox(fitz.Rect(50, 50, 500, 750), body)
    doc.save(path)
    doc.close()
    return path


CONTRACT_1 = ("Service agreement between the contracting parties. In consideration of the services, each party "
              "accepts the obligations below. Governing law: India. Termination on thirty days written notice. "
              "Dispute resolution by arbitration. Confidentiality and indemnity apply.")
CONTRACT_2 = ("Agreement for services between the contracting parties (continued). Contractual obligations, "
              "jurisdiction, termination clauses and indemnity. Signatures of both parties confirm acceptance "
              "of each obligation under this agreement.")
CARD_STATEMENT = ("Card account billing. Billing cycle 1 to 30 June. Minimum amount due INR 850. Credit limit "
                  "INR 2,00,000. Payment due date 15/07/2024. Total amount due INR 7,290. Available credit "
                  "INR 1,92,710. Finance charges nil.")
FEE_SCHEDULE = ("Schedule 1 to the agreement: scope of services and fees. The consultant provides quarterly "
                "advisory reviews and written reports. Fee: INR 1,20,000 per quarter, invoiced at the end of "
                "each quarter. Expenses are reimbursed at cost against receipts.")


class OcrKeyTests(unittest.TestCase):
    """One processing key for cache lookup, admission, charging and tracing (review item 4)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.a = d / "a.png"
        corpus._write(self.a, "png", [["Monthly billing advice", "Minimum amount due: INR 850"]], 0,
                      "image_only", "clean", 1, "")
        self.b = d / "b.png"
        self.b.write_bytes(self.a.read_bytes())

    def tearDown(self):
        self.tmp.cleanup()

    def decide(self, contexts, cfg):
        ctl = StubController()
        out = run(rows_for([self.a, self.b], contexts), FakeModel("Credit Card Statement"), CANDIDATE, cfg,
                  controller=ctl, deep_enabled=False)
        return out, [json.loads(t) for t in out.page_trace], ctl.admits

    def test_identical_content_and_settings_share_one_result_in_both_orders(self):
        for contexts in (["general", "identity_check"], ["identity_check", "general"]):
            out, traces, admits = self.decide(contexts, CFG)
            self.assertEqual(out.fast_pages.tolist(), [1, 0], contexts)
            self.assertEqual([t[0]["cached"] for t in traces], [False, True])
            self.assertEqual(out.fast_seconds.iloc[1], 0.)
            self.assertEqual(admits.count("fast"), 1)

    def test_different_settings_are_admitted_charged_and_traced_as_new_work_in_both_orders(self):
        cfg = dict(CFG, ocr_profile={"threshold_by_slot": {"identity_check": 110}})
        for contexts in (["general", "identity_check"], ["identity_check", "general"]):
            out, traces, admits = self.decide(contexts, cfg)
            self.assertEqual(out.fast_pages.tolist(), [1, 1], contexts)
            self.assertEqual([t[0]["cached"] for t in traces], [False, False])
            self.assertTrue((out.fast_seconds > 0).all())
            self.assertEqual(admits.count("fast"), 2)
            thresholds = {ctx: t[0]["settings"]["threshold"] for ctx, t in zip(contexts, traces)}
            self.assertEqual(thresholds, {"general": None, "identity_check": 110})


class MixedDocumentTests(unittest.TestCase):
    """Distinct primary documents on other pages of a multi-page object (review item 3)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def decide(self, bodies, model):
        p = native_pdf(self.dir / "packet.pdf", bodies)
        return run(rows_for([p], ["general"]), model, CANDIDATE, CFG).iloc[0]

    def test_conflicting_primary_page_without_precedence_goes_to_review(self):
        r = self.decide([CONTRACT_1, CARD_STATEMENT, CONTRACT_2], PageModel())
        self.assertEqual((r.predicted_class, r.review_reason), ("REVIEW", "mixed_primary_documents"))

    def test_supporting_page_is_kept_and_superseding_page_rescores(self):
        deed = "Sale deed of the parcel. Survey number EX-1. Market value INR 50,00,000. Encumbrance search recorded."
        r = self.decide([deed, CONTRACT_1, deed], PageModel())   # agreement clauses inside a sale deed
        self.assertEqual((r.predicted_class, r.review_reason), ("Property & Collateral Documents", ""))
        r = self.decide([CONTRACT_1, deed, CONTRACT_2], PageModel())   # a deed page inside an agreement
        self.assertEqual(r.predicted_class, "Property & Collateral Documents")

    def frozen(self):
        artifact = ROOT / "outputs" / "final_run" / "frozen_model.joblib"
        if not artifact.exists():
            self.skipTest("frozen model artifact not present")
        import joblib
        return joblib.load(artifact)

    def test_frozen_model_refers_contract_with_card_statement_between_contract_pages(self):
        r = self.decide([CONTRACT_1, CARD_STATEMENT, CONTRACT_2], self.frozen())
        self.assertEqual((r.predicted_class, r.review_reason), ("REVIEW", "mixed_primary_documents"))
        pages = json.loads(r.stages)[-1]["page_primaries"]
        self.assertIn({"cls": "Credit Card Statement", "page": 2}, [{k: p[k] for k in ("cls", "page")} for p in pages])

    def test_frozen_model_accepts_contract_with_legitimate_supporting_schedule(self):
        r = self.decide([CONTRACT_1, FEE_SCHEDULE, CONTRACT_2], self.frozen())
        self.assertEqual((r.predicted_class, r.review_reason), ("Legal Contract", ""))


class EmailAttachmentTests(unittest.TestCase):
    """A readable single scanned attachment is eligible for pixel OCR (review: email scans)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def mail(self, payload, maintype, subtype, filename):
        from email.message import EmailMessage
        msg = EmailMessage()
        msg.set_content("Attached is my primary document.")
        msg.add_attachment(payload, maintype=maintype, subtype=subtype, filename=filename)
        p = self.dir / f"{filename}.eml"
        p.write_bytes(msg.as_bytes())
        return p

    def scans(self):
        lines = [["Monthly billing advice", "Minimum amount due: INR 850"]]
        png = self.dir / "s.png"
        corpus._write(png, "png", lines, 0, "image_only", "clean", 1, "")
        from PIL import Image
        jpg = self.dir / "s.jpg"
        Image.open(png).convert("L").save(jpg, quality=92)
        pdf = self.dir / "s.pdf"
        corpus._write(pdf, "pdf", lines, 0, "image_only", "clean", 1, "")
        return {"jpeg": self.mail(jpg.read_bytes(), "image", "jpeg", "scan.jpg"),
                "image-only pdf": self.mail(pdf.read_bytes(), "application", "pdf", "scan.pdf")}

    def test_single_scanned_attachment_reaches_pixel_ocr(self):
        for kind, path in self.scans().items():
            rec = extract.native(path)
            self.assertEqual((rec["error"], rec["visual"], rec["source"]), ("", True, "attachment"), kind)
            self.assertIn("minimum amount due", extract.ocr(path, 0).lower(), kind)
            out = run(rows_for([path], ["general"]), FakeModel("Credit Card Statement"), CANDIDATE, CFG).iloc[0]
            self.assertEqual((out.fast_pages, out.review_reason), (1, ""), kind)

    def test_encrypted_attachment_and_bundles_keep_their_review_paths(self):
        enc = self.dir / "e.pdf"
        corpus._write(enc, "pdf", [["Payroll advice", "Net pay: INR 1"]], 0, "native", "clean", 1, "encrypted")
        self.assertEqual(extract.native(self.mail(enc.read_bytes(), "application", "pdf", "e.pdf"))["error"], "encrypted")
        bundle = self.dir / "b.eml"
        corpus._write(bundle, "eml", [["Payroll advice", "Net pay: INR 1"]], 0, "native", "clean", 1, "bundle")
        self.assertEqual(extract.native(bundle)["error"], "multi_primary_bundle")


class ControllerInformationTests(unittest.TestCase):
    """Before parsing, the controller may use only the free inventory (review item 5)."""
    def frames(self, raster_rows=()):
        fmts = list(budget.MIX) * 2 + ["pdf"] * 6
        m = pd.DataFrame(dict(format=fmts, scan_status="native", checksum=[f"k{i}" for i in range(len(fmts))]))
        m.loc[list(raster_rows), "scan_status"] = "image_only"
        p = m.assign(native_seconds=.05, decision_seconds=.01, fast_seconds=0., deep_seconds=0., s3_reads=1,
                     mock_input_tokens=0, mock_output_tokens=0, native_raster_pages=0)
        p.loc[p.format == "pdf", "fast_seconds"] = [.8, 0., .8, 0., 0., 0., 0., 0.]
        p.loc[p.fast_seconds > 0, "native_raster_pages"] = 1
        return m, p

    def test_unopened_pdf_forecast_ignores_scan_labels(self):
        native, pilot = self.frames()
        scanned, _ = self.frames(raster_rows=[20, 21, 22, 23])
        # The bucket total is the same either way; scan labels would decide which unopened rows carry it.
        obs = [budget.Controller(pilot, m, "baseline", CFG)._expected(0) for m in (native, scanned)]
        orc = [budget.Controller(pilot, m, "baseline", CFG, strata="oracle")._expected(0) for m in (native, scanned)]
        np.testing.assert_allclose(obs[0], obs[1])
        self.assertFalse(np.allclose(orc[0], orc[1]))
        np.testing.assert_allclose(orc[0].sum(0), orc[1].sum(0))

    def test_parsed_pdfs_update_the_raster_estimate(self):
        m, pilot = self.frames(raster_rows=[20, 21, 22, 23, 24, 25])
        ctl = budget.Controller(pilot, m, "scan_heavy", CFG)
        prior = ctl.raster_hat
        for i in range(len(m)):
            ctl.begin(i, {})
            ctl.observe({"raster_pages": int(m.scan_status[i] == "image_only"), "error": ""})
            ctl.finish(pilot.iloc[i].to_dict())
        ctl._checkpoint()
        self.assertGreater(ctl.raster_hat, prior)
        self.assertEqual(ctl.obs_n, int((m.format == "pdf").sum()))


class RunReliabilityTests(unittest.TestCase):
    def test_benchmark_pool_timeout_raises_actionable_error(self):
        import benchmark
        with self.assertRaises(benchmark.BenchmarkError) as err:
            benchmark._parallel(["missing.png"] * 4, 1, timeout=.001)
        self.assertIn("--bench-workers", str(err.exception))
        self.assertIn("--reuse-benchmark", str(err.exception))

    def test_credit_worker_count_must_be_timed(self):
        import benchmark
        from pipeline import ContentStore
        with self.assertRaises(benchmark.BenchmarkError):
            benchmark.measure(ContentStore(), workers=(1, 2), credit_workers=4)

    def test_policy_decision_is_kept_apart_from_a_simulated_lease_timeout(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "a.txt"
            p.write_text("Payroll advice. Net pay. Gross earnings.", encoding="utf-8")
            out = run(rows_for([p], ["general"]), FakeModel("Salary Slip"), CANDIDATE, CFG,
                      controller=StubController(timeout="production_lease_timeout")).iloc[0]
        self.assertEqual((out.predicted_class, out.review_reason), ("REVIEW", "production_lease_timeout"))
        self.assertEqual((out.policy_predicted_class, out.policy_review_reason), ("Salary Slip", ""))
        self.assertTrue(out.lease_timeout_applied)


class EligibilityTests(unittest.TestCase):
    def ledger(self, identity_reviews=0):
        rows = []
        for c in CLASSES:
            for k in range(10):
                pred = "REVIEW" if c == "Proof of Identity" and k < identity_reviews else c
                rows.append(dict(original_object_id=f"{c}{k}", true_class=c, predicted_class=pred,
                                 review_reason="budget_fast" if pred == "REVIEW" else "", cpu_seconds=0.,
                                 incremental_cost=0., simulated_api_cost=0., fast_visits=0, fast_pages=0,
                                 deep_visits=0, deep_pages=0, mock_calls=0, mode="normal", ordinary_threshold=.88))
        return pd.DataFrame(rows)

    def test_budget_fit_with_a_recall_miss_is_flagged_diagnosis_only(self):
        import eligibility
        ref = self.ledger()
        row = eligibility.assess("slow", "slow", True, self.ledger(identity_reviews=2), ref,
                                 {"total_rupees": 88000., "reviews": 600000}, 99000.)
        self.assertEqual(row["label"], eligibility.DIAGNOSIS)
        self.assertIn("fits the budget but misses Proof of Identity 0.800", row["flags"])
        self.assertEqual(row["routing_effect"], "routing or decisions changed")
        ok = eligibility.assess("baseline", "baseline", True, ref, ref, {"total_rupees": 40000., "reviews": 0}, 99000.)
        self.assertEqual(ok["label"], eligibility.MEETS)
        self.assertFalse(ok["confidence_bounds_met"])   # 10/10 per class cannot certify 0.90


class WeightedQualityTests(unittest.TestCase):
    """Scenario quality is judged on the same document mix as its cost and referral projection."""
    def ledger(self, per_class=12):
        fmts = list(budget.MIX)
        rows = []
        for ci, c in enumerate(CLASSES):
            for k in range(per_class):
                missed = c == "Proof of Address" and k == 0
                fmt = "pdf" if missed else fmts[(ci + k) % len(fmts)]
                rows.append(dict(original_object_id=f"{ci}-{k}", true_class=c,
                                 predicted_class="REVIEW" if missed else c,
                                 review_reason="budget_deep" if missed else "",
                                 route="review" if missed else "native", format=fmt,
                                 scan_status="scanned" if fmt == "pdf" and k % 2 == 0 else "native",
                                 checksum=f"h{ci}-{k}", cpu_seconds=0., incremental_cost=0., simulated_api_cost=0.,
                                 fast_visits=0, fast_pages=0, deep_visits=0, deep_pages=0, mock_calls=0,
                                 mode="normal", ordinary_threshold=.88))
        return pd.DataFrame(rows)

    def test_equal_weights_reproduce_the_balanced_metrics(self):
        import eligibility
        rows = self.ledger()
        s, table = metrics(rows)
        w = eligibility.weighted_quality(rows, np.ones(len(rows)))
        self.assertAlmostEqual(w["macro_f1"], s["macro_f1"], places=12)
        for c in CRITICAL:
            self.assertAlmostEqual(w["recall"][c], s["critical_recall"][c], places=12)

    def test_row_weights_are_the_projection_weights(self):
        import eligibility
        rows = self.ledger()
        cfg = dict(CFG, objects=1_000_000)
        w = budget.row_weights(rows, cfg, "paced_worst")
        self.assertEqual(int(w.sum()), 1_000_000)
        projection, _ = budget.project({"baseline": rows}, cfg)
        q = eligibility.weighted_quality(rows, budget.row_weights(rows, cfg, "baseline"))
        self.assertEqual(int(round(q["referrals"])), int(projection.set_index("scenario").loc["baseline", "reviews"]))

    def test_balanced_pass_but_weighted_miss_is_flagged_diagnosis_only(self):
        # The audit's worst_paced case: Proof of Address 11/12 = 0.917 on the balanced test, but the
        # referred row stands for more originals under the projected mix (33/37 = 0.892).
        import eligibility
        rows = self.ledger()
        weights = np.where(rows.true_class == "Proof of Address", 3, 1)
        weights[(rows.true_class == "Proof of Address").to_numpy() & (rows.predicted_class == "REVIEW").to_numpy()] = 4
        row = eligibility.assess("worst_paced", "paced_worst", True, rows, rows,
                                 {"total_rupees": 77000., "reviews": 1000, "originals": 5_000_000}, 99000.,
                                 weights=weights, objects=5_000_000)
        self.assertTrue(row["point_targets_met"])
        self.assertAlmostEqual(row["recall_proof_of_address"], 11/12)
        self.assertAlmostEqual(row["weighted_recall_proof_of_address"], 33/37)
        self.assertFalse(row["weighted_point_targets_met"])
        self.assertEqual(row["label"], eligibility.DIAGNOSIS)
        self.assertIn("under the projected mix (weighted sensitivity estimate), misses Proof of Address 0.892",
                      row["flags"])
        self.assertIn("fits the budget", row["flags"])


class BatchReliabilityTests(unittest.TestCase):
    """One bad upload becomes an explicit referral; the batch continues (re-verification item 1)."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.crossed = d / "scan.jpg"            # an image-only PDF with a .jpg name
        pdf = d / "real.pdf"
        corpus._write(pdf, "pdf", [["Monthly billing advice", "Minimum amount due: INR 850"]], 0,
                      "image_only", "clean", 1, "")
        self.crossed.write_bytes(pdf.read_bytes())
        jpeg = d / "good.jpg"
        corpus._write(jpeg, "jpg", [["Monthly billing advice", "Minimum amount due: INR 850"]], 0,
                      "image_only", "clean", 1, "")
        self.corrupt = d / "corrupt.jpg"         # valid JPEG header, truncated scan data
        data = jpeg.read_bytes()
        self.corrupt.write_bytes(data[:max(200, len(data) // 6)])
        self.valid = d / "valid.png"
        corpus._write(self.valid, "png", [["Monthly billing advice", "Minimum amount due: INR 850"]], 0,
                      "image_only", "clean", 1, "")

    def tearDown(self):
        self.tmp.cleanup()

    def test_crossed_extension_is_rendered_by_detected_content(self):
        rec = extract.native(self.crossed)
        self.assertEqual((rec["content_type"], rec["visual"]), ("pdf", True))
        self.assertIn("minimum amount due", extract.ocr(self.crossed, 0, content_type="pdf").lower())
        self.assertIn("minimum amount due", extract.ocr(self.crossed, 0).lower())   # sniffed when not told

    def test_failing_uploads_become_referrals_and_the_batch_continues(self):
        paths = [self.corrupt, self.crossed, self.corrupt, self.valid]
        out = run(rows_for(paths, ["general"] * 4), FakeModel("Credit Card Statement", evidence=False),
                  CANDIDATE, CFG, deep_enabled=False)
        self.assertEqual(len(out), 4)                                   # one final decision per original
        corrupt, crossed, duplicate, valid = (out.iloc[i] for i in range(4))
        self.assertEqual(corrupt.predicted_class, "REVIEW")
        self.assertIn(corrupt.review_reason, {"render_failed", "unreadable"})
        self.assertTrue(corrupt.processing_error)
        self.assertGreater(corrupt.cpu_seconds, 0.)                     # work already done stays charged
        self.assertEqual(crossed.content_type, "pdf")
        self.assertNotIn(crossed.review_reason, {"render_failed", "ocr_failed", "unreadable"})
        self.assertEqual(crossed.fast_pages, 1)
        self.assertEqual(duplicate.review_reason, corrupt.review_reason)  # same bytes, same outcome ...
        self.assertEqual(duplicate.fast_pages, 0)                       # ... and not billed twice
        self.assertNotIn(valid.review_reason, {"render_failed", "ocr_failed", "unreadable"})
        self.assertEqual(valid.fast_pages, 1)

    def test_scanned_email_attachment_still_reaches_pixel_ocr(self):
        import email.message
        msg = email.message.EmailMessage()
        msg["Subject"] = "Statement"
        msg.set_content("See attachment.")
        msg.add_attachment(self.crossed.read_bytes(), maintype="application", subtype="pdf", filename="scan.pdf")
        mail = Path(self.tmp.name) / "m.eml"
        mail.write_bytes(bytes(msg))
        rec = extract.native(mail)
        self.assertEqual((rec["source"], rec["content_type"]), ("attachment", "pdf"))
        out = run(rows_for([mail], ["general"]), FakeModel("Credit Card Statement", evidence=False),
                  CANDIDATE, CFG, deep_enabled=False)
        self.assertEqual(out.fast_pages.iloc[0], 1)
        self.assertEqual(out.content_source.iloc[0], "attachment")

    def test_engine_and_memory_failures_refer_but_programming_errors_surface(self):
        from unittest import mock
        model = FakeModel("Credit Card Statement", evidence=False)
        failures = {extract.OcrError("RuntimeError: engine"): "ocr_failed", MemoryError(): "resource_limit"}
        for exc, reason in failures.items():
            with mock.patch.object(extract, "_recognize", side_effect=exc):
                out = run(rows_for([self.valid, self.crossed], ["general"] * 2), model, CANDIDATE, CFG,
                          deep_enabled=False)
            self.assertEqual(out.review_reason.tolist(), [reason, reason])
            self.assertEqual(out.predicted_class.tolist(), ["REVIEW", "REVIEW"])
        # A bug in our own code is not an expected per-file failure: it must stop the run, not hide as a referral.
        with mock.patch.object(extract, "_recognize", side_effect=KeyError("bug")), self.assertRaises(KeyError):
            run(rows_for([self.valid], ["general"]), model, CANDIDATE, CFG, deep_enabled=False)


class CredentialEvidenceTests(unittest.TestCase):
    """A slot gives the purpose; the document must itself show it is a credential (item 2)."""
    CHECKLIST = ("KYC upload checklist. Please attach a copy of your Aadhaar card or passport as proof of "
                 "identity. This page is an instruction sheet only.")
    COVER = ("Dear Sir or Madam, please find enclosed a copy of my passport and my Aadhaar card for the KYC "
             "verification of my home loan application. Kindly acknowledge receipt.")
    CONTRACT = ("Service agreement between Example Entity and Demo Trust. The consultant, holder of Aadhaar 1234 "
                "5678 9012, shall perform the obligations below in consideration of the fees. Governing law: India. "
                "Termination: thirty days written notice. Disputes go to arbitration.")
    CREDENTIAL = ("Passport. Issuing authority: Demonstration Registry. Document holder: Fictional Citizen. Date of "
                  "birth: 01/01/1990. Residential address: Illustration Lane, Sample District. Validity: 2031.")

    def grounded(self, text, slot):
        import model
        g = model._signature([text], slot, "pdf")[2]
        return g[2], g[3]

    def test_documents_that_mention_credentials_are_not_grounded_as_credentials(self):
        for text in (self.CHECKLIST, self.COVER, self.CONTRACT):
            for slot in ("identity_check", "residence_check", "general"):
                self.assertEqual(self.grounded(text, slot), (False, False), (text[:30], slot))

    def test_a_credential_is_grounded_only_in_its_purpose_slot(self):
        self.assertEqual(self.grounded(self.CREDENTIAL, "identity_check"), (True, False))
        self.assertEqual(self.grounded(self.CREDENTIAL, "residence_check"), (False, True))
        self.assertEqual(self.grounded(self.CREDENTIAL, "general"), (False, False))

    def test_frozen_model_refers_hard_negatives_and_keeps_credentials(self):
        artifact = ROOT / "outputs" / "final_run" / "frozen_model.joblib"
        if not artifact.exists():
            self.skipTest("frozen model not present")
        import joblib
        frozen = json.loads((ROOT / "outputs" / "final_run" / "frozen_config.json").read_text(encoding="utf-8"))
        model = joblib.load(artifact)
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for name, text in (("checklist", self.CHECKLIST), ("cover", self.COVER), ("credential", self.CREDENTIAL)):
                p = Path(tmp) / f"{name}.pdf"
                native_pdf(p, [text])
                paths.append(p)
            slots = ["identity_check", "residence_check", "general"]
            rows = rows_for([p for p in paths for _ in slots], slots * len(paths))
            out = run(rows, model, frozen["selected"]["candidate"], frozen["config"],
                      deep_enabled=frozen["selected"]["deep_enabled"])
        decided = out.predicted_class.tolist()
        identity = {"Proof of Identity", "Proof of Address"}
        self.assertFalse(identity & set(decided[:6]), decided[:6])          # checklist and cover letter
        self.assertTrue(all(r in {"credential_not_evidenced", "missing_evidence", "unverified_mock_evidence",
                                  "below_acceptance_threshold", "critical_conflict"} or not r
                            for r in out.review_reason[:6]))
        # Identical credential bytes under two purposes; unresolved purpose is referred.
        self.assertEqual(decided[6:], ["Proof of Identity", "Proof of Address", "REVIEW"])
        self.assertEqual(out.review_reason.iloc[8], "missing_identity_address_purpose")


class GateModel:
    """High-confidence Proof of Identity with a grounded-looking span, and a chosen credential status.
    With `mock`, the classifier is unsure and the adjudicator verifies Proof of Identity at 0.99."""
    def __init__(self, status, mock=False):
        conf = .5 if mock else .999
        self.s = dict(pred="Proof of Identity", raw=conf, conf=conf, margin=.5, probs=[conf]*15, alerts=[],
                      evidence=[{"page": 1, "text": "passport"}], reason="", quality=1., credential_status=status,
                      candidate_evidence={"Proof of Identity": [{"page": 1, "text": "passport"}]})

    def score(self, pages, context, fmt):
        return dict(self.s)

    def adjudicate(self, *a, **k):
        return dict(pred="Proof of Identity", conf=.99, evidence=[{"page": 1, "text": "passport"}], verified=True,
                    input_tokens=10, output_tokens=5)


class CredentialGateTests(unittest.TestCase):
    """Follow-up review: credential evidence is separate from submission purpose. A page qualifies as a
    credential on its own populated values plus issuer or structure evidence (model._page_status); only
    then does the slot assign the role, and pipeline.credential_reason enforces it on every route."""
    IDENTITY = {"Proof of Identity", "Proof of Address"}

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, str(ROOT / "scripts"))
        import credential_probe
        cls.probe = credential_probe

    def statuses(self, text):
        import id_profile
        import model
        profiles = (("default", model.REGEX),
                    ("id-profile", [[re.compile(s, re.I) for s in p] for p in id_profile.patterns()]))
        line = model._pages([text])[0]
        return {name: tuple(model._page_status(line, rx[ci], ci) for ci in (2, 3)) for name, rx in profiles}

    def test_review_negatives_variants_and_intake_forms_never_qualify(self):
        cases = [c for c, (kind, _, _) in self.probe.CASES.items() if kind == self.probe.NEGATIVE]
        self.assertTrue({"onboarding_instructions", "blank_kyc_fields", "document_cover_note",
                         "populated_intake_form"} <= set(cases))
        for case in cases:
            for profile, status in self.statuses(self.probe.CASES[case][1]).items():
                self.assertNotIn("credential", status, (case, profile))
        # Blank and filled-in KYC forms stay forms, even with a passport number, issue place and expiry.
        for case in ("blank_kyc_fields", "blank_form_variant", "populated_intake_form"):
            self.assertEqual(self.statuses(self.probe.CASES[case][1])["default"], ("form", "form"), case)

    def test_labels_blanks_placeholders_and_prose_are_not_values(self):
        import model
        for text in ("Passport. Name: Date of birth: Address: Issuing authority: Validity:",
                     "Passport. Document holder: Not applicable. Date of birth: N/A. Validity: pending.",
                     "Aadhaar No.: XXXX-XXXX. DOB: dd/mm/yyyy. Name: ______. Address: ______.",
                     "The Government of India issued my Aadhaar 2345 6789 0123 last year.",
                     "Passport. We need your date of birth and residential address before the issuing office "
                     "confirms the holder's name."):
            for ci in (2, 3):
                self.assertNotEqual(model._page_status(text, model.REGEX[ci], ci), "credential", (text, ci))

    def test_populated_credentials_qualify_for_their_own_family_only(self):
        for case, (kind, text, _) in self.probe.CASES.items():
            if kind != self.probe.POSITIVE:
                continue
            for profile, (identity, address) in self.statuses(text).items():
                self.assertEqual(identity == "credential", case not in self.probe.ADDRESS_ONLY, (case, profile))
                self.assertEqual(address == "credential", case not in self.probe.IDENTITY_ONLY, (case, profile))

    def test_neither_confidence_nor_slot_nor_adjudication_bypasses_the_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = native_pdf(Path(tmp) / "doc.pdf", ["Passport details for the account holder are recorded here."])
            rows = rows_for([p, p], ["identity_check", "residence_check"], "Proof of Identity")
            for mock in (False, True):
                for status, reason in (("form", "application_form_not_credential"),
                                       ("mentioned_only", "credential_not_evidenced"),
                                       ("none", "credential_not_evidenced"), (None, "credential_not_evidenced")):
                    out = run(rows, GateModel(status, mock), CANDIDATE, CFG)
                    self.assertEqual(out.predicted_class.tolist(), ["REVIEW", "REVIEW"], (status, mock))
                    self.assertEqual(set(out.review_reason), {reason}, (status, mock))
                    self.assertEqual(set(out.route), {"review"})
                # Control: the same scores on a qualified credential are accepted.
                out = run(rows.iloc[:1], GateModel("evidenced", mock), CANDIDATE, CFG)
                self.assertEqual(out.predicted_class.tolist(), ["Proof of Identity"], mock)

    def test_end_to_end_both_profiles_all_slots_native_and_scanned(self):
        artifact = ROOT / "outputs" / "final_run" / "frozen_model.joblib"
        if not artifact.exists():
            self.skipTest("frozen model not present")
        import joblib
        import id_recovery
        frozen = json.loads((ROOT / "outputs" / "final_run" / "frozen_config.json").read_text(encoding="utf-8"))
        base = joblib.load(artifact)
        cfg, cand, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
        with tempfile.TemporaryDirectory() as tmp:
            rows = self.probe.frame(Path(tmp))
            out = pd.concat([self.probe.score(rows, base, cand, cfg, deep, "default"),
                             self.probe.score(rows, id_recovery.apply(base), cand, id_recovery.config(cfg), deep,
                                              "id-profile-2")], ignore_index=True)
        self.assertEqual(set(out.profile), {"default", "id-profile-2"})
        self.assertEqual(set(out.medium), {"native", "scan"})
        neg, pos = out[out.expectation == self.probe.NEGATIVE], out[out.expectation == self.probe.POSITIVE]
        # Zero credential accepts on every negative, in every slot, profile and medium.
        self.assertFalse(neg.predicted_class.isin(self.IDENTITY).any(),
                         neg[neg.predicted_class.isin(self.IDENTITY)][["case", "medium", "profile", "upload_context"]])
        forms = neg[neg.case.isin(["blank_kyc_fields", "populated_intake_form"]) & (neg.upload_context != "general")]
        self.assertTrue((forms.review_reason == "application_form_not_credential").all(), forms)
        # A contract that quotes an Aadhaar number is still a contract.
        contract = neg[neg.case == "contract_mentions_aadhaar"].set_index(["profile", "upload_context"]).predicted_class
        self.assertTrue((contract.xs("general", level=1) == "Legal Contract").all())
        # Populated credentials: identical bytes accepted in both roles (native and scanned), referred for
        # a missing purpose in the general slot; PAN is identity-only and a utility bill address-only.
        self.assertTrue((pos.verdict == "correct").all(), pos[pos.verdict != "correct"])
        general = pos[(pos.upload_context == "general")]
        self.assertTrue((general.review_reason == "missing_identity_address_purpose").all(), general)
        both = pos[pos.case.isin(["credential_passport", "credential_aadhaar"]) & (pos.upload_context != "general")]
        self.assertEqual(len(both), 16)


class DenyDeep(StubController):
    """Admits every stage except deep OCR."""
    def admit(self, stage, critical=False, basic=False):
        self.admits.append(stage)
        return stage != "deep"


class EvidenceRecoveryTests(unittest.TestCase):
    """Credential evidence recovery (pipeline: cfg["evidence_recovery"]): a known-purpose upload whose text
    does not qualify it as a credential gets a bounded, ranked, charged deep read; the gate is unchanged.
    OCR output is stubbed per page and read type so routing is checked exactly; the classifier is real."""
    PARTIAL = ("Passport Issued record Reference EX-104 Residential addres: lustration Lane, Sample istrict "
               "Document holder Fetonsl cilzen Issued to the named holder for presentation to an authorised "
               "verifier. Recorded items Date of bith: 0101/19 Issuing authonty: 4%")
    FULL = ("PASSPORT Issued record Reference EX-104 Document holder: Fictional Citizen Date of birth: 01/01/1990 "
            "Residential address: Illustration Lane, Sample District Issuing authority: Demonstration Registry "
            "Validity: 2031 Issued to the named holder for presentation to an authorised verifier.")
    PARTIAL_AGAIN = ("Passport Issued record Document holder Fctlonsl citizen Issued to the named holder for "
                     "presentation to an authorised venir. Residential addres: ustration Lana")
    COVER = "Submission cover Documents enclosed for processing."
    CONTINUATION = "Continuation EX-104 Schedule of particulars End of schedule Registered entries recorded today"
    NO_VALUES = ("Identity verification sheet. Passport No.: . DOB: . Issuing authority: . Name of holder: . "
                 "Validity: . Signature:")
    INTAKE = ("Customer KYC intake form. Applicant name: Fictional Citizen. Passport number: K1234567. Date of birth: "
              "01/01/1990. Place of issue: Demonstration Registry. Date of expiry: 12/05/2031. Occupation: Salaried. "
              "Declaration: I hereby confirm that the details above are true.")
    INSTRUCTION = ("Account opening information. We need your passport number and date of birth to complete "
                   "verification. The issuing authority and validity are checked by our branch team.")
    POLICY = {"max_reads": 2}

    @classmethod
    def setUpClass(cls):
        artifact = ROOT / "outputs" / "final_run" / "frozen_model.joblib"
        if not artifact.exists():
            raise unittest.SkipTest("frozen model not present")
        import joblib
        cls.frozen = json.loads((ROOT / "outputs" / "final_run" / "frozen_config.json").read_text(encoding="utf-8"))
        cls.model = joblib.load(artifact)

    def score(self, rows, reads, policy=None, controller=None):
        """reads: {(page, kind): text} with kind "fast", "deep" or "recover"; unlisted reads give ""."""
        from unittest import mock

        def fake(path, index, deep=False, recover=None, **_):
            return reads.get((index, "recover" if recover else "deep" if deep else "fast"), "")
        cfg = dict(self.frozen["config"], **({"evidence_recovery": policy} if policy else {}))
        with mock.patch("extract.ocr", side_effect=fake):
            return run(rows, self.model, self.frozen["selected"]["candidate"], cfg, controller=controller,
                       deep_enabled=True)

    def image(self, tmp, name="scan.png"):
        p = Path(tmp) / name
        corpus._write(p, "png", [[f"placeholder {name}"]], 0, "image_only", "clean", 1, "")   # distinct bytes
        return p

    @staticmethod
    def recovery(out, i=0):
        return next((t for t in json.loads(out.stages.iloc[i]) if t["stage"] == "evidence_recovery"), None)

    def test_readable_but_incomplete_scan_gets_a_recovery_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = rows_for([self.image(tmp)], ["residence_check"], "Proof of Address")
            reads = {(0, "fast"): self.PARTIAL, (0, "deep"): self.FULL}
            before = self.score(rows, reads)
            after = self.score(rows, reads, self.POLICY)
        # Without recovery: readable text passes the quality floor, so no deep read, and the gate refers it.
        self.assertEqual((before.predicted_class.iloc[0], before.review_reason.iloc[0]),
                         ("REVIEW", "credential_not_evidenced"))
        self.assertEqual(int(before.deep_pages.iloc[0]), 0)
        # With recovery: one charged deep read of the page, traced, and the qualified credential is accepted.
        self.assertEqual(after.predicted_class.iloc[0], "Proof of Address")
        self.assertEqual((after.evidence_recovery.iloc[0], int(after.evidence_recovery_pages.iloc[0])), ("recovered", 1))
        trace = [t for t in json.loads(after.page_trace.iloc[0]) if t["reason"].startswith("credential evidence recovery")]
        self.assertEqual([(t["stage"], t["page"], t["cached"]) for t in trace], [("deep", 1, False)])
        self.assertIn("partial credential evidence", trace[0]["reason"])
        step = self.recovery(after)
        self.assertEqual((step["before"], step["after"], step["outcome"]), ("mentioned_only", "evidenced", "recovered"))

    def test_mixed_pdf_recovery_selects_the_likely_credential_page(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "mixed.pdf"
            corpus._write(p, "pdf", [["Submission cover", "Documents enclosed for processing."], ["x"], ["y"], []],
                          0, "mixed", "clean", 1, "")
            rows = rows_for([p], ["residence_check"], "Proof of Address")
            reads = {(0, "fast"): self.COVER, (1, "fast"): self.PARTIAL, (2, "fast"): self.CONTINUATION,
                     (0, "deep"): self.COVER, (1, "deep"): self.FULL, (2, "deep"): self.CONTINUATION}
            out = self.score(rows, reads, self.POLICY)
        step = self.recovery(out)
        # Page 2 (scanned, partial evidence) wins over page 1 (native cover), page 3 (unrelated continuation)
        # and page 4 (read as blank).
        self.assertEqual([(a["page"], a["why"]) for a in step["attempts"]], [(2, "partial credential evidence")])
        self.assertEqual(step["attempts"][0]["candidates"], 1)
        self.assertEqual((out.predicted_class.iloc[0], out.evidence_recovery.iloc[0]), ("Proof of Address", "recovered"))

    def test_unsafe_documents_stay_ineligible_after_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = rows_for([self.image(tmp, f"{k}.png") for k in "abc"], ["identity_check"] * 3, "Proof of Identity")
            outs = [self.score(rows.iloc[[0]], {(0, "fast"): self.NO_VALUES, (0, "deep"): self.INTAKE}, self.POLICY),
                    self.score(rows.iloc[[1]], {(0, "fast"): self.NO_VALUES, (0, "deep"): self.INSTRUCTION}, self.POLICY),
                    self.score(rows.iloc[[2]], {(0, "fast"): self.INTAKE, (0, "deep"): self.FULL}, self.POLICY)]
        decided = [(o.predicted_class.iloc[0], o.review_reason.iloc[0], o.evidence_recovery.iloc[0]) for o in outs]
        # A blank-looking sheet whose recovery read reveals an intake form is still a form.
        self.assertEqual(decided[0], ("REVIEW", "application_form_not_credential", "not_recovered"))
        # Recovery that finds only instructions leaves it unqualified.
        self.assertEqual(decided[1], ("REVIEW", "credential_not_evidenced", "not_recovered"))
        # A document already read as a form is not a recovery candidate at all.
        self.assertEqual(decided[2], ("REVIEW", "application_form_not_credential", ""))
        self.assertEqual(int(outs[2].evidence_recovery_pages.iloc[0]), 0)

    def test_budget_denial_and_read_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            rows = rows_for([self.image(tmp)], ["residence_check"], "Proof of Address")
            denied = self.score(rows, {(0, "fast"): self.PARTIAL, (0, "deep"): self.FULL}, self.POLICY,
                                controller=DenyDeep())
            never = {(0, "fast"): self.PARTIAL, (0, "deep"): self.PARTIAL_AGAIN, (0, "recover"): self.PARTIAL_AGAIN + " x"}
            plain = self.score(rows, never, self.POLICY)
            sharp = self.score(rows, never, {"max_reads": 2, "recipe": "unsharp:4.0:400:2"})
        self.assertEqual((denied.predicted_class.iloc[0], denied.review_reason.iloc[0], denied.evidence_recovery.iloc[0]),
                         ("REVIEW", "budget_evidence_recovery", "budget"))
        self.assertEqual(int(denied.evidence_recovery_pages.iloc[0]), 0)
        # Without a sharpened recipe a deep-read page is not read again; with one, a second read, and no more.
        self.assertEqual(int(plain.evidence_recovery_pages.iloc[0]), 1)
        self.assertEqual(int(sharp.evidence_recovery_pages.iloc[0]), 2)
        self.assertEqual([a["recover"] for a in self.recovery(sharp)["attempts"]], [None, "unsharp:4.0:400:2"])
        for out in (plain, sharp):
            self.assertEqual((out.predicted_class.iloc[0], out.review_reason.iloc[0], out.evidence_recovery.iloc[0]),
                             ("REVIEW", "credential_not_evidenced", "not_recovered"))


class CheckRunTests(unittest.TestCase):
    """The release verifier needs a real test-split run in the current output format."""
    def test_a_run_without_the_current_eligibility_artifact_fails(self):
        frozen = ROOT / "outputs" / "final_run"
        if not (frozen / "summary.json").exists():
            self.skipTest("frozen run not present")
        sys.path.insert(0, str(ROOT / "scripts"))
        import contextlib
        import io
        import check_run
        with contextlib.redirect_stdout(io.StringIO()) as out:
            code = check_run.main(frozen, frozen)
        self.assertEqual(code, 1)
        self.assertIn("scenario_eligibility.csv is missing", out.getvalue())
        self.assertIn("projections.csv scenarios differ from budget.PROJECTIONS", out.getvalue())


class RecoveryPassTests(unittest.TestCase):
    """id-profile-2's targeted second pass is opt-in, slot-bound and its own processing key."""
    RECIPE = "unsharp:2.0:250:2"

    def test_recipe_is_part_of_the_deep_key_only(self):
        from pipeline import ContentStore, ocr_settings
        row = rows_for([Path(__file__)], ["identity_check"]).iloc[0]
        deep, recover = ocr_settings(True), ocr_settings(True, recover=self.RECIPE)
        self.assertNotEqual(ContentStore.ocr_key(row, 0, True, deep), ContentStore.ocr_key(row, 0, True, recover))
        self.assertIsNone(dict(ocr_settings(False, recover=self.RECIPE))["recover"])   # fast reads never recover
        with self.assertRaises(ValueError):
            extract.parse_recover("median:3:0:1")

    def test_recovery_read_is_charged_counted_and_limited_to_identity_slots(self):
        with tempfile.TemporaryDirectory() as tmp:
            card = Path(tmp) / "card.png"
            corpus._write(card, "png", [["Card holder", "Address line"]], 0, "image_only", "clean", 1, "")
            cfg = dict(CFG, ocr_profile={"recover_by_slot": {"identity_check": self.RECIPE}})
            out = run(rows_for([card, card], ["general", "identity_check"]),
                      FakeModel("Proof of Identity", evidence=False), CANDIDATE, cfg, deep_enabled=True)
            traces = [json.loads(t) for t in out.page_trace]
            recovered = [[t for t in trace if t["settings"].get("recover")] for trace in traces]
            self.assertEqual(out.recovery_pages.tolist(), [0, 1])
            self.assertEqual(recovered[0], [])
            self.assertEqual([(t["stage"], t["cached"], t["settings"]["recover"]) for t in recovered[1]],
                             [("deep", False, self.RECIPE)])
            self.assertGreater(out.deep_seconds.iloc[1], 0.)
            # Without the profile key nothing changes: the frozen path never recovers.
            plain = run(rows_for([card], ["identity_check"]), FakeModel("Proof of Identity", evidence=False),
                        CANDIDATE, CFG, deep_enabled=True)
            self.assertEqual(plain.recovery_pages.tolist(), [0])


class ExternalEvaluatorTests(unittest.TestCase):
    """The general slot has no reliable purpose: a referral is correct, a guessed identity role is wrong."""
    def frame(self, preds, reasons):
        n = len(preds)
        return pd.DataFrame(dict(card=range(n), predicted_class=preds, review_reason=reasons, route="review",
                                 last_stage="deep", candidate_class="Proof of Identity", alerts=["[]"]*n,
                                 cpu_seconds=1., fast_seconds=.5, deep_seconds=.3, deep_pages=1, recovery_pages=0))

    def test_guessing_a_role_in_the_general_slot_counts_as_wrong(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import external_aadhaar as ea
        f = self.frame(["REVIEW", "REVIEW", "Proof of Identity", "Proof of Address", "Salary Slip"],
                       ["missing_identity_address_purpose", "critical_conflict", "", "", ""])
        f["outcome"] = [ea.outcome(r, None) for r in f.itertuples(index=False)]
        self.assertEqual(f.outcome.tolist(), ["review", "review", "guessed_role", "guessed_role", "accepted_wrong"])
        s = ea.summarize(f, None, 32.)
        self.assertEqual((s["accepted_correct"], s["accepted_wrong"], s["guessed_role"]), (2, 3, 2))
        self.assertEqual((s["referrals_missing_purpose"], s["referrals_other_reason"]), (1, 1))
        slot = self.frame(["Proof of Identity", "REVIEW"], ["", "unverified_mock_evidence"])
        slot["outcome"] = [ea.outcome(r, "Proof of Identity") for r in slot.itertuples(index=False)]
        self.assertEqual(ea.summarize(slot, "Proof of Identity", 32.)["accepted_correct"], 1)


class FreezeRecordTests(unittest.TestCase):
    """Both Aadhaar evaluators enforce one explicit freeze record: model, policy, code and data."""
    GATES = [0.88, 0.8, 0.66, 0.7, 0.2]

    def setUp(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        import freeze_record
        self.fr = freeze_record
        self.root = Path(tempfile.mkdtemp())
        self.run = self.root / "run"
        self.run.mkdir()
        (self.run / "frozen_model.joblib").write_bytes(b"model-v1")
        (self.run / "frozen_config.json").write_text(json.dumps(dict(
            model_sha256=freeze_record.sha256(self.run / "frozen_model.joblib"), config={},
            selected=dict(candidate=self.GATES, deep_enabled=True))), encoding="utf-8")
        rows = []
        for i in range(2):
            doc = self.root / f"d{i}.txt"
            doc.write_text(f"document {i}", encoding="utf-8")
            rows.append(dict(document_id=f"d{i}", checksum=freeze_record.sha256(doc), path=str(doc),
                             true_class="Salary Slip", split="test"))
        pd.DataFrame(rows).to_csv(self.run / "manifest.csv", index=False)
        self.docs = pd.read_csv(self.run / "manifest.csv")
        (self.root / "cards").mkdir()
        self.assign = {"1front_blurred.jpg": "heldout", "2backside_scaled_up.jpg": "tuning"}
        self.images = []
        for name in self.assign:
            q = self.root / "cards" / name
            q.write_bytes(name.encode())
            self.images.append(q)
        pd.DataFrame([dict(file=q.name, sha256=freeze_record.sha256(q), split=self.assign[q.name])
                      for q in self.images]).to_csv(self.root / "images.csv", index=False)
        (self.root / "policy.py").write_text("RULE = 1\n", encoding="utf-8")
        self.record = self.root / "record.json"
        self.record.write_text(json.dumps(freeze_record.binding(self.run, ["policy.py"], "images.csv",
                                                                root=self.root)), encoding="utf-8")

    def verify(self):
        return self.fr.verify(self.record, self.run, root=self.root, images=self.images,
                              assignments=self.assign, documents=self.docs)

    def refused(self, text):
        with self.assertRaises(SystemExit) as caught:
            self.verify()
        self.assertIn(text, str(caught.exception))

    def test_unchanged_inputs_pass_and_report_the_data_evaluated(self):
        _, evaluated = self.verify()
        self.assertEqual((evaluated["images"], evaluated["documents"]), (2, 2))
        self.assertEqual(evaluated["splits"], {"heldout": 1, "tuning": 1})
        self.assertEqual(len(evaluated["images_sha256"]), 64)
        self.assertEqual(evaluated["model_sha256"], self.fr.sha256(self.run / "frozen_model.joblib"))

    def test_a_changed_model_is_refused(self):
        (self.run / "frozen_model.joblib").write_bytes(b"model-v2")
        self.refused("Model mismatch")

    def test_a_changed_policy_config_is_refused(self):
        cfg = json.loads((self.run / "frozen_config.json").read_text(encoding="utf-8"))
        cfg["selected"]["candidate"] = [0.62, 0.65, 0.58, 0.55, 0.15]
        (self.run / "frozen_config.json").write_text(json.dumps(cfg), encoding="utf-8")
        self.refused("Policy mismatch")

    def test_a_changed_or_reassigned_external_image_is_refused(self):
        self.images[0].write_bytes(b"different pixels")
        self.refused("not in the frozen image manifest")
        self.images[0].write_bytes(self.images[0].name.encode())
        self.assign["1front_blurred.jpg"] = "tuning"
        self.refused("different split")

    def test_changed_code_documents_and_legacy_records_are_refused(self):
        (self.root / "policy.py").write_text("RULE = 2\n", encoding="utf-8")
        self.refused("policy.py")
        (self.root / "policy.py").write_text("RULE = 1\n", encoding="utf-8")
        Path(self.docs.path[0]).write_text("tampered", encoding="utf-8")
        self.refused("manifest checksum")
        self.record.write_text(json.dumps({"code_sha256": {}}), encoding="utf-8")
        self.refused("legacy freeze record")
        self.record = None
        self.refused("--freeze-record is required")

    def test_both_entry_points_require_an_explicit_record(self):
        from unittest import mock
        import external_aadhaar
        import identity_controls
        out = self.root / "out"
        calls = {
            external_aadhaar: ["external_aadhaar.py", "--profile", "id-profile-2", "--cards", "all",
                               "--images", str(self.root / "cards"), "--run", str(self.run), "--output", str(out)],
            identity_controls: ["identity_controls.py", "--run", str(self.run), "--output", str(out)],
        }
        for module, argv in calls.items():
            with mock.patch.object(sys, "argv", argv), self.assertRaises(SystemExit) as caught:
                module.main()
            self.assertIn("--freeze-record is required", str(caught.exception), module.__name__)
            with mock.patch.object(sys, "argv", argv + ["--freeze-record", str(self.record)]), \
                    self.assertRaises(SystemExit) as caught:
                module.main()   # the record's code paths are relative to the temporary root, not the repo
            self.assertIn("Changed since the profile was frozen", str(caught.exception), module.__name__)
        self.assertFalse((out / "summary.json").exists())


class RevisionDigestTests(unittest.TestCase):
    """Runs from an uncommitted checkout record a source digest that a clone of the same content reproduces."""

    def test_digest_ignores_line_endings_and_tracks_content(self):
        from revision import source_manifest
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"configs").mkdir()
            (root/"model.py").write_bytes(b"x = 1\r\ny = 2\r\n")
            (root/"configs"/"final.yaml").write_bytes(b"seed: 1\n")
            windows = source_manifest(root)
            (root/"model.py").write_bytes(b"x = 1\ny = 2\n")
            self.assertEqual(source_manifest(root)["source_digest"], windows["source_digest"])
            self.assertEqual(windows["file_count"], 2)
            (root/"configs"/"final.yaml").write_bytes(b"seed: 2\n")
            self.assertNotEqual(source_manifest(root)["source_digest"], windows["source_digest"])


class Recorder(StubController):
    """Admits every stage except those in `deny` and logs (stage, critical, basic) for each request."""
    def __init__(self, deny=(), mode="normal"):
        super().__init__()
        self.deny, self.mode, self.log = set(deny), mode, []

    def admit(self, stage, critical=False, basic=False):
        self.log.append((stage, bool(critical), bool(basic)))
        return stage not in self.deny


def probe_pdf(path, pages):
    """pages: [("native", text) | ("scan", text) | ("blank_scan", "")]; scans are pixels only."""
    import io
    import fitz
    with fitz.open() as doc:
        for i, (kind, text) in enumerate(pages):
            page = doc.new_page(width=572, height=684)
            if kind == "native":
                page.insert_textbox(fitz.Rect(30, 35, 550, 650), text, fontsize=11, lineheight=1.45)
            else:
                sentences = [s.strip() + ("" if s.strip().endswith(".") else ".") for s in text.split(". ") if s.strip()]
                img = corpus._raster(sentences if kind == "scan" else [], 0, "clean", 7 + i)
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                page.insert_image(page.rect, stream=buf.getvalue())
        doc.save(path, garbage=2, deflate=True, no_new_id=True)
    return path


class RoutingBugRegressionTests(unittest.TestCase):
    """End to end through the real router (pipeline.run) with the frozen model and gates, real OCR:
    (a) an image-only page between native pages, (b) hidden worksheet evidence, (c) duplicate order."""
    STATEMENT_1 = ("Statement of account. Account holder: Example Entity. Statement period: 01/06/2024 to "
                   "30/06/2024. Opening balance: INR 2,30,000. Value date: 03/06/2024. Debit transaction: Clearing "
                   "transfer 540. Credit transaction: Deposit advice 820. Closing balance: INR 2,41,500.")
    STATEMENT_3 = ("Statement of account (continued). Value date: 21/06/2024. Debit transaction: NEFT transfer "
                   "1,200. Credit transaction: Salary credit 85,000. Opening balance: INR 2,30,000. Closing balance: "
                   "INR 2,41,500. This is a computer generated statement of account.")
    CONTRACT_SHEET = [("Contract", "Service agreement between the contracting parties"),
                      ("Contracting parties", "Example Entity and Demo Trust"),
                      ("Consideration", "INR 4,80,000 for the services"), ("Governing law", "India"),
                      ("Termination notice", "Thirty days in writing"), ("Effective date", "01/04/2024"),
                      ("Obligations", "Each party accepts the obligations, indemnity and arbitration clauses")]
    PASSPORT = ("Passport. Issuing authority: Demonstration Registry. Document holder: Fictional Citizen. Date of "
                "birth: 01/01/1990. Residential address: Illustration Lane, Sample District. Validity: 2031. Issued "
                "to the named holder for presentation to an authorised verifier.")

    @classmethod
    def setUpClass(cls):
        artifact = ROOT / "outputs" / "final_run" / "frozen_model.joblib"
        if not artifact.exists():
            raise unittest.SkipTest("frozen model not present")
        import joblib
        import yaml
        cls.model = joblib.load(artifact)
        frozen = json.loads((ROOT / "outputs" / "final_run" / "frozen_config.json").read_text(encoding="utf-8"))
        cls.candidate = frozen["selected"]["candidate"]
        cls.cfg = yaml.safe_load((ROOT / "configs" / "final.yaml").read_text(encoding="utf-8"))

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def route(self, paths, slots, controller=None, true_class="Bank Statement"):
        return run(rows_for(paths, slots, true_class), self.model, self.candidate, self.cfg,
                   controller=controller or Recorder(), deep_enabled=True)

    @staticmethod
    def stage(row, name):
        return next((t for t in json.loads(row.stages) if t["stage"] == name), None)

    # (a) mixed PDF -------------------------------------------------------------------------------------
    def test_unread_scanned_page_between_native_pages_is_read_and_the_conflict_referred(self):
        p = probe_pdf(self.dir / "packet.pdf", [("native", self.STATEMENT_1), ("scan", CONTRACT_1),
                                                ("native", self.STATEMENT_3)])
        self.assertEqual(extract.native(p)["raster_index"], [1])
        ctl = Recorder()
        r = self.route([p], ["general"], ctl).iloc[0]
        self.assertEqual((r.predicted_class, r.review_reason), ("REVIEW", "mixed_primary_documents"))
        trace = json.loads(r.page_trace)
        self.assertEqual([(t["stage"], t["page"], t["cached"]) for t in trace], [("fast", 2, False)])
        self.assertTrue(trace[0]["reason"].startswith("page check"))
        self.assertGreater(trace[0]["chars"], 50)
        self.assertEqual((int(r.fast_pages), int(r.page_check_pages)), (1, 1))     # charged once ...
        self.assertGreater(r.fast_seconds, 0.)                                      # ... with its seconds
        self.assertEqual(ctl.log, [("fast", False, True)])                          # admitted as basic handling
        check = self.stage(r, "page_check")
        self.assertEqual((check["outcome"], check["reads"]["selected"]), ("conflict", [2]))
        self.assertIn("Legal Contract", [p["cls"] for p in check["page_primaries"] if p["page"] == 2])

    def test_refused_page_check_goes_to_review_with_its_reason(self):
        p = probe_pdf(self.dir / "packet.pdf", [("native", self.STATEMENT_1), ("scan", CONTRACT_1),
                                                ("native", self.STATEMENT_3)])
        r = self.route([p], ["general"], Recorder(deny={"fast"})).iloc[0]
        self.assertEqual((r.predicted_class, r.review_reason), ("REVIEW", "budget_page_check"))
        self.assertEqual((int(r.fast_pages), json.loads(r.page_trace)), (0, []))
        self.assertEqual(self.stage(r, "page_check")["outcome"], "refused")

    def test_page_check_controls(self):
        conflict = native_pdf(self.dir / "native.pdf", [self.STATEMENT_1, CONTRACT_1, self.STATEMENT_3])
        blank = probe_pdf(self.dir / "blank.pdf", [("native", self.STATEMENT_1), ("blank_scan", ""),
                                                   ("native", self.STATEMENT_3)])
        schedule = probe_pdf(self.dir / "schedule.pdf", [("native", CONTRACT_1), ("scan", FEE_SCHEDULE),
                                                         ("native", CONTRACT_2)])
        a = self.route([conflict], ["general"]).iloc[0]
        self.assertEqual((a.predicted_class, a.review_reason, int(a.fast_pages)), ("REVIEW", "mixed_primary_documents", 0))
        b = self.route([blank], ["general"]).iloc[0]
        self.assertEqual((b.predicted_class, b.review_reason), ("Bank Statement", ""))
        self.assertEqual([(t["page"], t["chars"]) for t in json.loads(b.page_trace)], [(2, 0)])
        c = self.route([schedule], ["general"], true_class="Legal Contract").iloc[0]
        self.assertEqual((c.predicted_class, c.review_reason), ("Legal Contract", ""))
        self.assertEqual(int(c.page_check_pages), 1)
        self.assertEqual(self.stage(c, "page_check")["outcome"], "consistent")

    def test_page_check_is_bounded_and_logs_unverified_pages(self):
        p = probe_pdf(self.dir / "long.pdf", [("native", self.STATEMENT_1)] + [("blank_scan", "")] * 5
                      + [("native", self.STATEMENT_3)])
        r = run(rows_for([p], ["general"]), FakeModel("Bank Statement"), CANDIDATE, dict(CFG, page_check={"max_reads": 2}),
                controller=Recorder()).iloc[0]
        check = self.stage(r, "page_check")
        self.assertEqual(int(r.page_check_pages), 2)
        self.assertEqual(len(check["reads"]["selected"]) + len(check["reads"]["unverified"]), 5)
        self.assertEqual(check["reads"]["selected"], [2, 4])        # interior order: page 2, the middle page
        extra = run(rows_for([p], ["general"]), FakeModel("Bank Statement"), CANDIDATE,
                    dict(CFG, page_check={"max_reads": 2}, mode_verification={"extra": {"page_check_reads": 4}}),
                    controller=Recorder(mode="extra")).iloc[0]
        self.assertEqual(int(extra.page_check_pages), 4)            # budget slack buys a deeper check

    # (b) hidden worksheet evidence -----------------------------------------------------------------------
    def workbook(self, name, visible, hidden=None, state="hidden"):
        from openpyxl import Workbook
        wb = Workbook()
        wb.active.title = "Intake"
        for row in visible:
            wb.active.append(list(row))
        if hidden:
            sheet = wb.create_sheet("Notes")
            for row in hidden:
                sheet.append(list(row))
            sheet.sheet_state = state
        path = self.dir / name
        wb.save(path)
        return path

    def test_hidden_and_very_hidden_sheets_never_support_acceptance(self):
        note = [("File received for processing.",)]
        for state in ("hidden", "veryHidden"):
            p = self.workbook(f"{state}.xlsx", note, self.CONTRACT_SHEET, state)
            rec = extract.native(p)
            self.assertEqual((rec["hidden_parts"], len(rec["pages"])), (1, 1), state)
            self.assertNotIn("governing law", " ".join(rec["pages"]).lower(), state)
            r = self.route([p], ["general"], true_class="Loan Application Form").iloc[0]
            self.assertEqual(r.predicted_class, "REVIEW", state)
            self.assertEqual(int(r.native_hidden_parts), 1)
        control = self.route([self.workbook("note.xlsx", note)], ["general"], true_class="Loan Application Form").iloc[0]
        self.assertEqual(control.predicted_class, "REVIEW")
        genuine = self.route([self.workbook("contract.xlsx", self.CONTRACT_SHEET)], ["general"],
                             true_class="Legal Contract").iloc[0]
        self.assertEqual((genuine.predicted_class, genuine.review_reason, int(genuine.native_hidden_parts)),
                         ("Legal Contract", "", 0))

    def test_hidden_slide_is_not_evidence(self):
        from pptx import Presentation
        from pptx.util import Inches
        deck = Presentation()
        for text in ("File received for processing.", "Service agreement. Governing law: India."):
            slide = deck.slides.add_slide(deck.slide_layouts[6])
            slide.shapes.add_textbox(Inches(.5), Inches(.5), Inches(8), Inches(2)).text_frame.text = text
        deck.slides[1]._element.set("show", "0")
        path = self.dir / "deck.pptx"
        deck.save(path)
        rec = extract.native(path)
        self.assertEqual((rec["pages"], rec["hidden_parts"]), (["File received for processing."], 1))

    # (c) duplicate order -----------------------------------------------------------------------------------
    def test_identical_bytes_under_different_names_get_one_extraction_and_one_outcome_in_both_orders(self):
        text = "\n".join([self.STATEMENT_1, self.STATEMENT_3])
        names = [self.dir / "statement.txt", self.dir / "statement.pdf", self.dir / "statement.csv"]
        for p in names:
            p.write_text(text, encoding="utf-8")
        records = [extract.native(p) for p in names]
        self.assertTrue(all(r == records[0] for r in records))                    # bytes alone decide
        self.assertEqual(records[0]["content_type"], "text")
        outcomes = {}
        for order in ([0, 1], [1, 0], [2, 1, 0]):
            out = self.route([names[i] for i in order], ["general"] * len(order))
            self.assertEqual(out.s3_reads.tolist(), [1] + [0] * (len(order) - 1))  # one extraction per checksum
            self.assertEqual(len(out), len(order))                                 # one decision per original
            for i, (_, r) in zip(order, out.iterrows()):
                outcomes.setdefault(i, set()).add((r.predicted_class, r.review_reason))
        self.assertTrue(all(len(v) == 1 for v in outcomes.values()), outcomes)    # order-independent
        self.assertEqual(outcomes[1], {("Bank Statement", "")})

    def test_identical_credential_bytes_keep_slot_specific_labels_in_both_orders(self):
        import fitz
        a = self.dir / "passport.pdf"
        with fitz.open() as doc:
            doc.new_page().insert_textbox(fitz.Rect(36, 36, 560, 760), self.PASSPORT, fontsize=11)
            doc.save(a)
        b = self.dir / "passport_copy.pdf"
        b.write_bytes(a.read_bytes())
        expected = {"identity_check": "Proof of Identity", "residence_check": "Proof of Address"}
        for slots in (["identity_check", "residence_check"], ["residence_check", "identity_check"]):
            out = self.route([a, b], slots)
            self.assertEqual(out.s3_reads.tolist(), [1, 0])
            self.assertEqual(dict(zip(out.upload_context, out.predicted_class)), expected)



def load_script(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SplitIntegrityTests(unittest.TestCase):
    """Recovery-study splits are grouped by checksum, normalized text, near-duplicate skeleton, template family
    and derivative group; any group spanning two splits fails the build."""
    @classmethod
    def setUpClass(cls):
        cls.study = load_script("recovery_study")

    def manifest(self, rows):
        base = dict(template_family_id="t", group_id="g", path="p")
        return pd.DataFrame([dict(base, **r) for r in rows])

    def test_shared_content_text_or_skeleton_across_splits_is_an_overlap(self):
        s = self.study
        dev = [["Note to the verification desk.", "The customer's passport details will follow."]]
        same_words_other_id = [["Note to the verification desk.", "The customer's Aadhaar card details will follow."]]
        other = [["Internal memo.", "No document has been received yet."]]
        key = lambda pages: dict(source_text_sha256=s.normalized_text(pages), source_skeleton_sha256=s.skeleton(pages))
        rows = [dict(checksum="a", split="dev", group_id="g1", template_family_id="f1", **key(dev)),
                dict(checksum="b", split="holdout", group_id="g2", template_family_id="f2", **key(same_words_other_id))]
        found = s.split_overlap(self.manifest(rows))
        self.assertEqual(len(found), 1)
        self.assertTrue(any(k.startswith("skeleton:") for k in found[0]["linked_by"]))
        rows[1].update(**key(other))
        self.assertEqual(s.split_overlap(self.manifest(rows)), [])
        rows[1]["checksum"] = "a"                        # byte-identical file in another split
        self.assertEqual(len(s.split_overlap(self.manifest(rows))), 1)
        rows[1].update(checksum="b", group_id="g1")      # a derivative of a dev document
        self.assertEqual(len(s.split_overlap(self.manifest(rows))), 1)

    def test_original_study_exposure_is_detected_and_v2_is_clean(self):
        s = self.study
        v1, v2 = s.STUDIES["v1"] / "dataset" / "manifest.csv", s.STUDIES["v2"] / "dataset" / "manifest.csv"
        if not (v1.exists() and v2.exists()):
            self.skipTest("study datasets not present")
        old = s.check_split(s.STUDIES["v1"], "v1")
        self.assertEqual(old["holdout_unsafe_uploads_reusing_a_dev_or_val_source_text"], 16)
        self.assertEqual(old["exposed_holdout_groups"], ["unsafe-cover_note-5", "unsafe-cover_note-6"])
        new = s.check_split(s.STUDIES["v2"], "v2")
        self.assertEqual((new["overlapping_groups"], new["holdout_unsafe_uploads_reusing_a_dev_or_val_source_text"]),
                         ([], 0))



class ConflictModel:
    """A scan whose fast read carries a stray contract cue (a critical alert) and whose deep read does not."""
    def score(self, pages, context, fmt):
        noisy = any("governing law" in p.lower() for p in pages)
        return dict(pred="Credit Card Application", raw=.1, conf=.99, margin=.5, probs=[.99] * 15, quality=1.,
                    alerts=["Legal Contract"] if noisy else [], evidence=[{"page": 1, "text": "x"}], reason="",
                    candidate_evidence={})

    def adjudicate(self, *a, **k):
        raise AssertionError("not expected")


class ModeLeverTests(unittest.TestCase):
    """Verification depth by controller mode: extra mode buys a deep re-read before referral; gates unchanged."""
    FAST = ("Credit card application form for a domestic card with the requested limit, annual fee, applicant "
            "declaration and governing law clause printed in the footer area")
    DEEP = ("Credit card application form for a domestic card with the requested limit, annual fee, applicant "
            "declaration and consent to issue printed in the footer area")
    CFG = dict(CFG, mode_verification={"extra": {"rescue_deep_reads": 2}})

    def decide(self, mode, deny=()):
        from unittest import mock

        def fake(path, index, deep=False, **_):
            return self.DEEP if deep else self.FAST
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "scan.png"
            corpus._write(p, "png", [["placeholder"]], 0, "image_only", "clean", 1, "")
            with mock.patch("extract.ocr", side_effect=fake):
                ctl = Recorder(deny=deny, mode=mode)
                r = run(rows_for([p], ["general"], "Credit Card Application"), ConflictModel(), CANDIDATE, self.CFG,
                        controller=ctl).iloc[0]
        return r, ctl

    def test_extra_mode_rereads_before_referral_and_normal_mode_does_not(self):
        self.assertGreaterEqual(text_quality(self.FAST), .7)        # readable: the ordinary deep stage skips it
        normal, _ = self.decide("normal")
        self.assertEqual((normal.predicted_class, normal.review_reason, int(normal.deep_pages)),
                         ("REVIEW", "critical_conflict", 0))
        extra, ctl = self.decide("extra")
        self.assertEqual((extra.predicted_class, extra.review_reason), ("Credit Card Application", ""))
        trace = json.loads(extra.page_trace)
        self.assertEqual([(t["stage"], t["reason"]) for t in trace][-1],
                         ("deep", "extra verification: deep re-read before referral"))
        self.assertEqual(int(extra.deep_pages), 1)
        refused, _ = self.decide("extra", deny={"deep"})
        self.assertEqual((refused.predicted_class, refused.review_reason, int(refused.deep_pages)),
                         ("REVIEW", "critical_conflict", 0))       # a refused optional read changes nothing else


if __name__ == "__main__":
    unittest.main()
