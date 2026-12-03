"""Lazy local execution. Only a digest and length key reusable content work."""
from __future__ import annotations

import json
import re
from pathlib import Path
from time import perf_counter

import pandas as pd
from PIL import Image

import extract
from settings import CRITICAL

IDENTITY = {"Proof of Identity", "Proof of Address"}
SLOT_UPLOADS = ("identity_check", "residence_check")
# Expected per-file failures: content that cannot be rendered (extract.RenderError, raised only around
# the decode/render library calls), an OCR engine error on one page (extract.OcrError), or content too
# large for memory. They become an explicit review outcome for that object and the batch continues.
# Native parsing already returns its decode failures as an "unreadable" result. Any other exception
# (KeyError, IndexError, ValueError, ... from our own code) is a programming error and is raised.
EXPECTED_FAILURES = (extract.RenderError, extract.OcrError, MemoryError, Image.DecompressionBombError)


class Failed:
    """A per-file failure, cached like a result so an identical upload is not retried (or re-billed)."""
    __slots__ = ("reason", "error")

    def __init__(self, reason, error):
        self.reason, self.error = reason, error

    def __repr__(self):
        return f"Failed({self.reason!r}, {self.error!r})"


def failure_reason(stage, exc):
    if isinstance(exc, (MemoryError, Image.DecompressionBombError)) or isinstance(
            exc.__cause__, (MemoryError, Image.DecompressionBombError)):
        return "resource_limit"
    if stage == "native":
        return "unreadable"
    return "render_failed" if isinstance(exc, extract.RenderError) else "ocr_failed"


def timed(fn, *args):
    start = perf_counter()
    value = fn(*args)
    return value, perf_counter() - start


def text_quality(text):
    words = re.findall(r"[A-Za-z]{2,}", text)
    if not words or re.search(r"(?i)generic cover|cover sheet|intentionally blank|separator page|document transmittal", text):
        return 0.
    letters = sum(map(len, words))
    return min(1., len(set(w.lower() for w in words)) / 12, letters / 62,
               1.55 * letters / max(len(text), 1))


def boundaries(n):
    return list(dict.fromkeys([0, n - 1])) if n else []


def interior(n):
    return [i for i in dict.fromkeys([1, n // 2, n - 2]) if 0 < i < n - 1]


def ocr_settings(deep=False, lang="eng", upright=False, threshold=None, recover=None):
    """Every OCR setting that can change the text, normalised. `upright` and `recover` act only in the
    deep pass; `recover` is the targeted second-pass recipe (id_recovery.py), None for every other read."""
    return (("lang", str(lang)), ("threshold", threshold), ("upright", bool(upright and deep)),
            ("recover", str(recover) if (recover and deep) else None))


DEFAULT_OCR = ocr_settings()


class ContentStore:
    """Fresh for each measured run. Optional parent enables explicitly labeled replays.

    The same key serves cache lookup, OCR admission, charging and the page trace: content digest,
    byte length, page, OCR stage and the OCR settings. Identical bytes read with identical settings
    share one result; different settings are separate work and are admitted and charged as such.
    """
    def __init__(self, parent=None):
        self.values = {} if parent is None else parent.values
        self.scores = {} if parent is None else parent.scores

    def load(self, key, func, *args, stage="ocr", **kwargs):
        """Run `func` once per key; an expected per-file failure is stored as Failed with the seconds
        it consumed, so the work is still charged and an identical upload gets the same outcome."""
        if key not in self.values:
            start = perf_counter()
            try:
                value = func(*args, **kwargs)
            except EXPECTED_FAILURES as exc:
                value = Failed(failure_reason(stage, exc), f"{type(exc).__name__}: {exc}"[:240])
            self.values[key] = (value, perf_counter() - start)
        return self.values[key]

    @staticmethod
    def native_key(row):
        return (row.checksum, row.size_bytes, "native")

    @staticmethod
    def ocr_key(row, page, deep, settings=DEFAULT_OCR):
        return (row.checksum, row.size_bytes, "ocr", int(page), "deep" if deep else "fast", tuple(settings))

    def native(self, row):
        record, seconds = self.load(self.native_key(row), extract.native, Path(row.path), stage="native")
        if isinstance(record, Failed):
            record = dict(extract._result([""], record.reason), failure=record.error)
        return record, seconds

    def ocr(self, row, key, record=None):
        """Content type and attachment source come from the native parse of the same bytes, so they
        are determined by the digest in the key and are not part of it."""
        _, _, _, page, stage, settings = key
        record = record or {}
        return self.load(key, extract.ocr, Path(row.path), page, stage == "deep",
                         content_type=record.get("content_type") or None, source=record.get("source"),
                         **dict(settings))

    def pixels(self, row, i, deep, settings=DEFAULT_OCR, record=None):
        value, seconds = self.ocr(row, self.ocr_key(row, i, deep, settings), record)
        return ("" if isinstance(value, Failed) else value), seconds


# Part 1 document-role precedence: a page of the second class can be a legitimate schedule or
# attachment of a document of the first class (a sale deed carries agreement clauses; a return
# carries its financial statements). Any other distinct primary document on a page is a bundle.
SUPPORTING = {
    ("Property & Collateral Documents", "Legal Contract"),
    ("Company Constitution & Board Resolution", "Legal Contract"),
    ("ITR", "Audited Financial Statements"),
    ("GST Registration / GST Return", "Audited Financial Statements"),
}
# A page counts as a primary document only with grounded evidence and this calibrated confidence on
# its own (fixed before looking at any held-out data; the critical early-accept gate of the policy).
PAGE_PRIMARY_CONF = .80


def page_primaries(model, texts, context, fmt):
    """Pages that, read alone, support a primary class: [(class, page, confidence)] and seconds used.
    Uses only text already extracted (native text or pages already OCR'd); reads nothing new."""
    found, seconds = [], 0.
    for i, text in enumerate(texts):
        if text_quality(text) < .35:
            continue   # covers, separators, blank or garbled pages
        s, sec = timed(model.score, [text], context, fmt)
        seconds += sec
        if s["evidence"] and s["conf"] >= PAGE_PRIMARY_CONF and not s.get("reason"):
            found.append((s["pred"], i, round(float(s["conf"]), 4)))
    return found, seconds


REFERRALS_FOR_NON_CREDENTIAL = {"missing_evidence", "unverified_mock_evidence", "below_acceptance_threshold",
                                "below_final_threshold", "credential_not_evidenced"}


def credential_reason(reason, pred, s):
    """Invariant for every route (native text, fast or deep OCR, recovery, mock adjudication): a Proof of
    Identity / Proof of Address decision needs the final text to qualify the document itself as a credential
    (model._page_status). Neither a high confidence, nor a known-purpose slot, nor another OCR pass stands in
    for that evidence. Referrals of documents that only name a credential get a reason that says why."""
    status = s.get("credential_status")
    if not reason and pred in IDENTITY and status != "evidenced":
        reason = "credential_not_evidenced"
    if reason in REFERRALS_FOR_NON_CREDENTIAL and (pred in IDENTITY or s["pred"] in IDENTITY):
        if status == "form":
            # An application or intake form, blank or filled in, is a form even if it carries ID values.
            reason = "application_form_not_credential"
        elif status in {"mentioned_only", "none"}:
            # Credential terms only as labels, blanks or prose (a checklist, a cover note, onboarding text),
            # or no credential named at all (an ID number in a note): the slot gives a purpose, not a credential.
            reason = "credential_not_evidenced"
    return reason


def policy(candidate, mode):
    ordinary, critical, final, quality, escalate = map(float, candidate)
    shift = {"lean": -.06, "normal": 0., "extra": .045}[mode]
    return dict(ordinary=min(.9999, max(.5, ordinary+shift)), critical=critical,
                final=final, quality=quality, escalate=escalate)


def run(rows, model, candidate, cfg, *, store=None, controller=None, mode="normal",
        cheap=False, deep_enabled=True, reuse_scores=False):
    store = store or ContentStore()
    # Optional OCR profile (id_profile.py); absent in the frozen config, so frozen runs are unchanged.
    profile = cfg.get("ocr_profile") or {}
    charged, results = set(), []
    cumulative = 0.
    for idx, row in enumerate(rows.itertuples(index=False)):
        if controller:
            controller.begin(idx, row._asdict())
            mode = controller.mode
        op = policy(candidate, mode)
        # Verification depth by controller mode (configs/final.yaml `mode_verification`, chosen on dev/val):
        # a mode may deepen credential evidence recovery and the page check. Absent entries keep the defaults.
        levers = (cfg.get("mode_verification") or {}).get(mode) or {}
        policy_er = levers.get("evidence_recovery", cfg.get("evidence_recovery")) or {}
        page_reads = max(1, int(levers.get("page_check_reads", (cfg.get("page_check") or {}).get("max_reads", 2))))
        state = dict(s3_reads=0, native_seconds=0., fast_seconds=0., deep_seconds=0.,
                     decision_seconds=0., fast_pages=0, deep_pages=0, fast_visits=0,
                     deep_visits=0, mock_calls=0, mock_input_tokens=0, mock_output_tokens=0,
                     recovery_pages=0, evidence_recovery_pages=0, evidence_recovery="", page_check_pages=0)
        started = perf_counter()
        work, transitions, failure, seen = [], [], {}, set()
        def charge(kind, key, elapsed):
            if key in charged:
                return False
            charged.add(key)
            state[kind+"_seconds"] += elapsed
            return True
        basic_ok = controller is None or getattr(controller,"base_admitted",True)
        record, nt = store.native(row) if basic_ok else ({"pages":[""],"error":"basic_capacity"},0.)
        state["s3_reads"] = int(basic_ok and charge("native", store.native_key(row), nt))
        if controller is not None and hasattr(controller, "observe"):
            controller.observe(record)   # what parsing revealed (e.g. raster PDF pages)
        full = record["pages"] or [""]
        n = len(full)
        ends = boundaries(n)
        pages = ["" for _ in full]
        for i in ends:
            pages[i] = full[i]
        if any(text_quality(pages[i]) < op["quality"] for i in ends):
            for i in interior(n):
                pages[i] = full[i]
        def score():
            key = (tuple(pages), row.upload_context, row.format)
            if reuse_scores:
                if key not in store.scores:
                    store.scores[key] = timed(model.score, pages, row.upload_context, row.format)
                result, sec = store.scores[key]
            else:
                result, sec = timed(model.score, pages, row.upload_context, row.format)
            state["decision_seconds"] += sec
            return result
        s = score()
        def trace(stage):
            transitions.append(dict(stage=stage, predicted=s["pred"], raw=s["raw"], calibrated=s["conf"],
                                    margin=s["margin"], alerts=s["alerts"], evidence=s["evidence"],
                                    quality=round(max(map(text_quality, pages), default=0), 4)))
        trace("native")
        route = "native"
        reason = record.get("error") or s.get("reason") or ""
        # Pixels exist when the bytes are a PDF or an image, whatever the upload is called: the declared
        # format is a per-original claim and must not decide what is read from shared content.
        is_visual = bool(record.get("visual"))
        def competing():
            return any(a != s["pred"] for a in s["alerts"])
        def accepted():
            threshold = op["critical" if s["pred"] in CRITICAL else "ordinary"]
            return bool(s["evidence"] and not competing() and not s.get("reason") and s["conf"] >= threshold)
        def admit(stage, basic=False):
            critical = bool(s["alerts"] or s["pred"] in CRITICAL and s["evidence"] or
                            row.upload_context in {"identity_check","residence_check"})
            return controller is None or controller.admit(stage, critical, basic)
        def settings_for(deep, recover=None):
            return ocr_settings(deep, profile.get("lang_by_slot", {}).get(row.upload_context, "eng"),
                                profile.get("upright_landscape", False),
                                profile.get("threshold_by_slot", {}).get(row.upload_context), recover)
        def read_pixels(indices, deep, why, basic=False, recover=None, append=False, counter=None):
            kind = "deep" if deep else "fast"
            settings = settings_for(deep, recover)
            counter = counter or ("recovery_pages" if recover else None)
            keys = [store.ocr_key(row, i, deep, settings) for i in indices]
            # Admission, charge and trace use the cache key itself, so new work is never free.
            if any(k not in charged for k in keys) and not admit(kind, basic):
                return False
            visits = 0
            for i, key in zip(indices, keys):
                value, sec = store.ocr(row, key, record)
                seen.add(key)
                billed = charge(kind, key, sec)
                visits += int(billed)
                state[kind+"_pages"] += int(billed)
                if counter:
                    state[counter] += int(billed)
                if isinstance(value, Failed):
                    # Keep the charge for the work done; stop reading this object; refer it explicitly.
                    failure.update(reason=value.reason, error=value.error, stage=kind, page=i+1)
                    work.append(dict(stage=kind, page=i+1, reason=why, cached=not billed, chars=0,
                                     seconds=sec if billed else 0., settings=dict(settings), failed=value.reason))
                    break
                if recover or append:
                    # A recovery read adds to the earlier reads instead of replacing them.
                    if value.strip() and value not in pages[i]:
                        pages[i] = f"{pages[i]}\n{value}" if pages[i].strip() else value
                elif text_quality(value) >= text_quality(pages[i]) and value.strip():
                    pages[i] = value
                work.append(dict(stage=kind, page=i+1, reason=why, cached=not billed,
                                 chars=len(value), seconds=sec if billed else 0., settings=dict(settings)))
            state[kind+"_visits"] = int(visits>0 or state[kind+"_visits"]>0)
            return True
        def recovery_candidates(policy_er):
            """Pages where one more read could find the missing credential evidence, best first, from
            signals available now (the text read so far and which reads were done):
            0 partial credential evidence (a credential name, label words or a value), not yet deep-read;
            1 a fast read too garbled to judge (below the quality floor: rotated or blurred);
            2 a page not read yet;
            3 partial evidence that a deep read did not complete: a sharpened re-read (policy recipe).
            Within a tier, stronger partial evidence and then better text come first. Skipped: pages with
            native text (an OCR read cannot add to it), pages read as blank, readable pages with no
            credential terms (a generic cover or an unrelated continuation), and form or request pages."""
            recipe_er, plain, fast = policy_er.get("recipe"), settings_for(True), settings_for(False)
            out = []
            for i in range(n):
                if full[i].strip():
                    continue
                text = pages[i]
                deep_read = store.ocr_key(row, i, True, plain) in seen
                any_read = deep_read or store.ocr_key(row, i, False, fast) in seen
                if any_read and not text.strip():
                    continue
                sig = model.page_signals(text, row.upload_context) if text.strip() else None
                if sig and sig["status"] in ("form", "requested"):
                    continue
                partial = bool(sig and (sig["named"] or sig["labels"] or sig["values"]))
                strength = 2 * sig["named"] + sig["labels"] + 2 * sig["values"] if sig else 0
                quality = text_quality(text)
                if not deep_read:
                    if partial:
                        tier, why = 0, "partial credential evidence"
                    elif text.strip() and quality < op["quality"]:
                        tier, why = 1, "fast read too garbled to judge"
                    elif not any_read:
                        tier, why = 2, "page not read yet"
                    else:
                        continue
                    out.append((tier, -strength, -quality, i, why, None))
                elif partial and recipe_er and store.ocr_key(row, i, True, settings_for(True, recipe_er)) not in seen:
                    out.append((3, -strength, -quality, i, "partial evidence after the deep read: sharpened re-read",
                                recipe_er))
            # order="first" (a comparison only): eligible pages in page order, ignoring the signals.
            order = (lambda t: t[3]) if policy_er.get("order") == "first" else (lambda t: t[:4])
            return [(i, why, rec) for *_, i, why, rec in sorted(out, key=order)]
        weak = [i for i in ends if text_quality(pages[i]) < op["quality"]]
        # A usable first page does not certify a blank last page.
        if not reason and not cheap and is_visual and (weak or not accepted()):
            to_read = weak or ends
            route = "fast"
            # Unreadable boundary pages make this first OCR visit basic handling, not discretionary.
            if not read_pixels(to_read, False, "weak boundary or insufficient visual evidence", basic=bool(weak)):
                reason = "budget_fast"
            elif failure:
                reason = failure["reason"]
            else:
                s = score()
                expansion = [i for i in interior(n) if not full[i].strip()]
                if expansion and (any(text_quality(pages[i]) < op["quality"] for i in ends) or not accepted()):
                    budget = max(0, cfg["max_fast_pages"]-len(to_read))
                    if budget and not read_pixels(expansion[:budget], False, "boundary blank, generic or inconclusive"):
                        reason = "budget_fast_interior"
                    s = score()
                trace("fast")
                reason = failure.get("reason") or reason or s.get("reason") or ""
        if not reason and not cheap and not accepted() and is_visual and deep_enabled:
            # More pixels can help missing evidence, degraded OCR, or unseen interior pages.
            unread = [i for i in interior(n) if not pages[i].strip()]
            poor = [i for i in range(n) if text_quality(pages[i]) < op["quality"]]
            selected = list(dict.fromkeys(unread + poor))[:cfg["max_deep_pages"]]
            if selected:
                route = "deep"
                if read_pixels(selected, True, "higher fidelity or unread interior evidence"):
                    s = score()
                    trace("deep")
                    reason = failure.get("reason") or s.get("reason") or ""
                else:
                    reason = "budget_deep"
        if (policy_er.get("max_reads") and not reason and not cheap and is_visual and deep_enabled
                and not accepted() and row.upload_context in SLOT_UPLOADS and hasattr(model, "page_signals")
                and s.get("credential_status") not in {"evidenced", "form"} and not s.get("credential_requested")
                and (s["pred"] in IDENTITY or s.get("credential_status") == "mentioned_only")):
            # Credential evidence recovery: a known-purpose upload that may be a credential but whose text
            # does not yet qualify it. Readable words do not mean a legible holder, address or issuer field,
            # so the trigger is the missing evidence, not text quality. Pages are ranked by runtime signals
            # (recovery_candidates); each read is admitted, cached and charged like any deep read, traced,
            # and the loop stops once the text qualifies. The final gate (credential_reason) is unchanged.
            before, attempts, outcome = s.get("credential_status"), [], "not_recovered"
            for _ in range(int(policy_er["max_reads"])):
                ranked = recovery_candidates(policy_er)
                if not ranked:
                    outcome = outcome if attempts else "no_candidate_page"
                    break
                i, why, recipe_er = ranked[0]
                route = "deep"
                admitted = read_pixels([i], True, f"credential evidence recovery: {why}", recover=recipe_er,
                                       append=True, counter="evidence_recovery_pages")
                attempts.append(dict(page=i+1, why=why, recover=recipe_er, admitted=admitted,
                                     candidates=len(ranked)))
                if not admitted:
                    reason, outcome = "budget_evidence_recovery", "budget"
                    break
                if failure:
                    reason, outcome = failure["reason"], "failed"
                    break
                s = score()
                attempts[-1]["credential_status"] = s.get("credential_status")
                if s.get("credential_status") == "evidenced":
                    outcome = "recovered"
                    break
            state["evidence_recovery"] = outcome
            transitions.append(dict(stage="evidence_recovery", before=before, after=s.get("credential_status"),
                                    outcome=outcome, attempts=attempts))
            trace("evidence_recovery")
            reason = reason or s.get("reason") or ""
        recipe = profile.get("recover_by_slot", {}).get(row.upload_context)
        if (recipe and not reason and not cheap and is_visual and deep_enabled and not accepted()
                and not s["evidence"]):
            # Opt-in targeted second pass (id_recovery.py): an identity/address upload that is still
            # without grounded evidence after the fast and deep stages gets one sharpened read of its
            # boundary pages.
            route = "deep"
            targets = list(ends)[:cfg["max_deep_pages"]]
            if read_pixels(targets, True, "targeted recovery: no credential evidence after deep read",
                           recover=recipe):
                s = score()
                trace("recovery")
                reason = failure.get("reason") or s.get("reason") or ""
            else:
                reason = "budget_deep"
        rescue = int(levers.get("rescue_deep_reads", 0))
        if rescue and not reason and not cheap and is_visual and deep_enabled and not accepted():
            # Spend-more lever (a controller mode with budget slack): before a scanned object is referred or
            # adjudicated, deep-read the pages that only had a fast read (lowest text quality first). The
            # rescored object still has to pass every gate; a refused read simply leaves it on its way to review.
            plain = settings_for(True)
            targets = sorted((i for i in range(n) if not full[i].strip() and pages[i].strip()
                              and store.ocr_key(row, i, True, plain) not in seen),
                             key=lambda i: (text_quality(pages[i]), i))[:rescue]
            if targets and read_pixels(targets, True, "extra verification: deep re-read before referral"):
                route = "deep"
                s = score()
                trace("rescue")
                reason = failure.get("reason") or s.get("reason") or ""
        pred, conf = s["pred"], s["conf"]
        evidence = s["evidence"]
        if not reason and not accepted():
            if not cheap and max(map(text_quality,pages))>=.35 and s["raw"] >= op["escalate"]:
                if admit("mock"):
                    route = "mock"
                    adj, sec = timed(model.adjudicate,pages,row.upload_context,row.format,s,mode)
                    state["decision_seconds"] += sec
                    state.update(mock_calls=1,mock_input_tokens=adj["input_tokens"],mock_output_tokens=adj["output_tokens"])
                    pred, conf, evidence = adj["pred"], adj["conf"], adj["evidence"]
                    transitions.append(dict(stage="mock",predicted=pred,calibrated=conf,evidence=evidence,
                                            verified=adj["verified"]))
                    if not adj["verified"] or not evidence:
                        reason = "unverified_mock_evidence"
                    elif any(a != pred for a in s["alerts"]):
                        reason = "critical_conflict"
                    elif conf < max(op["final"],op["critical"] if pred in CRITICAL else 0):
                        reason = "below_final_threshold"
                else:
                    reason = "budget_mock"
            elif competing():
                reason = "critical_conflict"
            elif not evidence:
                reason = "missing_evidence"
            else:
                reason = "below_acceptance_threshold"
        reason = credential_reason(reason, pred, s)
        newly_read, check_log = False, None
        if not reason and n > 1:
            # Page check, step 1: an object about to be accepted may still have pages nobody has read -
            # raster pages without native text that no OCR stage visited (an image-only page between two
            # native pages, the rest of a long scan). Any of them could be a second primary document, so up
            # to `page_reads` of them (interior first) get a fast OCR read, admitted, charged and traced like
            # any other. This is basic handling: an object cannot be accepted as one document unseen. If the
            # read is refused, the object goes to review with that reason. Pages past the bound are logged.
            raster = set(record.get("raster_index") or [])
            read_pages = {k[3] for k in seen}
            order = list(dict.fromkeys(interior(n) + list(range(n))))
            unread = [i for i in order if i in raster and not full[i].strip() and i not in read_pages]
            check, unverified = unread[:page_reads], unread[page_reads:]
            if check:
                why = "page check: unread page could hold another primary document"
                if cheap:
                    reason = "page_check_not_run"
                elif not read_pixels(check, False, why, basic=True, counter="page_check_pages"):
                    reason = "budget_page_check"
                elif failure:
                    reason = failure["reason"]
                else:
                    newly_read = True
            check_log = dict(selected=[i + 1 for i in check], unverified=[i + 1 for i in unverified],
                             outcome=("refused" if reason == "budget_page_check" else
                                      "not_run" if reason == "page_check_not_run" else
                                      "failed" if reason else "read" if check else "nothing_unread"))
            if reason:
                transitions.append(dict(stage="page_check", outcome=check_log["outcome"], reads=check_log,
                                        page_primaries=[]))
        if not reason and n > 1:
            # Step 2: read every page's extracted text (native or OCR) on its own before accepting.
            # A distinct primary document with no precedence rule is a bundle, not a schedule.
            texts = [pages[i] or full[i] for i in range(n)]
            found, sec = page_primaries(model, texts, row.upload_context, row.format)
            state["decision_seconds"] += sec
            others = sorted({c for c, _, _ in found if c != pred and (pred, c) not in SUPPORTING})
            outcome = "consistent"
            if len(others) == 1 and (others[0], pred) in SUPPORTING and route != "mock":
                # The page's class takes precedence (e.g. a valuation report inside an agreement):
                # rescore on every page and accept only if the document now carries that class.
                pages[:] = texts
                s = score()
                trace("precedence")
                if s["pred"] == others[0] and accepted():
                    pred, conf, evidence = s["pred"], s["conf"], s["evidence"]
                    outcome = "precedence"
                else:
                    reason, outcome = "mixed_primary_documents", "conflict"
            elif others:
                reason, outcome = "mixed_primary_documents", "conflict"
            if outcome == "consistent" and newly_read and route != "mock":
                # Step 3: the pages read in step 1 hold no other primary document on their own; the whole
                # object, rescored with them, must still be accepted with the same label.
                s = score()
                trace("page_check_rescore")
                if s["pred"] != pred:
                    reason, outcome = "mixed_primary_documents", "conflict_after_read"
                elif not accepted():
                    reason = ("critical_conflict" if competing() else "missing_evidence" if not s["evidence"]
                              else "below_acceptance_threshold")
                    outcome = "not_accepted_after_read"
                else:
                    conf, evidence = s["conf"], s["evidence"]
            transitions.append(dict(stage="page_check", outcome=outcome, reads=check_log,
                                    page_primaries=[dict(cls=c, page=i+1, conf=p) for c, i, p in found]))
            reason = credential_reason(reason, pred, s)
        cpu = sum(state[k+"_seconds"] for k in ("native","decision","fast","deep"))
        overhead = max(0.,perf_counter()-started-cpu)
        state["decision_seconds"] += overhead
        cpu += overhead
        rates = cfg["rates"]
        cost = cpu*rates["cpu"]/3600 + state["s3_reads"]*rates["get_k"]/1000
        mock_cost = (state["mock_input_tokens"]*rates["input_m"]+state["mock_output_tokens"]*rates["output_m"])/1e6
        cumulative += cost
        decided = "REVIEW" if reason else pred
        obj = dict(original_object_id=row.original_object_id,document_id=row.document_id,
                   checksum=row.checksum,duplicate_group_id=row.duplicate_group_id, template_family_id=row.template_family_id,
                   format=row.format,scan_status=row.scan_status,upload_context=row.upload_context,
                   true_class=row.true_class,predicted_class=decided,
                   candidate_class=pred, review_reason=reason, route="review" if reason else route,
                   # The routing policy's own decision, kept apart from simulated lease timeouts.
                   policy_predicted_class=decided, policy_review_reason=reason, lease_timeout_applied=False,
                   last_stage=route, mode=mode, ordinary_threshold=op["ordinary"],critical_threshold=op["critical"],
                   raw_confidence=s["raw"],calibrated_confidence=conf,margin=s["margin"],
                   evidence=json.dumps(evidence,ensure_ascii=False), alerts=json.dumps(s["alerts"]),
                   page_trace=json.dumps(work), stages=json.dumps(transitions,ensure_ascii=False),
                   native_pages=n, native_raster_pages=int(record.get("raster_pages", 0)),
                   native_hidden_parts=int(record.get("hidden_parts", 0)),
                   content_source=record.get("source", "file"), content_type=record.get("content_type", ""),
                   processing_error=failure.get("error") or record.get("failure", ""),
                   cpu_seconds=cpu,t4_seconds=0.,a100_seconds=0.,llm_input_tokens=0,llm_output_tokens=0,
                   incremental_cost=cost,cumulative_cost=cumulative,simulated_api_cost=mock_cost,
                   content_cache_hit=not state["s3_reads"],**state)
        if controller:
            timeout = controller.finish(obj)
            if timeout:
                obj.update(route="review", predicted_class="REVIEW", review_reason=timeout,
                           lease_timeout_applied=True)
        results.append(obj)
    return pd.DataFrame(results)
