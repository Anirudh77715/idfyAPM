"""CI gate for a fresh pipeline run, compared with the committed frozen run.

    python scripts/check_run.py outputs/final_run outputs/ci_run

Fails (exit 1) unless the fresh run is a real test-split audit in the current output format:
`summary.json` must say the test split was audited and its object count must match the test split,
`projections.csv` and `scenario_eligibility.csv` must hold exactly the expected scenario rows
(budget.PROJECTIONS) with the balanced and mix-weighted columns. It also fails if the run misses the
assignment targets, fails any of its own quality checks, lets a paced 5M projection exceed the hard
cap, or if the baseline policy does not meet the prototype criteria (balanced and weighted point
targets plus the cap). Every other policy is listed with its label; a stress policy that is
"diagnosis only" is reported, not failed: stress scenarios are expected to show limits, and the
label "meets prototype criteria" is not an approval to operate in production. Rupee figures depend on the machine's speed and
the platform's Tesseract build can shift OCR text slightly, so differences from the frozen run are
reported, not failed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from budget import PROJECTIONS  # noqa: E402

EXPECTED = [label for label, *_ in PROJECTIONS]
CRITICAL_KEYS = ("legal_contract", "proof_of_identity", "proof_of_address", "property_collateral",
                 "constitution_board", "audited_financials")
REQUIRED = (["scenario", "ledger", "paced", "label", "flags", "macro_f1", "weighted_macro_f1",
             "point_targets_met", "weighted_point_targets_met", "confidence_bounds_met", "coverage",
             "weighted_coverage", "projected_total_inr", "max_authorized_inr", "within_cap", "reviews_test",
             "reviews_5m", "weighted_referrals_5m", "review_share_5m", "inr_per_referral_left_under_cap"]
            + [f"{kind}_{k}" for k in CRITICAL_KEYS for kind in ("recall", "weighted_recall")])


def load(run):
    run = Path(run)
    summary = json.loads((run/"summary.json").read_text(encoding="utf-8"))
    return summary, pd.read_csv(run/"projections.csv")


def headline(summary, projection):
    s = summary["test"]["final"]["originals"]
    base = projection.set_index("scenario").loc["baseline", "total_rupees"]
    return {
        "Macro-F1": f"{s['macro_f1']:.4f}",
        "Lowest critical recall": f"{s['min_critical_recall']:.4f}",
        "Automatic coverage": f"{s['coverage']:.2%}",
        "Reviews (of test)": f"{s['reviews']} of {s['n']}",
        "Selected gate set": str(summary["selected_policy"]["candidate"]),
        "Baseline 5M projection": f"INR {base:,.0f}",
        "Quality checks passed": f"{sum(v['pass'] for v in summary['quality_checks'].values())}"
                                 f" of {len(summary['quality_checks'])}",
    }


def main(frozen_dir, fresh_dir):
    frozen, frozen_proj = load(frozen_dir)
    fresh, fresh_proj = load(fresh_dir)
    problems = []
    s = fresh["test"]["final"]["originals"]
    if s["macro_f1"] < .85:
        problems.append(f"macro-F1 {s['macro_f1']:.4f} is below 0.85")
    for cls, recall in s["critical_recall"].items():
        if recall < .90:
            problems.append(f"{cls} recall {recall:.4f} is below 0.90")
    failed = [k for k, v in fresh["quality_checks"].items() if not v["pass"]]
    if failed:
        problems.append("quality checks failed: " + ", ".join(failed))
    cap = json.loads((Path(fresh_dir)/"frozen_config.json").read_text(encoding="utf-8"))["config"]["cap"]
    over = fresh_proj[fresh_proj.paced & (fresh_proj.total_rupees > cap)]
    if len(over):
        problems.append("paced projections above the cap: " + ", ".join(over.scenario))

    # The fresh run must be an actual test-split audit in the current output format.
    if fresh.get("audited_split") != "test":
        problems.append(f"summary.json audited split is {fresh.get('audited_split')!r}, not 'test'")
    support = Path(fresh_dir)/"split_support.csv"
    if support.exists():
        n_test = int(pd.read_csv(support, index_col=0).loc["test"].sum())
        if s["n"] != n_test:
            problems.append(f"{s['n']} objects evaluated but the test split has {n_test}")
    else:
        problems.append("split_support.csv is missing")
    if list(fresh_proj.scenario) != EXPECTED:
        problems.append("projections.csv scenarios differ from budget.PROJECTIONS")
    eligibility = Path(fresh_dir)/"scenario_eligibility.csv"
    policy_lines = []
    if not eligibility.exists():
        problems.append("scenario_eligibility.csv is missing")
    else:
        table = pd.read_csv(eligibility).fillna({"flags": ""})
        missing = [c for c in REQUIRED if c not in table]
        if missing:
            problems.append("scenario_eligibility.csv is in an older format; missing " + ", ".join(missing))
        if list(table.scenario) != EXPECTED:
            problems.append("scenario_eligibility.csv scenarios differ from budget.PROJECTIONS")
        base = table[table.scenario == "baseline"]
        if base.empty or base.label.iloc[0] != "meets prototype criteria":
            problems.append("baseline policy does not meet the prototype criteria"
                            + (f" ({base['flags'].iloc[0]})" if len(base) else ""))
        if not missing:
            policy_lines = ["### Policy eligibility (balanced test / projected-mix sensitivity estimate; referrals are misses)", "",
                            "Labels need the point targets on both the balanced test and the projected mix, plus the cap. "
                            "\"Diagnosis only\" rows are stress results, not operating modes; \"meets prototype criteria\" "
                            "is synthetic evidence, not a production approval. Confidence bounds are reported apart.", "",
                            "| Scenario | Ledger | Label | Macro-F1 | Min critical recall | Coverage | Reviews test / 5M | "
                            "5M INR | Max authorized INR | Bounds met | Flags |", "|---|---|---|---|---|---|---|---|---|---|---|"]
            for r in table.itertuples():
                rec = [getattr(r, "recall_"+k) for k in CRITICAL_KEYS]
                wrec = [getattr(r, "weighted_recall_"+k) for k in CRITICAL_KEYS]
                auth = "-" if pd.isna(r.max_authorized_inr) else f"{r.max_authorized_inr:,.0f}"
                policy_lines.append(
                    f"| {r.scenario} | {r.ledger} | {r.label} | {r.macro_f1:.4f} / {r.weighted_macro_f1:.4f} | "
                    f"{min(rec):.3f} / {min(wrec):.3f} | {r.coverage:.3f} / {r.weighted_coverage:.3f} | "
                    f"{r.reviews_test} / {r.reviews_5m:,} | {r.projected_total_inr:,.0f} | {auth} | "
                    f"{'yes' if r.confidence_bounds_met else 'no'} | {r.flags or '-'} |")
            policy_lines.append("")

    a, b = headline(frozen, frozen_proj), headline(fresh, fresh_proj)
    lines = ["## Fresh run vs committed frozen run", "",
             "| | Frozen run (committed) | This run |", "|---|---|---|",
             *[f"| {k} | {a[k]} | {b[k]} |" for k in a], "", *policy_lines]
    if a["Selected gate set"] != b["Selected gate set"]:
        lines.append("Note: a different gate set was selected on this platform (OCR text can differ "
                     "slightly between Tesseract builds).")
    lines.append("**Result:** " + ("PASS" if not problems else "FAIL: " + "; ".join(problems)))
    report = "\n".join(lines) + "\n"
    print(report)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(report)
    return 1 if problems else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1], sys.argv[2]))
