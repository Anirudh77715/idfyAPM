"""Independent audit of a run (and optionally its fresh-test evaluation) from the saved rows alone.

    python scripts/independent_audit.py --run outputs/<run> [--evaluation outputs/fresh_test/evaluation] --output DIR

Written separately from evaluate.py / budget.py and sharing no code with them:

1. Metrics recomputed from each scenario's prediction rows with plain counting: per-class precision, recall and F1,
   Macro-F1, the six critical recalls, coverage and review volume (referrals count as misses). Compared with
   what the run reported (summary.json for the run; summary.json / scenario_eligibility.csv for an evaluation).
2. Every ledger row repriced at the assignment rates (CPU INR 32 per instance-hour, S3 GET INR 0.033 per 1,000,
   LLM INR 22 / 88 per million input / output tokens) and compared with the row's recorded cost; the simulated
   API charge recomputed from the mock token counts.
3. Each 5M production scenario: the format mix of the assignment's inventory table apportioned to exactly
   5,000,000 originals with an own largest-remainder routine (PDFs split by the scenario's raster share) and
   compared stratum by stratum with projection_detail.csv; route counts must sum to 5,000,000; every scenario
   total repriced from its unit totals (CPU seconds, GETs, tokens) plus the fixed Part 1 items.
4. Four money figures kept apart: measured local time, rate-card equivalent, actual cash, simulated API charges.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402

CLASSES = ["Bank Statement", "Legal Contract", "Proof of Identity", "Proof of Address", "Loan Application Form",
           "Salary Slip", "ITR", "Property & Collateral Documents", "Credit Card Application", "Credit Card Statement",
           "Class 10 Marksheet", "Class 12 Marksheet", "Company Constitution & Board Resolution",
           "GST Registration / GST Return", "Audited Financial Statements"]
CRITICAL = ["Legal Contract", "Proof of Identity", "Proof of Address", "Property & Collateral Documents",
            "Company Constitution & Board Resolution", "Audited Financial Statements"]
RATES = dict(cpu=32.0, get_k=0.033, input_m=22.0, output_m=88.0, t4=80.0)
# Assignment inventory table (share of the 5M bucket by format).
MIX = [("pdf", "0.45"), ("jpg", "0.18"), ("tiff", "0.10"), ("docx", "0.08"), ("png", "0.06"), ("eml", "0.05"),
       ("xlsx", "0.04"), ("txt", "0.02"), ("pptx", "0.015"), ("csv", "0.005")]
FIXED = 64 * RATES["cpu"] + 12 * RATES["t4"] + 10 * RATES["input_m"] + 0.25 * RATES["output_m"] + 2000.0
FOLDER = {"baseline": "final"}
SCENARIO_LEDGERS = ("baseline", "under", "scan_heavy", "slow", "paced_worst", "scan_heavy_slow", "unpaced", "lean", "extra")


def count_metrics(rows):
    y, p = rows.true_class.tolist(), rows.predicted_class.tolist()
    per = {}
    for c in CLASSES:
        tp = sum(1 for a, b in zip(y, p) if a == c and b == c)
        fp = sum(1 for a, b in zip(y, p) if a != c and b == c)
        fn = sum(1 for a, b in zip(y, p) if a == c and b != c)
        prec = tp / (tp + fp) if tp + fp else 0.0
        rec = tp / (tp + fn) if tp + fn else 0.0
        per[c] = dict(tp=tp, support=tp + fn, precision=prec, recall=rec,
                      f1=2 * prec * rec / (prec + rec) if prec + rec else 0.0)
    reviews = sum(1 for b in p if b == "REVIEW")
    return dict(n=len(y), macro_f1=sum(v["f1"] for v in per.values()) / len(CLASSES),
                coverage=1 - reviews / len(y), reviews=reviews,
                critical={c: per[c]["recall"] for c in CRITICAL},
                critical_hits={c: f"{per[c]['tp']}/{per[c]['support']}" for c in CRITICAL})


def largest_remainder(total, weights):
    """Exact integer apportionment; ties broken by order."""
    w = [Fraction(x) for x in weights]
    s = sum(w)
    quotas = [total * x / s for x in w]
    base = [math.floor(q) for q in quotas]
    left = total - sum(base)
    order = sorted(range(len(w)), key=lambda i: (-(quotas[i] - base[i]), i))
    for i in order[:left]:
        base[i] += 1
    return base


def expected_strata(raster_share, total=5_000_000):
    counts = largest_remainder(total, [m for _, m in MIX])
    out = {}
    for (fmt, _), n in zip(MIX, counts):
        if fmt == "pdf":
            native, raster = largest_remainder(n, [Fraction(1) - Fraction(str(raster_share)), Fraction(str(raster_share))])
            out["pdf"], out["pdf_raster"] = native, raster
        else:
            out[fmt] = n
    return out


def reprice_rows(rows):
    cost = rows.cpu_seconds * RATES["cpu"] / 3600 + rows.s3_reads * RATES["get_k"] / 1000
    api = rows.mock_input_tokens * RATES["input_m"] / 1e6 + rows.mock_output_tokens * RATES["output_m"] / 1e6
    return dict(rows=len(rows), max_abs_cost_diff=float((cost - rows.incremental_cost).abs().max()),
                max_abs_api_diff=float((api - rows.simulated_api_cost).abs().max()),
                local_cpu_seconds=float(rows.cpu_seconds.sum()), rate_card_inr=float(cost.sum()),
                simulated_api_inr=float(api.sum()), s3_gets=int(rows.s3_reads.sum()))


def audit_projections(source, frozen_cfg):
    proj = pd.read_csv(source / "projections.csv")
    detail = pd.read_csv(source / "projection_detail.csv")
    out = []
    for r in proj.itertuples(index=False):
        d = detail[detail.scenario == r.scenario]
        exp = expected_strata(r.pdf_raster_share)
        got = d.groupby("stratum").originals.sum().to_dict()
        strata_ok = all(int(got.get(k, 0)) == v for k, v in exp.items()) and sum(got.values()) == 5_000_000
        routes = sum(getattr(r, c) for c in proj.columns if c.startswith("route_"))
        units = d[["reads", "basic_sec", "fast_sec", "deep_sec", "in_tokens", "out_tokens"]].sum()
        total = ((units.basic_sec + units.fast_sec + units.deep_sec) * RATES["cpu"] / 3600 + units.reads * RATES["get_k"] / 1000
                 + units.in_tokens * RATES["input_m"] / 1e6 + units.out_tokens * RATES["output_m"] / 1e6 + FIXED)
        out.append(dict(scenario=r.scenario, paced=bool(r.paced), originals_in_strata=int(sum(got.values())),
                        strata_match_own_apportionment=bool(strata_ok), routes_sum=int(routes),
                        reported_total_inr=float(r.total_rupees), repriced_total_inr=float(total),
                        abs_diff_inr=abs(float(total) - float(r.total_rupees)), reviews_5m=int(r.reviews),
                        under_cap=bool(r.total_rupees <= frozen_cfg["cap"])))
    return pd.DataFrame(out)


def reported_metrics(run_dir, source, name):
    """What the run reported for this scenario ledger."""
    label = FOLDER.get(name, name)
    if source == run_dir:
        s = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))["test"][label]["originals"]
    else:
        s = json.loads((source / "summary.json").read_text(encoding="utf-8"))
        if name != "baseline":
            return None
        s = dict(macro_f1=s["macro_f1"], coverage=s["coverage"], reviews=s["reviews"],
                 critical_recall={c["cls"]: c["recall"] for c in s["critical"]})
    return dict(macro_f1=s["macro_f1"], coverage=s["coverage"], reviews=s["reviews"], critical=s["critical_recall"])


def audit(run_dir, source, label):
    frozen = json.loads((run_dir / "frozen_config.json").read_text(encoding="utf-8"))
    cfg = frozen["config"]
    assert cfg["rates"]["cpu"] == RATES["cpu"] and cfg["rates"]["get_k"] == RATES["get_k"]
    assert cfg["rates"]["input_m"] == RATES["input_m"] and cfg["rates"]["output_m"] == RATES["output_m"]
    metric_rows, price_rows = [], []
    for name in SCENARIO_LEDGERS:
        rows = pd.read_csv(source / FOLDER.get(name, name) / "predictions.csv", keep_default_na=False)
        mine = count_metrics(rows)
        rep = reported_metrics(run_dir, source, name)
        row = dict(population=label, scenario=name, uploads=mine["n"], macro_f1=mine["macro_f1"],
                   coverage=mine["coverage"], reviews=mine["reviews"],
                   **{"recall " + c: mine["critical"][c] for c in CRITICAL},
                   **{"hits " + c: mine["critical_hits"][c] for c in CRITICAL})
        if rep:
            row["max_abs_diff_vs_reported"] = max(
                abs(mine["macro_f1"] - rep["macro_f1"]), abs(mine["coverage"] - rep["coverage"]),
                abs(mine["reviews"] - rep["reviews"]), *(abs(mine["critical"][c] - rep["critical"][c]) for c in CRITICAL))
        metric_rows.append(row)
        price_rows.append(dict(population=label, scenario=name, **reprice_rows(rows)))
    return pd.DataFrame(metric_rows), pd.DataFrame(price_rows), audit_projections(source, cfg)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--evaluation", type=Path)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    fix = lambda x: x if x.is_absolute() else ROOT / x
    run_dir, out = fix(a.run), fix(a.output)
    out.mkdir(parents=True, exist_ok=True)
    parts = [("benchmark replay (360 test uploads)", run_dir)]
    if a.evaluation:
        parts.append(("fresh test set", fix(a.evaluation)))
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    lines = ["# Independent audit", "",
             f"Run `{run_dir.relative_to(ROOT).as_posix()}` (source digest "
             f"`{summary['reproduction']['source_digest'][:12]}…`). Metrics recounted from prediction rows; costs "
             "repriced at the assignment rates; 5M strata re-apportioned independently. Referrals count as misses.", ""]
    ok = True
    for label, source in parts:
        m, pr, pj = audit(run_dir, source, label)
        tag = "benchmark" if source == run_dir else "fresh"
        m.to_csv(out / f"metrics_{tag}.csv", index=False)
        pr.to_csv(out / f"repricing_{tag}.csv", index=False)
        pj.to_csv(out / f"projections_{tag}.csv", index=False)
        base = m[m.scenario == "baseline"].iloc[0]
        price = pr[pr.scenario == "baseline"].iloc[0]
        checks = dict(
            metrics_match_reported=bool((m.max_abs_diff_vs_reported.dropna() < 1e-9).all()),
            rows_reprice=bool((pr.max_abs_cost_diff < 1e-9).all() and (pr.max_abs_api_diff < 1e-12).all()),
            strata_reconcile=bool(pj.strata_match_own_apportionment.all() and (pj.originals_in_strata == 5_000_000).all()),
            routes_sum_to_5m=bool((pj.routes_sum == 5_000_000).all()),
            totals_reprice=bool((pj.abs_diff_inr < 0.01).all()))
        ok &= all(checks.values())
        lines += [f"## {label}", "",
                  "| Check | Result |", "|---|---|",
                  *[f"| {k.replace('_', ' ')} | {'PASS' if v else 'FAIL'} |" for k, v in checks.items()], "",
                  f"Baseline (headline) recount: Macro-F1 {base.macro_f1:.4f}; coverage {base.coverage:.4f}; "
                  f"{int(base.reviews)} reviews of {int(base.uploads)} uploads; critical recall "
                  + ", ".join(f"{c} {base['hits ' + c]} = {base['recall ' + c]:.3f}" for c in CRITICAL) + ".", "",
                  f"Money, kept apart: measured local CPU time {price.local_cpu_seconds:.1f} s; rate-card equivalent "
                  f"₹{price.rate_card_inr:.4f} (₹{price.rate_card_inr / price.rows:.6f} per upload) for {int(price.s3_gets)} "
                  f"modelled GETs and that CPU time; actual cash ₹0 (local machine, nothing billed); simulated API "
                  f"charges ₹{price.simulated_api_inr:.4f} (mock adjudicator tokens priced at the LLM rates, hypothetical).", "",
                  "| Scenario | Paced | Originals | Own strata match | Routes sum | Reported ₹ | Repriced ₹ | Diff ₹ | Reviews (5M) | Under ₹99k |",
                  "|---|---|---:|---|---:|---:|---:|---:|---:|---|"]
        for r in pj.itertuples():
            lines.append(f"| {r.scenario} | {r.paced} | {r.originals_in_strata:,} | {r.strata_match_own_apportionment} | "
                         f"{r.routes_sum:,} | {r.reported_total_inr:,.2f} | {r.repriced_total_inr:,.2f} | "
                         f"{r.abs_diff_inr:.4f} | {r.reviews_5m:,} | {r.under_cap} |")
        lines += ["", "| Ledger | Uploads | Macro-F1 | Coverage | Reviews | Min critical recall | Max diff vs reported |",
                  "|---|---:|---:|---:|---:|---:|---:|"]
        for r in m.itertuples():
            crit = min(m.loc[r.Index, ["recall " + c for c in CRITICAL]])
            diff = "" if pd.isna(getattr(r, "max_abs_diff_vs_reported", float("nan"))) else f"{r.max_abs_diff_vs_reported:.2e}"
            lines.append(f"| {r.scenario} | {r.uploads} | {r.macro_f1:.4f} | {r.coverage:.4f} | {r.reviews} | {crit:.3f} | {diff} |")
        lines.append("")
    lines.append(f"Overall: **{'PASS' if ok else 'FAIL'}**.")
    (out / "audit.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
