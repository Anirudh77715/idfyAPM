"""CI gate for a fresh pipeline run, compared with the committed frozen run.

    python scripts/check_run.py outputs/final_run outputs/ci_run

Fails (exit 1) if the fresh run misses the assignment targets, fails any of its own quality checks,
or lets a paced 5M projection exceed the hard cap. Rupee figures depend on the machine's speed and
the platform's Tesseract build can shift OCR text slightly, so differences from the frozen run are
reported, not failed.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pandas as pd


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

    a, b = headline(frozen, frozen_proj), headline(fresh, fresh_proj)
    lines = ["## Fresh run vs committed frozen run", "",
             "| | Frozen run (committed) | This run |", "|---|---|---|",
             *[f"| {k} | {a[k]} | {b[k]} |" for k in a], ""]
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
