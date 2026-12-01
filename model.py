"""Local content classifier, critical-class screens, and a bounded adjudication simulator.

Only visible page text, page count, format, and a validated submission slot enter
the features. Labels are read separately by the supervised fitting routines.
Page numbers in evidence and adjudication requests are one-based.
"""
from __future__ import annotations

import json
import math
import re
import unicodedata

import numpy as np
from scipy.optimize import minimize_scalar
from scipy.sparse import csr_matrix, hstack
from scipy.special import expit, logsumexp, softmax
from scipy.stats import beta
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression

from settings import CLASSES, CRITICAL


# Domain concepts, independent of document identity and generator metadata.
# One hit per concept is retained. Multiple matches of a single phrase on a
# page do not manufacture corroboration.
PATTERNS = (
    (r"opening balance", r"closing balance", r"account statement|statement of account",
     r"debit.{0,15}credit|credit.{0,15}debit", r"value date|transaction date|transaction ledger",
     r"account number|account no\b|account holder", r"running balance|withdrawals?|deposits?"),
    (r"governing law|jurisdiction", r"consideration", r"termination|terminate",
     r"contractual|service agreement|services agreement|agreement for|agreement between",
     r"indemnif\w+|indemnity", r"obligations|counterparties|contracting parties",
     r"dispute resolution|arbitration|confidentiality"),
    (r"aadhaa?r|adhar\b", r"passport", r"driv(?:er.s|ers|ing) licen[cs]e", r"permanent account number|pan card",
     r"identity card|identity credential|voter id", r"issuing authority|issuing office", r"date of birth|place of birth"),
    (r"aadhaa?r|adhar\b", r"passport", r"driv(?:er.s|ers|ing) licen[cs]e", r"identity card|voter id",
     r"address certificate|residence certificate|utility bill", r"issuing authority|issuing office", r"date of birth|place of birth"),
    (r"loan application|application for (?:a )?loan", r"principal (?:amount )?requested|requested principal",
     r"repayment tenure|repayment term|repayment schedule", r"loan purpose|purpose of (?:the )?loan",
     r"loan amount|amount of loan|loan tenure", r"borrower|co-applicant", r"interest rate|instalments?|installments?"),
    (r"pay\s?slip|salary slip|pay advice|payroll", r"net pay|net salary|take.home pay",
     r"gross earnings|gross pay|gross salary", r"basic pay|basic salary", r"employee", r"allowances?|deductions?", r"provident fund"),
    (r"itr[ -]?[1-7v]\b|income[ -]?tax return", r"assessment year", r"taxable income|total income",
     r"acknowledg[e]?ment", r"tax deducted|tax payable|tax paid", r"verification of return|filing status"),
    (r"sale deed|conveyance deed|title deed|valuation report", r"survey (?:number|no\b)|cadastral",
     r"encumbrance", r"market value|valued at|valuation of", r"property title|title instrument|title to",
     r"parcel|land registry|plot (?:number|no\b)|survey parcel", r"mortgag\w+|collateral|immovable property"),
    (r"card application|application for (?:a )?(?:credit )?card", r"requested card|card requested|card variant",
     r"credit limit requested|requested (?:credit )?limit|proposed (?:credit )?limit",
     r"card preference|card type|card programme|card program", r"supplementary card|add.on card", r"applicant declaration"),
    (r"billing (?:cycle|period)|statement cycle", r"minimum (?:amount |payment )?(?:due|payable)",
     r"credit limit", r"payment due date|payment due by", r"card statement|cardmember statement",
     r"total amount due|previous amount due|outstanding balance", r"available credit|finance charges?"),
    (r"\b(?:class|standard|grade|std\.?)\s*(?:x|10|tenth)\b|\b10th\b|\bsslc\b",
     r"(?<!senior )(?<!higher )secondary school examination|matriculation",
     r"marks (?:obtained|secured)|marksheet|marks sheet|subject.{0,12}marks|examination|certificate of marks"),
    (r"\b(?:class|standard|grade|std\.?)\s*(?:xii|12|twelfth)\b|\b12th\b|\bhsc\b",
     r"senior (?:secondary |school )|higher secondary|intermediate examination",
     r"marks (?:obtained|secured)|marksheet|marks sheet|subject.{0,12}marks|examination|certificate of marks"),
    (r"board resolution|board of directors", r"memorandum of association|articles of association",
     r"resolved (?:that|further)|resolution (?:passed|adopted)", r"certificate of incorporation|incorporation number",
     r"quorum|minutes of (?:the )?(?:board|meeting)", r"objects clause|registered office|authorised share capital"),
    (r"gstr[ -]?[1-9][a-z]?\b|gst reg[ -]?06", r"gstin|goods and services tax",
     r"output tax|input tax credit", r"taxable supplies|outward supplies", r"gst registration|gst return",
     r"cgst|sgst|igst"),
    (r"independent auditor|auditor.s report|auditors? opinion|audit opinion|audited by|audit reference",
     r"balance sheet|statement of financial position", r"profit and loss|profit or loss|income statement",
     r"reporting period|year ended|financial year|as at|fiscal year", r"cash flows?",
     r"true and fair|fairly present|fair presentation", r"statutory audit|financial statements?"),
)
REGEX = [[re.compile(s, re.I) for s in phrases] for phrases in PATTERNS]
CRIT_IDX = [CLASSES.index(c) for c in CRITICAL]
FORMATS = ("pdf", "jpg", "tiff", "docx", "png", "eml", "xlsx", "txt", "pptx", "csv")
SLOTS = {"identity_check": 2, "residence_check": 3}


def _pages(items):
    return [re.sub(r"\s+", " ", unicodedata.normalize("NFKC", str(x or ""))).strip()[:4200]
            for x in list(items or [])[:30]] or [""]


def _signature(pages, context, fmt):
    pages = _pages(pages)
    # Domain regexes inspect text a page at a time, preserving verified spans.
    hit_lists, grounded, magnitudes = [], [], []
    for ci, patterns in enumerate(REGEX):
        hits = {}
        for j, pattern in enumerate(patterns):
            for pg, line in enumerate(pages):
                match = pattern.search(line)
                if match:
                    hits[j] = {"page": pg + 1, "text": match.group(), "start": match.start(), "end": match.end()}
                    break
        meaningful = len(hits) >= 2
        if ci in (2, 3):
            meaningful = bool(set(hits) & set(range(5))) and context in SLOTS and SLOTS[context] == ci
        elif ci in (10, 11):
            meaningful = 0 in hits or 1 in hits
        elif ci == 14:
            meaningful = (0 in hits or 5 in hits) and (1 in hits or 2 in hits) and 3 in hits
        elif ci == 7:
            meaningful = bool({0, 1, 2, 5, 6} & hits.keys()) and len(hits) >= 2
        elif ci == 12:
            meaningful = bool({0, 1, 2, 3} & hits.keys()) and len(hits) >= 2
        elif ci == 8:
            meaningful = bool({0, 1, 2, 3, 4} & hits.keys()) and len(hits) >= 2
        hit_lists.append(hits)
        grounded.append(meaningful)
        magnitudes.append(min(len(hits), 5) / 5)
    # These are document-role precedence rules in the approved taxonomy.
    if grounded[7] or grounded[12]:
        grounded[1] = False
    if grounded[6] or grounded[13]:
        # A filing takes precedence over its financial schedules only when the
        # primary filing identifier is actually present.
        if (0 in hit_lists[6] or 0 in hit_lists[13]) and (1 in hit_lists[6] or 1 in hit_lists[13]):
            grounded[14] = False
    if grounded[8] and (0 in hit_lists[8] or 2 in hit_lists[8]) and 1 not in hit_lists[9]:
        grounded[9] = False
    if 0 in hit_lists[11] or 1 in hit_lists[11]:
        if 0 not in hit_lists[10]:
            grounded[10] = False
    text = " ".join(pages)[:14000]
    n = len(text)
    quality = min(1., sum(c.isalnum() for c in text) / 125) * min(
        1., len(re.findall(r"[A-Za-z]{3,}", text)) / 13
    )
    context = context if context in SLOTS else "general"
    key_features = ([2.8 * v for v in grounded] + magnitudes
                    + [float(context == k) * 1.4 for k in SLOTS]
                    + [float(str(fmt).lower() == k) * .12 for k in FORMATS]
                    + [min(len(pages), 8) / 8, min(n, 1800) / 1800,
                       min(1., len(re.findall(r"\d{2,}", text)) / 9), quality])
    return text or " ", hits_to_spans(hit_lists), grounded, key_features, quality


def hits_to_spans(hit_lists):
    return [list(hit.values()) for hit in hit_lists]


def _records(rows):
    rows = rows.to_dict("records") if hasattr(rows, "to_dict") else list(rows)
    return [(r["pages"], str(r.get("upload_context", "")), str(r["format"]), CLASSES.index(r["true_class"])) for r in rows]


def _one_sided_lower(success, total, alpha=.05):
    return float(beta.ppf(alpha, success, total - success + 1)) if success else 0.


def _platt(features, outcomes):
    """Regularized logistic calibration; Jeffreys smoothing if a class is absent."""
    y = np.asarray(outcomes, dtype=int)
    if len(np.unique(y)) < 2:
        return {"p": float((sum(y) + .5) / (len(y) + 1))}
    fit = LogisticRegression(C=2., max_iter=500).fit(np.asarray(features), y)
    return {"coef": fit.coef_[0].tolist(), "intercept": float(fit.intercept_[0])}


def _apply(cal, features):
    if "p" in cal:
        return np.full(np.asarray(features).shape[:-1], cal["p"])
    return expit(np.asarray(features) @ cal["coef"] + cal["intercept"])


class Model:
    @classmethod
    def fit(cls, dev_records, cal_records):
        self = cls()
        dev, cal = _records(dev_records), _records(cal_records)
        if not cal or set(r[3] for r in dev) != set(range(len(CLASSES))):
            raise ValueError("Development must contain every class; calibration cannot be empty")
        ds = [_signature(*r[:3]) for r in dev]
        cs = [_signature(*r[:3]) for r in cal]
        self.word = TfidfVectorizer(ngram_range=(1, 2), max_features=16000, sublinear_tf=True, strip_accents="unicode")
        self.char = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), max_features=28000, sublinear_tf=True)
        self.word.fit(d[0] for d in ds)
        self.char.fit(d[0] for d in ds)
        x, xc = self._vectors(ds), self._vectors(cs)
        y = np.asarray([r[3] for r in dev])
        yc = np.asarray([r[3] for r in cal])
        self.local = LogisticRegression(C=4., class_weight="balanced", max_iter=600, solver="lbfgs").fit(x, y)
        logits = self.local.decision_function(xc)
        result = minimize_scalar(
            lambda t: float(np.mean(logsumexp(logits/t, axis=1) - logits[np.arange(len(yc)), yc]/t)),
            bounds=(.15, 6.), method="bounded",
        )
        self.temperature = float(result.x)
        heads = [LogisticRegression(C=1.5, class_weight="balanced", max_iter=350, solver="liblinear")
                 .fit(x, y == ci) for ci in CRIT_IDX]
        self.head_coef = np.stack([h.coef_[0] for h in heads])
        self.head_intercept = np.array([h.intercept_[0] for h in heads])
        binary_logits = xc @ self.head_coef.T + self.head_intercept
        self.binary_cal, self.cutoffs, screen_info = [], [], {}
        for j, ci in enumerate(CRIT_IDX):
            truth = yc == ci
            calibration = _platt(binary_logits[:,j,None], truth)
            probability = _apply(calibration, binary_logits[:,j,None])
            positives = int(truth.sum())
            # Prefer the Part 1 lower-bound criterion. If support cannot certify
            # it, report a provisional empirical high-sensitivity operating point.
            candidates = []
            for cutoff in (.025, .05, .1, .2, .35, .50, .65, .8, .9):
                alerted = probability >= cutoff
                tp = int((alerted & truth).sum())
                sensitivity = tp / positives if positives else 0.
                candidates.append((cutoff, sensitivity, _one_sided_lower(tp, positives),
                                   int((alerted & ~truth).sum())))
            certified = [row for row in candidates if row[2] >= .98]
            eligible = certified or [row for row in candidates if row[1] >= .98]
            selected = eligible[-1] if eligible else (0., 1. if positives else 0., _one_sided_lower(positives, positives), int((~truth).sum()))
            # Numerical margins avoid separating equivalent observations between
            # batch and single-row BLAS paths.
            self.cutoffs.append(float(selected[0]))
            self.binary_cal.append(calibration)
            screen_info[CLASSES[ci]] = dict(threshold=selected[0], sensitivity=selected[1],
                one_sided_95_lower=selected[2], false_positives=selected[3], positives=positives,
                certified_at_098=bool(certified))
        self.mock_cal = {"p": .5}
        features, hits = [], []
        for record, signature, vec in zip(cal, cs, range(len(cs))):
            score = self._score_vec(signature, xc[vec], record[1])
            adjudicated = self._mock(record[0], record[1], score, "normal")
            if adjudicated["verified"]:
                features.append(adjudicated["cal_features"])
                hits.append(adjudicated["pred"] == CLASSES[record[3]])
        self.mock_cal = _platt(features, hits)
        self.calibration_info = dict(
            calibration_examples=len(cal), development_examples=len(dev), temperature=self.temperature,
            method="Multiclass temperature NLL; independent OVR logistic heads plus per-head Platt mapping.",
            critical_screens=screen_info,
            cutoff_selection="Highest fixed grid cutoff with 95% one-sided lower sensitivity >= .98; otherwise provisional empirical sensitivity >= .98. Cal families only.",
            mock_calibration=dict(parameters=self.mock_cal, verified_calibration_examples=len(hits),
                correct_verified=sum(hits), method="Platt on verified mock outputs over calibration set; Jeffreys-smoothed constant if a single outcome. Conditional accuracy on selected escalation traffic may differ."),
        )
        return self

    def _vectors(self, signature):
        text = [x[0] for x in signature]
        return hstack((self.word.transform(text), self.char.transform(text),
                       csr_matrix([s[3] for s in signature])), format="csr")

    def _score_vec(self, sig, x, context):
        _, evidence, grounded, _, quality = sig
        logits = self.local.decision_function(x)[0]
        raw = softmax(logits)
        probs = softmax(logits/self.temperature)
        ranked = np.argsort(-probs)
        idx = int(ranked[0])
        binary_logits = (x @ self.head_coef.T)[0] + self.head_intercept
        risks = {CLASSES[c]: float(_apply(self.binary_cal[j], [binary_logits[j]]))
                 for j,c in enumerate(CRIT_IDX)}
        alerts = [CLASSES[c] for j,c in enumerate(CRIT_IDX) if risks[CLASSES[c]] >= self.cutoffs[j]]
        # The slot can only determine the role of an observable credential.
        credential = any(re.search(r"aadhaa?r|adhar|passport|licen[cs]e|pan card|identity card|voter id|residence certificate|utility bill",
                                   z["text"], re.I) for z in evidence[2]+evidence[3])
        primary_credential = credential and (idx in (2, 3) or not any(v for j,v in enumerate(grounded) if j not in (2, 3)))
        reason = "missing_identity_address_purpose" if primary_credential and context not in SLOTS else ""
        return dict(pred=CLASSES[idx], raw=float(raw[idx]), conf=float(probs[idx]),
                    margin=float(probs[idx]-probs[ranked[1]]), probs=probs.tolist(), alerts=alerts,
                    critical_scores=risks, evidence=evidence[idx] if grounded[idx] else [], reason=reason,
                    quality=float(quality), field_strength=len(evidence[idx]), credential_family=primary_credential,
                    # This inventory is made solely from observable spans. It also
                    # lets the mock compare distinct candidates without parsing labels.
                    candidate_evidence={CLASSES[j]:evidence[j] for j,g in enumerate(grounded) if g})

    def score(self, pages, context, fmt):
        signature = _signature(pages, context, fmt)
        return self._score_vec(signature, self._vectors([signature]), context)

    def _mock(self, pages, context, score, mode):
        pages = _pages(pages)
        lean = str(mode).lower().startswith("lean")
        max_in, max_out = (1000, 24) if lean else (1200, 32)
        rank = list(np.argsort(-np.asarray(score["probs"])))
        supported = score["candidate_evidence"]
        # Include competing critical alerts when materializing candidate IDs.
        options = list(dict.fromkeys([int(rank[0]), int(rank[1])] +
                       [CLASSES.index(c) for c in score["alerts"] if c in supported] +
                       [i for i,c in enumerate(CLASSES) if c in supported]))[:5]
        packet = {"task":"Choose one listed ID and one supporting span ID. Return JSON.",
                  "choices":{str(i):CLASSES[i] for i in options},
                  "slot":context if context in SLOTS else "general", "spans":[]}
        dumps = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"))
        catalog = {}
        for k in range(4):
            for i in options:
                spans = supported.get(CLASSES[i], [])
                if k >= len(spans):
                    continue
                span = spans[k]
                sid = len(catalog)+1
                # Synthetic fields are still redacted for the API-shaped path.
                snippet = re.sub(r"[\w.+-]+@[\w.-]+|\b\d{5,}\b", "[redacted]", span["text"])
                item = [sid, span["page"], snippet]
                packet["spans"].append(item)
                if len(dumps(packet).encode()) > max_in:
                    packet["spans"].pop()
                    continue
                catalog[sid] = (i, span, snippet)
        packet_json = dumps(packet)
        counts = {i:sum(v[0] == i for v in catalog.values()) for i in options}
        select = max(options, key=lambda i: (min(3,counts[i]), score["probs"][i]))
        sid = next((s for s,v in catalog.items() if v[0] == select), 0)
        answer_json = dumps({"c":select, "s":sid})
        answer = json.loads(answer_json)
        span = catalog.get(answer["s"])
        valid = bool(span and span[0] == answer["c"] and span[2] == span[1]["text"] and
                     pages[span[1]["page"]-1][span[1]["start"]:span[1]["end"]] == span[2] and
                     not score["reason"] and len(packet_json.encode()) <= max_in and len(answer_json.encode()) <= max_out)
        strong_alternatives = [c for c in score["alerts"] if c != CLASSES[select] and c in supported]
        valid = valid and not strong_alternatives
        features = [score["probs"][select], score["margin"], score["quality"],
                    min(1., counts[select]/3), float(score["pred"] == CLASSES[select])]
        return dict(pred=CLASSES[select], conf=float(_apply(self.mock_cal,features)) if valid else 0.,
                    evidence=[span[1]] if valid else [], verified=bool(valid), cal_features=features,
                    input_tokens=len(packet_json.encode()), output_tokens=len(answer_json.encode()),
                    token_basis="simulated upper bound in UTF-8 bytes for payload; provider framing excluded",
                    request=packet_json, raw_json=answer_json, simulated=True)

    def adjudicate(self, pages, context, fmt, score, mode="normal"):
        return self._mock(pages, context, score, mode)
