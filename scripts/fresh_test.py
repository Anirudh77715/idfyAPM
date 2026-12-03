"""Fresh, grouped, all-15-class test set: built before the policy freeze, scored once after it.

    python scripts/fresh_test.py build --output outputs/fresh_test           # generate + overlap check
    python scripts/fresh_test.py score --run outputs/<frozen run> --output outputs/fresh_test

`build` generates the set with the benchmark generator (corpus.build_dataset) on layout families 12-14, which
were written after the benchmark was frozen and are used nowhere else, with a new seed. It mirrors the benchmark
test split's structure: 7 documents per class per family, a byte copy of every n=1 document (credentials copied
into the other identity slot with the other label), the encrypted / bundle / blank specials and credentials
uploaded in the general slot. Before anything is accepted it checks the set against every earlier dataset in
outputs/ (benchmark runs and recovery studies): no shared content checksum, no shared normalized source page
text and no shared near-duplicate skeleton (digits masked). Any overlap aborts the build (overlap_check.json).

`score` runs once (it refuses an output folder that already holds results). It requires the checkout's source
digest to equal the one the frozen run recorded and the frozen config to match the run's freeze hash, then scores
every upload with that run's frozen model, gates and config through the full router: unpaced, and under every
controller scenario of run_experiment.SCENARIO_RUNS (the run's own validation pilot as the controller's prior),
with one shared content store. It writes per-scenario predictions and metrics, the 5M projections, the
scenario-eligibility table and summary.{json,md}, with upload counts and underlying-document counts per class.
Referrals count as misses. The set is synthetic: same generator and vocabulary as the benchmark, new layouts.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

for env in ("OMP_NUM_THREADS", "MKL_NUM_THREADS", "OPENBLAS_NUM_THREADS", "OMP_THREAD_LIMIT"):
    os.environ[env] = "1"
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

import corpus  # noqa: E402
import eligibility  # noqa: E402
from budget import Controller, project  # noqa: E402
from evaluate import evaluate, metrics  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402
from revision import source_manifest  # noqa: E402
from settings import CLASSES, CRITICAL  # noqa: E402

SEED = 20261205
SPLIT = "fresh_test"
BENCHMARK_SEED = 41729


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def norm(lines):
    return re.sub(r"[^a-z0-9]+", " ", " ".join(lines).lower()).strip()


def skel(lines):
    return re.sub(r"\d+", "#", norm(lines))


def page_texts(seed, families):
    """Source page texts exactly as corpus.build_dataset draws them (one seed draw per document)."""
    seq, out = random.Random(seed), []
    for family in families:
        for c in range(len(CLASSES)):
            for n in range(7):
                content, closing = corpus._parts(c, family, n, random.Random(seq.getrandbits(32)))
                out += [content, closing]
    return [p for p in out if norm(p)]


def earlier_datasets(exclude):
    """Every earlier manifest under outputs/ (benchmark runs, recovery studies), except this set's own."""
    exclude = Path(exclude).resolve()
    return [p for p in sorted((ROOT / "outputs").rglob("manifest.csv"))
            if exclude not in p.resolve().parents]


def overlap_check(fresh, out):
    fresh_pages = page_texts(SEED, corpus.FRESH_FAMILIES)
    earlier_pages = page_texts(BENCHMARK_SEED, range(len(corpus.SPLITS)))
    sys.path.insert(0, str(ROOT / "scripts"))
    import recovery_study
    for study in ("v1", "v2"):
        earlier_pages += [p for it in recovery_study.plan(study) for p in it["pages"] if norm(p)]
    manifests = earlier_datasets(out)
    checksums = set()
    for m in manifests:
        try:
            checksums |= set(pd.read_csv(m, usecols=["checksum"]).checksum)
        except ValueError:
            continue
    text_hits = sorted({norm(p) for p in fresh_pages} & {norm(p) for p in earlier_pages})
    skel_hits = sorted({skel(p) for p in fresh_pages} & {skel(p) for p in earlier_pages})
    sum_hits = sorted(set(fresh.checksum) & checksums)
    report = dict(fresh_uploads=len(fresh), fresh_files=int(fresh.checksum.nunique()),
                  fresh_source_pages=len(fresh_pages), earlier_manifests=[str(m.relative_to(ROOT)) for m in manifests],
                  earlier_checksums=len(checksums), earlier_source_pages=len(earlier_pages),
                  shared_checksums=sum_hits[:20], shared_normalized_page_texts=text_hits[:20],
                  shared_near_duplicate_skeletons=skel_hits[:20],
                  passed=not (sum_hits or text_hits or skel_hits))
    (out / "overlap_check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def build(out):
    data = out / "dataset"
    if (data / "manifest.csv").exists() or (out / "overlap_check.json").exists():
        raise SystemExit(f"{out} already holds a fresh test set.")
    out.mkdir(parents=True, exist_ok=True)
    m = corpus.build_dataset(data, SEED, families=corpus.FRESH_FAMILIES, split=SPLIT)
    # build_dataset writes absolute paths; keep a portable copy relative to the dataset folder.
    m["path"] = [os.path.relpath(Path(p).resolve(), data.resolve()) for p in m.path]
    m.to_csv(data / "manifest.csv", index=False)
    report = overlap_check(m, out)
    if not report["passed"]:
        (data / "manifest.csv").rename(data / "manifest_rejected.csv")
        raise SystemExit("Overlap with earlier data; see overlap_check.json. The set was not accepted.")
    counts = m.groupby("true_class").agg(uploads=("original_object_id", "size"), files=("checksum", "nunique"))
    record = dict(seed=SEED, families=list(corpus.FRESH_FAMILIES), split=SPLIT, uploads=len(m),
                  distinct_files=int(m.checksum.nunique()), built_utc=datetime.now(timezone.utc).isoformat(),
                  manifest_sha256=sha(data / "manifest.csv"), source_digest=source_manifest(ROOT)["source_digest"],
                  per_class=counts.reset_index().to_dict("records"),
                  note="Built before the policy freeze; not scored until `score`.")
    (out / "build_record.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in record.items() if k != "per_class"}, indent=2))
    print(counts.to_string())


def counts_table(rows):
    """Uploads and distinct underlying files per class. A byte copy is one file uploaded twice; a credential
    re-uploaded in the other identity slot is one file counted under both classes (shared_with_other_class)."""
    t = []
    classes_of = rows.groupby("checksum").true_class.nunique()
    for cls in CLASSES:
        r = rows[rows.true_class == cls]
        files = r.checksum.unique()
        t.append(dict(true_class=cls, uploads=len(r), distinct_files=len(files),
                      shared_with_other_class=int((classes_of.reindex(files) > 1).sum()),
                      hits=int((r.predicted_class == cls).sum()), referrals=int((r.predicted_class == "REVIEW").sum())))
    return pd.DataFrame(t)


def score(run_dir, out):
    import run_experiment as rx
    data = out / "dataset"
    dest = out / "evaluation"
    if dest.exists() and any(dest.iterdir()):
        raise SystemExit(f"{dest} already holds results: the fresh test set is scored once.")
    build_record = json.loads((out / "build_record.json").read_text(encoding="utf-8"))
    if sha(data / "manifest.csv") != build_record["manifest_sha256"]:
        raise SystemExit("The fresh manifest changed since it was built.")
    summary = json.loads((run_dir / "summary.json").read_text(encoding="utf-8"))
    current = source_manifest(ROOT)["source_digest"]
    if summary["reproduction"]["source_digest"] != current:
        raise SystemExit("This checkout's source digest differs from the frozen run's; not scoring.")
    if sha(run_dir / "frozen_config.json") != summary["frozen_sha256"]:
        raise SystemExit("frozen_config.json does not match the run's freeze hash.")
    frozen = json.loads((run_dir / "frozen_config.json").read_text(encoding="utf-8"))
    if sha(run_dir / "frozen_model.joblib") != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    frozen_at = datetime.fromisoformat(frozen["frozen_utc"])
    if datetime.fromisoformat(build_record["built_utc"]) > frozen_at:
        print("note: the fresh set was built after this policy was frozen (it was not used to choose it).")
    dest.mkdir(parents=True, exist_ok=True)
    model = joblib.load(run_dir / "frozen_model.joblib")
    cfg, candidate = frozen["config"], frozen["selected"]["candidate"]
    deep = frozen["selected"]["deep_enabled"]
    m = pd.read_csv(data / "manifest.csv").fillna({"upload_context": "general"})
    m["path"] = [str((data / p).resolve()) for p in m.path]
    test = m.sample(frac=1, random_state=SEED).reset_index(drop=True)
    pilot = pd.read_csv(run_dir / "validation_pilot.csv", keep_default_na=False)
    store, ledgers, scores, counter = ContentStore(), {}, {}, []
    started = datetime.now(timezone.utc)
    for name, scenario, mode in rx.SCENARIO_RUNS:
        ctl = None if scenario is None else Controller(pilot, test, scenario, cfg)
        rows = run(test, model, candidate, cfg, store=store, controller=ctl, mode=mode, deep_enabled=deep)
        ledgers[name] = rows
        if ctl:
            counter.extend([dict(k, experiment=name) for k in ctl.checkpoints])
        label = "final" if name == "baseline" else name
        scores[label] = evaluate(label, rows, dest)
        rows[rx.LEDGER_COLUMNS + [c for c in rx.LEASE_COLUMNS if c in rows]].to_csv(dest / label / "cost_ledger.csv",
                                                                                   index=False)
        print(name, round(scores[label]["originals"]["macro_f1"], 4), "reviews", scores[label]["originals"]["reviews"],
              flush=True)
    pd.DataFrame(counter).to_csv(dest / "checkpoints.csv", index=False)
    projection, detail = project(ledgers, cfg)
    projection.to_csv(dest / "projections.csv", index=False)
    detail.to_csv(dest / "projection_detail.csv", index=False)
    elig = eligibility.table(projection, ledgers, cfg["cap"], cfg=cfg, seed=cfg["seed"])
    elig.to_csv(dest / "scenario_eligibility.csv", index=False)
    effects = rx.controller_effects(ledgers, scores)
    effects.to_csv(dest / "controller_effects.csv", index=False)
    final = ledgers["baseline"].copy()
    counts = counts_table(final)
    counts.to_csv(dest / "per_class_counts.csv", index=False)
    s, table = metrics(final)
    base = projection.set_index("scenario").loc["baseline"]
    result = dict(
        run=run_dir.resolve().relative_to(ROOT).as_posix(), source_digest=current, frozen_sha256=summary["frozen_sha256"],
        model_sha256=frozen["model_sha256"], fresh_manifest_sha256=build_record["manifest_sha256"],
        fresh_seed=SEED, fresh_families=list(corpus.FRESH_FAMILIES), scored_utc=started.isoformat(),
        uploads=len(final), distinct_files=int(final.checksum.nunique()),
        macro_f1=s["macro_f1"], coverage=s["coverage"], reviews=s["reviews"], accuracy=s["accuracy"],
        accepted_accuracy=s["accepted_accuracy"],
        critical=[dict(cls=r.label, hits=int(r.hits), uploads=int(r.support), recall=float(r.recall),
                       lower95=float(r.recall_lo95), simultaneous_lower95=float(r.simultaneous_lo95))
                  for r in table.itertuples() if r.label in CRITICAL],
        targets=dict(macro_f1=bool(s["macro_f1"] >= .85),
                     critical_recall=bool(all(table.set_index("label").loc[CRITICAL].recall >= .90 - 1e-12)),
                     baseline_cost_below_100000=bool(float(base.total_rupees) < 100000)),
        baseline_projection_inr=float(base.total_rupees), baseline_reviews_5m=int(base.reviews),
        max_authorized_inr=float(max(r["lease_max_authorized"].max() for k, r in ledgers.items()
                                     if "lease_max_authorized" in r)),
        measured_local_cpu_seconds=float(final.cpu_seconds.sum()),
        rate_card_equivalent_inr=float(final.incremental_cost.sum()),
        simulated_api_inr=float(final.simulated_api_cost.sum()), actual_cash_inr=0.0,
        scenarios=elig[["scenario", "label", "macro_f1", "min_critical_recall", "coverage", "projected_total_inr",
                        "max_authorized_inr", "within_cap", "flags"]].replace({np.nan: None}).to_dict("records"))
    (dest / "summary.json").write_text(json.dumps(result, indent=2, default=float), encoding="utf-8")
    (dest / "summary.md").write_text(report(result, counts, final), encoding="utf-8")
    print(report(result, counts, final))


def report(r, counts, final):
    t = r["targets"]
    yes = lambda ok: "**met**" if ok else "**missed**"
    lines = ["# Fresh test set: scored once after the freeze", "",
             f"Frozen run `{r['run']}` (source digest `{r['source_digest'][:12]}…`, freeze `{r['frozen_sha256'][:12]}…`, "
             f"model `{r['model_sha256'][:12]}…`). Fresh set: seed {r['fresh_seed']}, layout families "
             f"{r['fresh_families']} (unused by the benchmark and the recovery studies), manifest "
             f"`{r['fresh_manifest_sha256'][:12]}…`, overlap check passed. Synthetic documents from the benchmark "
             "generator; referrals count as misses. Scored once, under the baseline controller (headline) and every "
             "other scenario (below).", "",
             f"**{r['uploads']} uploads of {r['distinct_files']} distinct underlying files** (byte copies, and "
             "credentials re-uploaded in the other identity slot, are extra uploads of one file).", "",
             "| Target | Fresh result | |", "|---|---|---|",
             f"| Macro-F1 ≥ 0.85 | {r['macro_f1']:.4f} | {yes(t['macro_f1'])} |"]
    for c in r["critical"]:
        lines.append(f"| Recall ≥ 0.90: {c['cls']} | {c['hits']}/{c['uploads']} = {c['recall']:.3f} "
                     f"(95% lower {c['lower95']:.3f}) | {yes(c['recall'] >= .90 - 1e-12)} |")
    lines += [f"| Projected baseline cost < ₹1,00,000 for 5M | ₹{r['baseline_projection_inr']:,.0f} "
              f"(largest authorization in any paced scenario ₹{r['max_authorized_inr']:,.0f}) | "
              f"{yes(t['baseline_cost_below_100000'])} |",
              f"| Human review | {r['reviews']} of {r['uploads']} uploads ({1 - r['coverage']:.1%}); "
              f"{r['baseline_reviews_5m']:,} of 5M projected | reported |", "",
              f"Measured local CPU {r['measured_local_cpu_seconds']:.1f} s; rate-card equivalent "
              f"₹{r['rate_card_equivalent_inr']:.4f}; simulated API ₹{r['simulated_api_inr']:.4f}; actual cash ₹0.", "",
              "## Per class (baseline)", "",
              "| Class | Uploads | Distinct files | Files also uploaded as the other identity class | Correct | Referred |",
              "|---|---:|---:|---:|---:|---:|"]
    for row in counts.itertuples():
        lines.append(f"| {row.true_class} | {row.uploads} | {row.distinct_files} | {row.shared_with_other_class} | "
                     f"{row.hits} | {row.referrals} |")
    lines += ["", "## Scenarios", "", "| Scenario | Label | Macro-F1 | Min critical recall | Coverage | Projected ₹ | "
              "Max authorized ₹ | Flags |", "|---|---|---:|---:|---:|---:|---:|---|"]
    for s in r["scenarios"]:
        auth = f"{s['max_authorized_inr']:,.0f}" if s["max_authorized_inr"] else "-"
        lines.append(f"| {s['scenario']} | {s['label']} | {s['macro_f1']:.4f} | {s['min_critical_recall']:.3f} | "
                     f"{s['coverage']:.3f} | {s['projected_total_inr']:,.0f} | {auth} | {s['flags']} |")
    misses = final[final.predicted_class != final.true_class]
    lines += ["", "## Misses (baseline)", "", "| True class | Decision | Reason | Format | Scan | Slot |",
              "|---|---|---|---|---|---|"]
    for x in misses.itertuples():
        lines.append(f"| {x.true_class} | {x.predicted_class} | {x.review_reason} | {x.format} | {x.scan_status} | "
                     f"{x.upload_context} |")
    return "\n".join(lines) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("build", "score"))
    p.add_argument("--output", type=Path, default=ROOT / "outputs" / "fresh_test")
    p.add_argument("--run", type=Path)
    a = p.parse_args()
    out = a.output if a.output.is_absolute() else ROOT / a.output
    if a.command == "build":
        return build(out)
    if not a.run:
        raise SystemExit("score needs --run <frozen run folder>")
    return score(a.run if a.run.is_absolute() else ROOT / a.run, out)


if __name__ == "__main__":
    main()
