"""Side-by-side scenario comparison of two saved runs (quality on the balanced test and the projected mix,
coverage, referrals counted as misses, and cost), read only from each run's saved artifacts.

    python scripts/compare_runs.py outputs/post_review_run2 outputs/credential_fix_run --output outputs/credential_checks/run_comparison

Writes <output>.csv (one row per scenario and run) and <output>.md. Never overwrites an existing file.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

COLS = ["label", "macro_f1", "weighted_macro_f1", "min_critical_recall", "weighted_min_critical_recall",
        "recall_proof_of_identity", "weighted_recall_proof_of_identity", "recall_proof_of_address",
        "weighted_recall_proof_of_address", "coverage", "weighted_coverage", "reviews_test", "test_objects",
        "reviews_5m", "review_share_5m", "projected_total_inr", "max_authorized_inr", "within_cap"]


def load(run):
    e = pd.read_csv(run/"scenario_eligibility.csv")
    s = json.loads((run/"summary.json").read_text(encoding="utf-8"))
    e.insert(0, "run", run.name)
    return e[["run", "scenario", "paced"] + [c for c in COLS if c in e]], s


def model_sha(run):
    return json.loads((run/"frozen_config.json").read_text(encoding="utf-8"))["model_sha256"]


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("before", type=Path)
    p.add_argument("after", type=Path)
    p.add_argument("--output", type=Path, required=True, help="path stem for .csv and .md")
    a = p.parse_args()
    csv, md = a.output.with_suffix(".csv"), a.output.with_suffix(".md")
    if csv.exists() or md.exists():
        raise SystemExit(f"{csv} or {md} already exists; choose another --output.")
    (b, sb), (f, sf) = load(a.before), load(a.after)
    both = pd.concat([b, f], ignore_index=True)
    csv.parent.mkdir(parents=True, exist_ok=True)
    both.to_csv(csv, index=False)
    pct = lambda v: f"{100*v:.2f}%"
    inr = lambda v: "—" if pd.isna(v) else f"₹{v:,.0f}"
    lines = [f"# Scenario comparison: `{a.before.name}` vs `{a.after.name}`", "",
             "Read from each run's `scenario_eligibility.csv`. Referrals count as misses in every recall. "
             "bal = balanced synthetic test split; wtd = weighted with the projection's row weights for that "
             "scenario.", "",
             f"Model SHA-256 `{model_sha(a.before)[:12]}…` vs `{model_sha(a.after)[:12]}…`; policy SHA-256 "
             f"`{sb['frozen_sha256'][:12]}…` vs `{sf['frozen_sha256'][:12]}…`; execution "
             f"{sb.get('execution_seconds', 0):.0f} s vs {sf.get('execution_seconds', 0):.0f} s.", "",
             "| Scenario | Run | Label | Macro-F1 bal / wtd | Min critical recall bal / wtd | PoI bal / wtd | PoA bal / wtd "
             "| Coverage bal / wtd | Test referrals | 5M referrals (share) | 5M INR |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for scenario in b.scenario:
        for r in both[both.scenario == scenario].itertuples(index=False):
            lines.append(
                f"| {r.scenario} | {r.run} | {r.label} | {r.macro_f1:.4f} / {r.weighted_macro_f1:.4f} "
                f"| {pct(r.min_critical_recall)} / {pct(r.weighted_min_critical_recall)} "
                f"| {pct(r.recall_proof_of_identity)} / {pct(r.weighted_recall_proof_of_identity)} "
                f"| {pct(r.recall_proof_of_address)} / {pct(r.weighted_recall_proof_of_address)} "
                f"| {pct(r.coverage)} / {pct(r.weighted_coverage)} | {int(r.reviews_test)} of {int(r.test_objects)} "
                f"| {int(r.reviews_5m):,} ({pct(r.review_share_5m)}) | {inr(r.projected_total_inr)} |")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
