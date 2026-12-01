"""Lazy local execution. Only a digest and length key reusable content work."""
from __future__ import annotations

import json
import re
from pathlib import Path
from time import perf_counter

import pandas as pd
import extract
from settings import CRITICAL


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


class ContentStore:
    """Fresh for each measured run. Optional parent enables explicitly labeled replays."""
    def __init__(self, parent=None):
        self.values = {} if parent is None else parent.values
        self.scores = {} if parent is None else parent.scores

    def load(self, key, func, *args):
        if key not in self.values:
            self.values[key] = timed(func, *args)
        return self.values[key]

    def native(self, row):
        return self.load((row.checksum, row.size_bytes, "native"), extract.native, Path(row.path))

    def pixels(self, row, i, deep):
        return self.load((row.checksum, row.size_bytes, i, deep), extract.ocr, Path(row.path), i, deep)


def policy(candidate, mode):
    ordinary, critical, final, quality, escalate = map(float, candidate)
    shift = {"lean": -.06, "normal": 0., "extra": .045}[mode]
    return dict(ordinary=min(.9999, max(.5, ordinary+shift)), critical=critical,
                final=final, quality=quality, escalate=escalate)


def run(rows, model, candidate, cfg, *, store=None, controller=None, mode="normal",
        cheap=False, deep_enabled=True, reuse_scores=False):
    store = store or ContentStore()
    charged, results = set(), []
    cumulative = 0.
    for idx, row in enumerate(rows.itertuples(index=False)):
        if controller:
            controller.begin(idx, row._asdict())
            mode = controller.mode
        op = policy(candidate, mode)
        group = (row.checksum, row.size_bytes)
        state = dict(s3_reads=0, native_seconds=0., fast_seconds=0., deep_seconds=0.,
                     decision_seconds=0., fast_pages=0, deep_pages=0, fast_visits=0,
                     deep_visits=0, mock_calls=0, mock_input_tokens=0, mock_output_tokens=0)
        started = perf_counter()
        work, transitions = [], []
        def charge(kind, key, elapsed):
            if key in charged:
                return False
            charged.add(key)
            state[kind+"_seconds"] += elapsed
            return True
        basic_ok = controller is None or getattr(controller,"base_admitted",True)
        record, nt = store.native(row) if basic_ok else ({"pages":[""],"error":"basic_capacity"},0.)
        state["s3_reads"] = int(basic_ok and charge("native", (*group, "native"), nt))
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
        is_visual = bool(record.get("visual") or row.format in {"jpg","png","tiff"})
        def competing():
            return any(a != s["pred"] for a in s["alerts"])
        def accepted():
            threshold = op["critical" if s["pred"] in CRITICAL else "ordinary"]
            return bool(s["evidence"] and not competing() and not s.get("reason") and s["conf"] >= threshold)
        def admit(stage, basic=False):
            critical = bool(s["alerts"] or s["pred"] in CRITICAL and s["evidence"] or
                            row.upload_context in {"identity_check","residence_check"})
            return controller is None or controller.admit(stage, critical, basic)
        def read_pixels(indices, deep, why, basic=False):
            kind = "deep" if deep else "fast"
            fresh = any((*group, i, deep) not in charged for i in indices)
            if fresh and not admit(kind, basic):
                return False
            visits = 0
            for i in indices:
                value, sec = store.pixels(row, i, deep)
                billed = charge(kind, (*group, i, deep), sec)
                visits += int(billed)
                state[kind+"_pages"] += int(billed)
                if text_quality(value) >= text_quality(pages[i]) and value.strip():
                    pages[i] = value
                work.append(dict(stage=kind, page=i+1, reason=why, cached=not billed,
                                 chars=len(value), seconds=sec if billed else 0.))
            state[kind+"_visits"] = int(visits>0 or state[kind+"_visits"]>0)
            return True
        weak = [i for i in ends if text_quality(pages[i]) < op["quality"]]
        # A usable first page does not certify a blank last page.
        if not reason and not cheap and is_visual and (weak or not accepted()):
            to_read = weak or ends
            route = "fast"
            # Unreadable boundary pages make this first OCR visit basic handling, not discretionary.
            if not read_pixels(to_read, False, "weak boundary or insufficient visual evidence", basic=bool(weak)):
                reason = "budget_fast"
            else:
                s = score()
                expansion = [i for i in interior(n) if not full[i].strip()]
                if expansion and (any(text_quality(pages[i]) < op["quality"] for i in ends) or not accepted()):
                    budget = max(0, cfg["max_fast_pages"]-len(to_read))
                    if budget and not read_pixels(expansion[:budget], False, "boundary blank, generic or inconclusive"):
                        reason = "budget_fast_interior"
                    s = score()
                trace("fast")
                reason = reason or s.get("reason") or ""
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
                    reason = s.get("reason") or ""
                else:
                    reason = "budget_deep"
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
        cpu = sum(state[k+"_seconds"] for k in ("native","decision","fast","deep"))
        overhead = max(0.,perf_counter()-started-cpu)
        state["decision_seconds"] += overhead
        cpu += overhead
        rates = cfg["rates"]
        cost = cpu*rates["cpu"]/3600 + state["s3_reads"]*rates["get_k"]/1000
        mock_cost = (state["mock_input_tokens"]*rates["input_m"]+state["mock_output_tokens"]*rates["output_m"])/1e6
        cumulative += cost
        obj = dict(original_object_id=row.original_object_id,document_id=row.document_id,
                   checksum=row.checksum,duplicate_group_id=row.duplicate_group_id, template_family_id=row.template_family_id,
                   format=row.format,scan_status=row.scan_status,upload_context=row.upload_context,
                   true_class=row.true_class,predicted_class="REVIEW" if reason else pred,
                   candidate_class=pred, review_reason=reason, route="review" if reason else route,
                   last_stage=route, mode=mode, ordinary_threshold=op["ordinary"],critical_threshold=op["critical"],
                   raw_confidence=s["raw"],calibrated_confidence=conf,margin=s["margin"],
                   evidence=json.dumps(evidence,ensure_ascii=False), alerts=json.dumps(s["alerts"]),
                   page_trace=json.dumps(work), stages=json.dumps(transitions,ensure_ascii=False),
                   cpu_seconds=cpu,t4_seconds=0.,a100_seconds=0.,llm_input_tokens=0,llm_output_tokens=0,
                   incremental_cost=cost,cumulative_cost=cumulative,simulated_api_cost=mock_cost,
                   content_cache_hit=not state["s3_reads"],**state)
        if controller:
            timeout = controller.finish(obj)
            if timeout:
                obj.update(route="review", predicted_class="REVIEW", review_reason=timeout)
        results.append(obj)
    return pd.DataFrame(results)
