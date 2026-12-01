"""Routing and accounting rules. Run from apm_part2/:  python -m unittest discover -s tests -v"""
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


if __name__ == "__main__":
    unittest.main()
