"""Development check of extra-mode verification levers on dev and val only (the test split is never read).

    python scripts/mode_lever_check.py --run outputs/pre_freeze_model --output outputs/mode_lever_check

Scores the dev and val splits of a run stopped at its freeze (run_experiment.py --until-freeze) with the frozen
model and gates, in normal mode and in extra mode under candidate lever sets, with one shared content store.
For each lever set: documents whose verification or decision differs from normal mode, extra deep / fast pages,
OCR seconds, and decisions improved / worsened. The chosen lever set goes into configs/final.yaml
(mode_verification.extra) before the final run freezes the policy.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

for env in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_THREAD_LIMIT"):
    os.environ[env] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

from evaluate import metrics  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402

LEVERS = {
    "threshold_only": {},
    "recovery_deep3_sharp": {"evidence_recovery": {"max_reads": 3, "recipe": "unsharp:4.0:400:2"}, "page_check_reads": 4},
    "recovery_plus_rescue": {"evidence_recovery": {"max_reads": 3, "recipe": "unsharp:4.0:400:2"}, "page_check_reads": 4,
                             "rescue_deep_reads": 2},
}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    a = p.parse_args()
    run_dir = a.run if a.run.is_absolute() else ROOT / a.run
    out = a.output if a.output.is_absolute() else ROOT / a.output
    if out.exists() and any(out.iterdir()):
        raise SystemExit(f"{out} is not empty")
    out.mkdir(parents=True, exist_ok=True)
    frozen = json.loads((run_dir / "frozen_config.json").read_text(encoding="utf-8"))
    model = joblib.load(run_dir / "frozen_model.joblib")
    cfg0, cand, deep = frozen["config"], frozen["selected"]["candidate"], frozen["selected"]["deep_enabled"]
    m = pd.read_csv(run_dir / "manifest.csv").fillna({"upload_context": "general"})
    m["path"] = [str((run_dir / p).resolve()) for p in m.path]
    rows, store = [], ContentStore()
    for split in ("dev", "val"):
        part = m[m.split == split].sample(frac=1, random_state=cfg0["seed"]).reset_index(drop=True)
        normal = run(part, model, cand, dict(cfg0, mode_verification={}), store=store, mode="normal", deep_enabled=deep)
        normal.to_csv(out / f"{split}_normal.csv", index=False)
        base_ok = normal.predicted_class == normal.true_class
        for name, lever in LEVERS.items():
            r = run(part, model, cand, dict(cfg0, mode_verification={"extra": lever}), store=store, mode="extra",
                    deep_enabled=deep)
            r.to_csv(out / f"{split}_{name}.csv", index=False)
            ok = r.predicted_class == r.true_class
            changed = (r.predicted_class != normal.predicted_class) | (r.review_reason != normal.review_reason)
            more = (r.fast_pages + r.deep_pages) > (normal.fast_pages + normal.deep_pages)
            s, _ = metrics(r)
            rows.append(dict(split=split, levers=name, config=json.dumps(lever), uploads=len(r),
                             docs_more_verification=int(more.sum()), decisions_changed=int(changed.sum()),
                             improved=int((ok & ~base_ok).sum()), worsened=int((base_ok & ~ok).sum()),
                             extra_fast_pages=int(r.fast_pages.sum() - normal.fast_pages.sum()),
                             extra_deep_pages=int(r.deep_pages.sum() - normal.deep_pages.sum()),
                             extra_ocr_seconds=float((r.fast_seconds + r.deep_seconds).sum()
                                                     - (normal.fast_seconds + normal.deep_seconds).sum()),
                             reviews=int(s["reviews"]), normal_reviews=int((normal.predicted_class == "REVIEW").sum()),
                             macro_f1=s["macro_f1"], min_critical_recall=s["min_critical_recall"],
                             wrong_accepts=int(((r.predicted_class != "REVIEW") & ~ok).sum()),
                             normal_wrong_accepts=int(((normal.predicted_class != "REVIEW") & ~base_ok).sum())))
            print(rows[-1], flush=True)
    t = pd.DataFrame(rows)
    t.to_csv(out / "lever_comparison.csv", index=False)
    lines = ["# Extra-mode verification levers on dev and val (test never read)", "",
             f"Model `{frozen['model_sha256'][:12]}…` and gates {cand} from `{run_dir.relative_to(ROOT).as_posix()}` "
             "(stopped at its freeze). Each row: extra mode with the lever set vs normal mode, same uploads, one "
             "shared content store.", "",
             "| Split | Lever set | Docs with more verification | Extra fast / deep pages | Extra OCR s | Decisions "
             "changed | Improved / worsened | Reviews (normal) | Wrong accepts (normal) | Macro-F1 | Min critical recall |",
             "|---|---|---:|---|---:|---:|---|---|---|---:|---:|"]
    for r in t.itertuples():
        lines.append(f"| {r.split} | {r.levers} | {r.docs_more_verification} | {r.extra_fast_pages} / {r.extra_deep_pages} | "
                     f"{r.extra_ocr_seconds:.2f} | {r.decisions_changed} | {r.improved} / {r.worsened} | "
                     f"{r.reviews} ({r.normal_reviews}) | {r.wrong_accepts} ({r.normal_wrong_accepts}) | "
                     f"{r.macro_f1:.4f} | {r.min_critical_recall:.3f} |")
    (out / "lever_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
