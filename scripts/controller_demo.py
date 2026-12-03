"""What the budget controller changed, document by document, on one predeclared workload.

    python scripts/controller_demo.py --run outputs/<run> [--evaluation outputs/fresh_test/evaluation] --output DIR

Every scenario ledger of a run replays the same test objects, in the same order, with one shared content store,
so a read made in two scenarios has the same measured seconds in both. The scenarios differ only in the budget
condition the controller sees (traffic mix, duplicate share, CPU multiplier, visit demand) under the same
INR 99,000 authorization cap; `unpaced` (no controller, normal mode) is the reference. For each paced scenario
this writes which documents got more or less verification than the reference, which reads were added or
refused and why (page-trace reasons, review reasons), the incremental cost (local rate-card INR of the measured
seconds, and the 5M projection difference), and whether each decision improved, worsened or stayed the same.
It also lists every scenario in which the cap held but a recall target failed.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

import budget  # noqa: E402
from settings import CLASSES, CRITICAL  # noqa: E402

PACED = ("baseline", "under", "scan_heavy", "slow", "paced_worst", "scan_heavy_slow")
FOLDER = {"baseline": "final"}


def load(source, name):
    path = source / FOLDER.get(name, name) / "predictions.csv"
    return pd.read_csv(path, keep_default_na=False)


def reads(trace):
    return {(t["stage"], t["page"], t["reason"], json.dumps(t.get("settings", {}), sort_keys=True))
            for t in json.loads(trace) if not t.get("cached")}


def verdict(ref_ok, new_ok, ref_dec, new_dec):
    if ref_dec == new_dec:
        return "same decision"
    if new_ok and not ref_ok:
        return "improved"
    if ref_ok and not new_ok:
        return "worsened"
    return "changed, still wrong" if not new_ok else "changed, still right"


def recall(rows, cls):
    r = rows[rows.true_class == cls]
    return float((r.predicted_class == cls).mean()) if len(r) else float("nan")


def macro_f1(rows):
    f1 = []
    for c in CLASSES:
        tp = int(((rows.predicted_class == c) & (rows.true_class == c)).sum())
        fp = int(((rows.predicted_class == c) & (rows.true_class != c)).sum())
        fn = int(((rows.predicted_class != c) & (rows.true_class == c)).sum())
        f1.append(0. if tp == 0 else 2 * tp / (2 * tp + fp + fn))
    return sum(f1) / len(f1)


def total(rows, column):
    """Sum of a counter column; 0 for ledgers written before the column existed."""
    return int(pd.to_numeric(rows[column], errors="coerce").fillna(0).sum()) if column in rows else 0


def rel(path):
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def project_one(ledger, cfg, scenario, label):
    saved = budget.PROJECTIONS
    try:
        budget.PROJECTIONS = ((label, "x", scenario, False),)
        proj, _ = budget.project({"x": ledger}, cfg)
    finally:
        budget.PROJECTIONS = saved
    return float(proj.total_rupees.iloc[0])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--evaluation", type=Path, help="folder with scenario predictions (default: the run itself)")
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run_dir = a.run if a.run.is_absolute() else ROOT / a.run
    source = (a.evaluation if a.evaluation.is_absolute() else ROOT / a.evaluation) if a.evaluation else run_dir
    out = a.output if a.output.is_absolute() else ROOT / a.output
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    frozen = json.loads((run_dir / "frozen_config.json").read_text(encoding="utf-8"))
    cfg, rate = frozen["config"], frozen["config"]["rates"]["cpu"]
    ref = load(source, "unpaced").set_index("original_object_id")
    projections = pd.read_csv(source / "projections.csv").set_index("scenario")
    checkpoints = pd.read_csv(source / "checkpoints.csv")
    summary, per_doc = [], []
    for name in PACED:
        rows = load(source, name).set_index("original_object_id").loc[ref.index]
        modes = rows["mode"].value_counts().to_dict()
        cp = checkpoints[checkpoints.experiment == name]
        for oid, r in rows.iterrows():
            b = ref.loc[oid]
            added, removed = reads(r.page_trace) - reads(b.page_trace), reads(b.page_trace) - reads(r.page_trace)
            ref_ok, new_ok = b.predicted_class == b.true_class, r.predicted_class == r.true_class
            changed = b.predicted_class != r.predicted_class or b.review_reason != r.review_reason
            if not (added or removed or changed):
                continue
            per_doc.append(dict(
                scenario=name, original_object_id=oid, true_class=r.true_class, format=r.format,
                scan_status=r.scan_status, upload_context=r.upload_context, mode=r["mode"],
                direction=("more verification" if added and not removed else "less verification" if removed and not added
                           else "different verification" if added or removed else "same reads"),
                reads_added="; ".join(f"{s} p{pg}: {why}" for s, pg, why, _ in sorted(added)),
                reads_refused_or_skipped="; ".join(f"{s} p{pg}: {why}" for s, pg, why, _ in sorted(removed)),
                reference_decision=b.predicted_class + (f" ({b.review_reason})" if b.review_reason else ""),
                decision=r.predicted_class + (f" ({r.review_reason})" if r.review_reason else ""),
                outcome=verdict(ref_ok, new_ok, b.predicted_class, r.predicted_class),
                extra_fast_pages=int(r.fast_pages) - int(b.fast_pages), extra_deep_pages=int(r.deep_pages) - int(b.deep_pages),
                extra_ocr_seconds=float(r.fast_seconds + r.deep_seconds - b.fast_seconds - b.deep_seconds),
                incremental_rate_card_inr=float((r.fast_seconds + r.deep_seconds - b.fast_seconds - b.deep_seconds) * rate / 3600),
                lease_timeout=bool(r.lease_timeout_applied in (True, "True"))))
        docs = [d for d in per_doc if d["scenario"] == name]
        label = {"baseline": "baseline", "under": "under_budget", "scan_heavy": "scan_heavy_paced",
                 "slow": "slower_throughput_paced", "paced_worst": "worst_paced",
                 "scan_heavy_slow": "scan_heavy_slow_paced"}[name]
        scenario_param = {"under": "under", "paced_worst": "paced_worst"}.get(name, name)
        paced_total = float(projections.loc[label, "total_rupees"])
        reference_total = project_one(ref.reset_index(), cfg, scenario_param, "reference")
        crit = {c: recall(rows, c) for c in CRITICAL}
        max_auth = float(pd.to_numeric(rows.lease_max_authorized, errors="coerce").max())
        summary.append(dict(
            scenario=name, budget_condition=scenario_param, modes=json.dumps(modes),
            mode_switches=int((cp["mode"] != cp["mode"].shift()).sum() - 1) if len(cp) else 0,
            docs_more_verification=sum(d["direction"] == "more verification" for d in docs),
            docs_less_verification=sum(d["direction"] == "less verification" for d in docs),
            decisions_improved=sum(d["outcome"] == "improved" for d in docs),
            decisions_worsened=sum(d["outcome"] == "worsened" for d in docs),
            decisions_changed=sum(d["outcome"] not in ("same decision",) for d in docs),
            fast_pages=int(rows.fast_pages.sum()), reference_fast_pages=int(ref.fast_pages.sum()),
            deep_pages=int(rows.deep_pages.sum()), reference_deep_pages=int(ref.deep_pages.sum()),
            page_check_pages=total(rows, "page_check_pages"), evidence_recovery_pages=total(rows, "evidence_recovery_pages"),
            mock_calls=int(rows.mock_calls.sum()),
            budget_refusals=int(rows.review_reason.str.startswith("budget").sum()),
            lease_timeouts=int((rows.review_reason == "production_lease_timeout").sum()),
            reviews=int((rows.predicted_class == "REVIEW").sum()), reference_reviews=int((ref.predicted_class == "REVIEW").sum()),
            macro_f1=macro_f1(rows), reference_macro_f1=macro_f1(ref),
            min_critical_recall=min(crit.values()), reference_min_critical_recall=min(recall(ref, c) for c in CRITICAL),
            **{"recall_" + c: v for c, v in crit.items()},
            local_rate_card_inr=float(rows.incremental_cost.sum()), reference_local_rate_card_inr=float(ref.incremental_cost.sum()),
            projected_5m_inr=paced_total, reference_projected_5m_inr=reference_total,
            max_authorized_inr=max_auth, cap=cfg["cap"], cap_held=bool(max_auth <= cfg["cap"] + 1e-6),
            recall_target_failed=bool(min(crit.values()) < .90 - 1e-12 or macro_f1(rows) < .85)))
    s = pd.DataFrame(summary)
    d = pd.DataFrame(per_doc)
    s.to_csv(out / "controller_summary.csv", index=False)
    d.to_csv(out / "controller_documents.csv", index=False)
    (out / "controller_demo.md").write_text(report(s, d, run_dir, source), encoding="utf-8")
    print(report(s, d, run_dir, source))


def report(s, d, run_dir, source):
    lines = ["# Budget controller: one workload, several budget conditions", "",
             f"Run `{rel(run_dir)}`; ledgers from `{rel(source)}`. "
             "Same objects, same order, one shared content store (a read costs the same measured seconds in every "
             "scenario); same INR 99,000 authorization cap. Reference: `unpaced` (no controller, normal mode). "
             "Rate-card INR here are the local prototype's measured seconds at INR 32 per CPU-hour; projected INR "
             "are the 5M projections (reference = the unpaced ledger projected with the same scenario parameters).", "",
             "| Scenario | Modes used | Docs with more / less verification | Fast pages (ref) | Deep pages (ref) | "
             "Refusals | Lease timeouts | Reviews (ref) | Decisions improved / worsened | Macro-F1 (ref) | "
             "Min critical recall (ref) | Projected 5M INR (ref) | Max authorized INR | Cap held | Recall target |",
             "|---|---|---|---|---|---:|---:|---|---|---|---|---|---:|---|---|"]
    for r in s.itertuples():
        lines.append(
            f"| {r.scenario} | {', '.join(f'{k} {v}' for k, v in json.loads(r.modes).items())} | "
            f"{r.docs_more_verification} / {r.docs_less_verification} | {r.fast_pages} ({r.reference_fast_pages}) | "
            f"{r.deep_pages} ({r.reference_deep_pages}) | {r.budget_refusals} | {r.lease_timeouts} | "
            f"{r.reviews} ({r.reference_reviews}) | {r.decisions_improved} / {r.decisions_worsened} | "
            f"{r.macro_f1:.4f} ({r.reference_macro_f1:.4f}) | {r.min_critical_recall:.3f} ({r.reference_min_critical_recall:.3f}) | "
            f"{r.projected_5m_inr:,.0f} ({r.reference_projected_5m_inr:,.0f}) | {r.max_authorized_inr:,.0f} | "
            f"{'yes' if r.cap_held else 'NO'} | {'FAILED' if r.recall_target_failed else 'met'} |")
    fails = s[s.cap_held & s.recall_target_failed]
    lines += ["", "**Cap held but a recall or Macro-F1 target failed:** " +
              (", ".join(f"{r.scenario} (min critical recall {r.min_critical_recall:.3f}, Macro-F1 {r.macro_f1:.4f}, "
                         f"{r.reviews} reviews)" for r in fails.itertuples()) if len(fails) else "none") + ".", ""]
    for name, title in (("under", "Loosening: under-budget condition"), ("baseline", "Loosening: baseline condition"),
                        ("scan_heavy", "Tightening: scan-heavy stress"),
                        ("scan_heavy_slow", "Tightening: scan-heavy traffic on slow instances")):
        part = d[d.scenario == name] if len(d) else d
        lines += [f"## {title} (`{name}`) vs reference", ""]
        if not len(part):
            lines += ["No document was verified differently or decided differently.", ""]
            continue
        more = part[part.direction == "more verification"]
        less = part[part.direction == "less verification"]
        lines.append(f"{len(more)} documents got more verification (+{more.extra_fast_pages.sum()} fast, "
                     f"+{more.extra_deep_pages.sum()} deep pages, {more.extra_ocr_seconds.sum():.2f} OCR s, "
                     f"₹{more.incremental_rate_card_inr.sum():.4f} rate-card); {len(less)} got less "
                     f"({less.extra_fast_pages.sum()} fast, {less.extra_deep_pages.sum()} deep pages). Decisions: "
                     + ", ".join(f"{k} {v}" for k, v in part.outcome.value_counts().items()) + ".")
        lines += ["", "| Document | Class | Medium | Mode | Reads added | Reads refused / skipped | Reference → decision | "
                  "Outcome | ₹ rate-card |", "|---|---|---|---|---|---|---|---|---:|"]
        for r in part.sort_values(["outcome", "direction"]).head(40).itertuples():
            lines.append(f"| {r.original_object_id[:8]} | {r.true_class} | {r.format} {r.scan_status} {r.upload_context} | "
                         f"{r.mode} | {r.reads_added or '-'} | {r.reads_refused_or_skipped or '-'} | "
                         f"{r.reference_decision} → {r.decision} | {r.outcome} | {r.incremental_rate_card_inr:+.4f} |")
        if len(part) > 40:
            lines.append(f"| … {len(part) - 40} more rows in controller_documents.csv | | | | | | | | |")
        lines.append("")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    main()
