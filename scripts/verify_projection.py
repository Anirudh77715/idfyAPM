"""Independently re-check a run's 5M projections against the rate card.

    python scripts/verify_projection.py outputs/post_review_run

Does not call budget.py. For every scenario row in projections.csv it:

1. reprices the resource units the row reports with the rate card in the run's frozen_config.json:
   CPU hours x cpu + T4 hours x t4 + A100 hours x a100 + input tokens / 1e6 x input_m
   + output tokens / 1e6 x output_m + S3 reads / 1,000 x get_k + the fixed INR 2,000 label QA item,
   and requires the result to match total_rupees within INR 0.01;
2. requires originals == objects (5,000,000) and the route counts (native + fast + deep + review)
   to sum to exactly that number, and reviews == route_review;
3. requires the per-format detail rows (projection_detail.csv) to cover exactly 5,000,000 originals
   and their charges plus the fixed items to add up to the scenario total;
4. checks under_hard_cap_99000 against the repriced total and the cap.

Writes <output>/projection_audit.csv and summary.json (default outputs/post_review_checks/<run name>/),
and exits non-zero if any check fails.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
LABEL_QA_INR = 2000.0   # fixed item imported from Part 1's ledger, charged in rupees


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("run", type=Path)
    p.add_argument("--output", type=Path)
    a = p.parse_args()
    out = a.output or ROOT/"outputs"/"post_review_checks"/a.run.name
    frozen = json.loads((a.run/"frozen_config.json").read_text(encoding="utf-8"))
    cfg = frozen["config"]
    r, n, cap = cfg["rates"], int(cfg["objects"]), float(cfg["cap"])
    proj = pd.read_csv(a.run/"projections.csv")
    detail = pd.read_csv(a.run/"projection_detail.csv")
    routes = [c for c in proj if c.startswith("route_")]
    fixed = 64*r["cpu"] + 12*r["t4"] + 10*r["input_m"] + .25*r["output_m"] + LABEL_QA_INR
    rows = []
    for s in proj.itertuples(index=False):
        repriced = (s.cpu_instance_hours*r["cpu"] + s.t4_instance_hours*r["t4"] + s.a100_instance_hours*r["a100"]
                    + s.llm_input_tokens/1e6*r["input_m"] + s.llm_output_tokens/1e6*r["output_m"]
                    + s.s3_reads/1000*r["get_k"] + LABEL_QA_INR)
        d = detail[detail.scenario == s.scenario]
        detail_total = float(d[["basic_inr", "fast_inr", "deep_inr", "mock_inr"]].to_numpy().sum()) + fixed
        route_sum = int(sum(getattr(s, c) for c in routes))
        checks = dict(
            reprice_matches=abs(repriced - s.total_rupees) <= 0.01,
            originals_equal_objects=int(s.originals) == n,
            routes_sum_to_objects=route_sum == n,
            reviews_equal_route_review=int(s.reviews) == int(getattr(s, "route_review", 0)),
            detail_originals_sum_to_objects=int(d.originals.sum()) == n,
            detail_charges_match_total=abs(detail_total - s.total_rupees) <= 0.01,
            cap_flag_consistent=bool(s.under_hard_cap_99000) == (repriced <= cap),
        )
        rows.append(dict(scenario=s.scenario, reported_inr=round(s.total_rupees, 4), repriced_inr=round(repriced, 4),
                         difference_inr=round(repriced - s.total_rupees, 6), detail_total_inr=round(detail_total, 4),
                         originals=int(s.originals), route_sum=route_sum,
                         detail_originals=int(d.originals.sum()), reviews=int(s.reviews), within_cap=repriced <= cap,
                         **checks, all_passed=all(checks.values())))
    audit = pd.DataFrame(rows)
    out.mkdir(parents=True, exist_ok=True)
    audit.to_csv(out/"projection_audit.csv", index=False)
    summary = dict(run=a.run.as_posix(), rates=r, objects=n, cap=cap, fixed_inr=fixed, scenarios=len(audit),
                   all_passed=bool(audit.all_passed.all()),
                   max_abs_difference_inr=float(audit.difference_inr.abs().max()),
                   failed=audit.loc[~audit.all_passed, "scenario"].tolist())
    (out/"summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(audit[["scenario", "reported_inr", "repriced_inr", "difference_inr", "route_sum", "detail_originals",
                 "reviews", "within_cap", "all_passed"]].to_string(index=False))
    print(json.dumps(summary, indent=2))
    if not summary["all_passed"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
