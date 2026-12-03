"""Which routing policies a bank could pilot: each policy must prove its own quality and spending.

For every projected scenario, from the ledger of the policy that produced it:

* point targets: macro-F1 >= 0.85 and automatic recall >= 0.90 for each of the six critical classes,
  with referrals counted as misses (REVIEW is never a correct label);
* confidence bounds, reported separately: Bonferroni-adjusted (6 classes) two-sided 95 % Clopper-Pearson
  lower bound on each critical recall, and a one-sided 95 % class-stratified bootstrap lower bound on
  macro-F1, both against the same targets (Part 1's release rule);
* spending: the five-million projection and, for paced policies, the largest authorization the
  controller ever pledged, both against the INR 99,000 cap;
* review volume on the test split and in the five-million projection;
* a mix-weighted sensitivity estimate: the same test rows, each counted with the number of originals it
  stands for in that scenario's five-million projection (budget.row_weights, the exact weights behind
  the scenario's referral count), so quality is judged on the same document mix as cost;
* routing effect against the unpaced normal-mode ledger: OCR, deep, mock admissions and referrals
  actually changed, or only a mode / threshold label changed.

Label: "meets prototype criteria" only when the point targets hold on the balanced test AND under the
projected mix, and the cap holds; otherwise "diagnosis only", with a flag naming what failed (a policy
that fits the budget but misses a recall target, balanced or weighted, is always flagged). Confidence-bound status never upgrades a label; with 24 test originals per
critical class, even 24/24 has a simultaneous lower bound of 0.796, so no policy can be certified here.
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd

from sklearn.metrics import precision_recall_fscore_support

import budget
from evaluate import metrics
from settings import CLASSES, CRITICAL

MACRO_F1, RECALL = .85, .90
MEETS, DIAGNOSIS = "meets prototype criteria", "diagnosis only"
EVIDENCE_NOTE = ("synthetic documents, 24 test originals per class; weighted values re-weight the same rows "
                 "to the projected format/raster mix and are sensitivity estimates, not bank measurements")
SHORT = {"Legal Contract": "legal_contract", "Proof of Identity": "proof_of_identity",
         "Proof of Address": "proof_of_address", "Property & Collateral Documents": "property_collateral",
         "Company Constitution & Board Resolution": "constitution_board",
         "Audited Financial Statements": "audited_financials"}


def macro_f1_lower(rows, draws=2000, seed=0, alpha=.05):
    """One-sided (1-alpha) lower bound on macro-F1: bootstrap originals within each true class."""
    k = len(CLASSES)
    y = rows.true_class.map(CLASSES.index).to_numpy()
    p = rows.predicted_class.map(lambda c: CLASSES.index(c) if c in CLASSES else k).to_numpy()
    groups = [np.flatnonzero(y == c) for c in range(k)]
    rng = np.random.default_rng(seed)
    values = np.empty(draws)
    for d in range(draws):
        ix = np.concatenate([g[rng.integers(len(g), size=len(g))] for g in groups if len(g)])
        yy, pp = y[ix], p[ix]
        tp = np.bincount(yy[yy == pp], minlength=k+1)[:k]
        denom = np.bincount(yy, minlength=k+1)[:k] + np.bincount(pp, minlength=k+1)[:k]
        values[d] = np.where(denom > 0, 2*tp/np.maximum(denom, 1), 0.).mean()
    return float(np.quantile(values, alpha))


def weighted_quality(rows, weights):
    """Quality under a scenario's projected mix: each row counts with the originals it stands for.

    Referrals are misses (REVIEW is never a correct label). With equal weights this reproduces
    evaluate.metrics exactly. Classes with no weight under the mix are listed, not scored.
    """
    w = np.asarray(weights, dtype=float)
    if len(w) != len(rows) or (w < 0).any() or w.sum() <= 0:
        raise ValueError("weights must be non-negative, one per row, with a positive total")
    y, p = rows.true_class.to_numpy(), rows.predicted_class.to_numpy()
    _, rc, f1, support = precision_recall_fscore_support(y, p, labels=CLASSES, zero_division=0, sample_weight=w)
    present = support > 0
    recall = {c: (float(rc[CLASSES.index(c)]) if present[CLASSES.index(c)] else None) for c in CRITICAL}
    known = [r for r in recall.values() if r is not None]
    return dict(macro_f1=float(f1[present].mean()), recall=recall,
                min_critical_recall=min(known) if known else None,
                coverage=float(w[p != "REVIEW"].sum() / w.sum()), referrals=float(w[p == "REVIEW"].sum()),
                total=float(w.sum()), unrepresented=[c for c, ok in zip(CLASSES, present) if not ok])


def _misses(macro, recall):
    out = [f"{c} {r:.3f}" for c, r in recall.items() if r is not None and r < RECALL - 1e-12]
    out += [f"{c} (no weight under the mix)" for c, r in recall.items() if r is None]
    if macro < MACRO_F1:
        out.append(f"macro-F1 {macro:.3f}")
    return out


def work_counts(rows):
    return dict(fast_ocr_objects=int((rows.fast_visits > 0).sum()), fast_pages=int(rows.fast_pages.sum()),
                deep_objects=int((rows.deep_visits > 0).sum()), deep_pages=int(rows.deep_pages.sum()),
                mock_admissions=int(rows.mock_calls.sum()), referrals=int((rows.predicted_class == "REVIEW").sum()))


def routing_effect(rows, reference):
    """What a policy changed relative to the unpaced normal-mode ledger, counted from the rows."""
    a, b = work_counts(rows), work_counts(reference)
    paired = rows.merge(reference, on="original_object_id", suffixes=("", "_ref"), validate="one_to_one")
    decisions = int((paired.predicted_class != paired.predicted_class_ref).sum())
    work = any(a[k] != b[k] for k in a)
    relabel = bool((rows["mode"] != "normal").any()) or not np.isclose(
        rows.ordinary_threshold.mean(), reference.ordinary_threshold.mean())
    effect = ("routing or decisions changed" if work or decisions else
              "mode/threshold change only: no routing or decision change" if relabel else "identical to unpaced")
    return {**a, **{k+"_delta": a[k]-b[k] for k in a}, "decisions_changed": decisions,
            "modes": json.dumps(rows["mode"].value_counts().to_dict()), "routing_effect": effect}


def assess(scenario, source, paced, rows, reference, projection_row, cap, seed=0, f1_lower=None, weights=None,
           objects=None):
    s, table = metrics(rows)
    crit = table.set_index("label").loc[CRITICAL]
    point = bool(s["macro_f1"] >= MACRO_F1 and (crit.recall >= RECALL - 1e-12).all())
    wq = weighted_quality(rows, np.ones(len(rows)) if weights is None else weights)
    weighted_point = not _misses(wq["macro_f1"], wq["recall"])
    f1_lower = macro_f1_lower(rows, seed=seed) if f1_lower is None else f1_lower
    bounds = bool(f1_lower >= MACRO_F1 and (crit.simultaneous_lo95 >= RECALL).all())
    total = float(projection_row["total_rupees"])
    authorized = (float(rows["lease_max_authorized"].max())
                  if paced and "lease_max_authorized" in rows and rows["lease_max_authorized"].notna().any() else None)
    within = bool(total <= cap and (authorized is None or authorized <= cap + 1e-6))
    flags = []
    if not point:
        misses = _misses(s["macro_f1"], crit.recall.to_dict())
        flags.append(("fits the budget but misses " if within else "misses ") + ", ".join(misses))
    if not weighted_point:
        flags.append(("fits the budget but, under the projected mix (weighted sensitivity estimate), misses "
                      if within else "under the projected mix (weighted sensitivity estimate) misses ")
                     + ", ".join(_misses(wq["macro_f1"], wq["recall"])))
    if not within:
        flags.append(f"over the INR {cap:,.0f} cap (projected {total:,.0f}"
                     + (f", authorized up to {authorized:,.0f})" if authorized else ")"))
    if not paced:
        flags.append("unpaced: no authorization ledger; the cap is checked only by this projection")
    # Lease timeouts are simulated from measured local seconds, so they are reported apart from the
    # policy's own classification decisions.
    timeouts = int(rows["lease_timeout_applied"].sum()) if "lease_timeout_applied" in rows else 0
    policy_rows = rows.assign(predicted_class=rows["policy_predicted_class"]) if "policy_predicted_class" in rows else rows
    sp, ptable = metrics(policy_rows)
    reviews_5m = int(projection_row["reviews"])
    objects = int(objects or projection_row.get("originals", wq["total"]))
    reasons = rows.loc[rows.review_reason != "", "review_reason"].value_counts().to_dict()
    return dict(
        scenario=scenario, ledger=source, paced=bool(paced),
        label=MEETS if point and weighted_point and within else DIAGNOSIS, flags="; ".join(flags),
        point_targets_met=point, macro_f1=s["macro_f1"], min_critical_recall=s["min_critical_recall"],
        **{"recall_"+SHORT[c]: float(crit.loc[c, "recall"]) for c in CRITICAL},
        confidence_bounds_met=bounds, macro_f1_lower95=f1_lower,
        min_critical_simultaneous_lower95=float(crit.simultaneous_lo95.min()),
        **{"lower95_simultaneous_"+SHORT[c]: float(crit.loc[c, "simultaneous_lo95"]) for c in CRITICAL},
        weighted_point_targets_met=bool(weighted_point), weighted_macro_f1=wq["macro_f1"],
        weighted_min_critical_recall=wq["min_critical_recall"],
        **{"weighted_recall_"+SHORT[c]: wq["recall"][c] for c in CRITICAL},
        coverage=s["coverage"], weighted_coverage=wq["coverage"],
        weighted_referrals_5m=wq["referrals"] if weights is not None else None,
        weighted_unrepresented_classes=json.dumps(wq["unrepresented"]),
        evidence_note=EVIDENCE_NOTE,
        projected_total_inr=total, max_authorized_inr=authorized, within_cap=within,
        reviews_test=int(s["reviews"]), test_objects=int(s["n"]), reviews_5m=reviews_5m,
        review_share_5m=reviews_5m/objects if objects else None,
        inr_per_referral_left_under_cap=(cap-total)/reviews_5m if reviews_5m and total < cap else None,
        review_reasons=json.dumps(reasons),
        simulated_lease_timeouts=timeouts, policy_macro_f1=sp["macro_f1"],
        policy_min_critical_recall=sp["min_critical_recall"], policy_reviews=int(sp["reviews"]),
        mock_note="mock adjudicator decisions count in the metrics; its token charges are hypothetical",
        **routing_effect(rows, reference))


def table(projection, ledgers, cap, cfg=None, reference="unpaced", seed=0):
    """One row per projected scenario. With cfg, also the mix-weighted estimate, using the scenario's own
    projection row weights (budget.row_weights) for the ledger that produced it."""
    params = {label: scenario for label, _source, scenario, _paced in budget.PROJECTIONS}
    out, bounds = [], {}
    for r in projection.itertuples(index=False):
        row = r._asdict()
        source = row["ledger"]
        if source not in bounds:
            bounds[source] = macro_f1_lower(ledgers[source], seed=seed)
        weights = (budget.row_weights(ledgers[source], cfg, params[row["scenario"]])
                   if cfg is not None else None)
        out.append(assess(row["scenario"], source, row["paced"], ledgers[source],
                          ledgers[reference], row, cap, seed, bounds[source], weights=weights,
                          objects=cfg["objects"] if cfg is not None else None))
    return pd.DataFrame(out)
