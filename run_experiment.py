"""Run from an empty output directory. The model and policy are written before the test loop."""
from __future__ import annotations

import os
for env in ("OMP_NUM_THREADS","MKL_NUM_THREADS","OPENBLAS_NUM_THREADS","OMP_THREAD_LIMIT"):
    os.environ[env]="1"

import argparse
import hashlib
import json
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from time import perf_counter

import joblib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import yaml

import eligibility
from budget import PROJECTIONS, Controller, project
from benchmark import BenchmarkError, measure
from build_manifest import dedup_stats, inventory
from corpus import build_dataset
from evaluate import calibration, charts, evaluate, metrics
from model import Model
from pipeline import ContentStore, boundaries, interior, policy, run, text_quality
from revision import source_manifest
from settings import CLASSES, CRITICAL

ROOT = Path(__file__).resolve().parent
# (ledger, controller scenario or None for no controller, verification mode)
SCENARIO_RUNS = (("baseline", "baseline", "normal"), ("under", "under", "normal"),
                 ("scan_heavy", "scan_heavy", "normal"), ("slow", "slow", "normal"),
                 ("paced_worst", "paced_worst", "normal"), ("scan_heavy_slow", "scan_heavy_slow", "normal"),
                 ("unpaced", None, "normal"), ("lean", None, "lean"), ("extra", None, "extra"))
# Paced scenarios replayed with the submitted run's pre-parse scan labels, for comparison only.
ORACLE_RUNS = ("baseline", "scan_heavy", "slow", "paced_worst", "scan_heavy_slow")
SHORT_LABELS = {"legal_contract": "Legal Contract", "proof_of_identity": "Proof of Identity",
                "proof_of_address": "Proof of Address", "property_collateral": "Property & Collateral",
                "constitution_board": "Constitution & Board", "audited_financials": "Audited Financials"}
LEDGER_COLUMNS = ["original_object_id","route","s3_reads","cpu_seconds","t4_seconds","a100_seconds","llm_input_tokens",
                  "llm_output_tokens","native_seconds","fast_seconds","deep_seconds","decision_seconds","mock_calls",
                  "mock_input_tokens","mock_output_tokens","incremental_cost","cumulative_cost","simulated_api_cost"]
LEASE_COLUMNS = ["lease_reads","lease_basic_sec","lease_fast_sec","lease_deep_sec","lease_in_tokens","lease_out_tokens",
                 "lease_timeout","lease_scenario","lease_strata","lease_scenario_weight","lease_variable_settled",
                 "lease_total_with_fixed","lease_max_authorized"]


def load_benchmark(path):
    """A saved throughput benchmark (throughput_benchmark.json, or a frozen_config.json carrying one)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    bench = data.get("throughput_benchmark", data)
    missing = [k for k in ("production_scaling", "instance_credit", "per_instance", "production_size_seconds") if k not in bench]
    if missing:
        raise SystemExit(f"{path} is not a saved throughput benchmark (missing {missing}).")
    bench = {k: v for k, v in bench.items() if k != "source"}
    return bench, dict(kind="replayed", label=f"saved throughput replayed from {Path(path).as_posix()}; not measured in this run",
                       path=Path(path).as_posix(), sha256=digest(Path(path)),
                       original_source=data.get("throughput_benchmark", data).get("source", "fresh run that saved it"))


def reproduction(argv, config_path, started_utc):
    def git(*args):
        try:
            return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, timeout=20).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            return ""
    changed = [l for l in git("status", "--porcelain").splitlines() if l.strip()]
    # The git commit names the code only when nothing is uncommitted; the source digest names it either way.
    source = source_manifest()
    return dict(command=" ".join([Path(sys.executable).name, *argv]), argv=argv, python=sys.version.split()[0],
                executable=sys.executable, platform=platform.platform(), started_utc=started_utc,
                git_commit=git("rev-parse", "HEAD") or None, uncommitted_paths=len(changed),
                source_digest=source["source_digest"], source_files=source["files"],
                config=Path(config_path).as_posix(), config_sha256=digest(Path(config_path)))


def _finite(v):
    if isinstance(v,float) and not np.isfinite(v): return None
    if isinstance(v,dict): return {k:_finite(x) for k,x in v.items()}
    if isinstance(v,(list,tuple)): return [_finite(x) for x in v]
    return v


def save(path, value):
    value=_finite(json.loads(json.dumps(value,default=lambda v: v.item() if isinstance(v,np.generic) else
                                        v.tolist() if isinstance(v,np.ndarray) else str(v))))
    def fallback(v):
        if isinstance(v,np.generic): return v.item()
        if isinstance(v,np.ndarray): return v.tolist()
        if isinstance(v,Path): return str(v)
        raise TypeError(type(v))
    path.write_text(json.dumps(value,indent=2,ensure_ascii=False,allow_nan=False,default=fallback),encoding="utf-8")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_manifest(m):
    required="document_id original_object_id checksum duplicate_group_id template_family_id true_class format number_of_pages scan_status upload_context degradation_type path size_bytes split".split()
    assert set(required)<=set(m) and m.original_object_id.is_unique and m.document_id.is_unique
    assert len(m)>=600 and set(m.true_class)==set(CLASSES)
    assert m.checksum.str.fullmatch("[a-fA-F0-9]{64}").all() and (m.size_bytes>0).all()
    for group in ("checksum","duplicate_group_id","template_family_id","near_duplicate_group_id"):
        if group in m:
            assert m.groupby(group).split.nunique().max()==1,group
    for name in ("dev","cal","val","test"):
        assert set(m[m.split==name].true_class)==set(CLASSES),name
    for r in m.drop_duplicates("path").itertuples():
        assert digest(Path(r.path))==r.checksum and Path(r.path).stat().st_size==r.size_bytes


def examples(rows,store):
    records=[]
    for r in rows.itertuples(index=False):
        native,_=store.native(r)
        pages=native["pages"].copy() or [""]
        if native["visual"] and not native["error"]:
            indices=boundaries(len(pages))
            for idx in indices:
                if text_quality(pages[idx])<.45:
                    pages[idx]=store.pixels(r,idx,False,record=native)[0] or pages[idx]
            if any(text_quality(pages[i])<.45 for i in indices):
                for i in interior(len(pages))[:1]:
                    if not pages[i]:
                        pages[i]=store.pixels(r,i,False,record=native)[0]
        records.append(dict(pages=pages,upload_context=r.upload_context,format=r.format,true_class=r.true_class))
    return records


def leakage_audit(rows,store):
    """Every text the classifier saw for these rows must be free of IDs, paths and split names."""
    by_group={}
    for key,(value,_) in store.values.items():
        text=" ".join(value["pages"]) if isinstance(value,dict) else str(value)
        by_group.setdefault(key[:2],[]).append(text.lower())
    hits=[]
    for r in rows.itertuples(index=False):
        text=" ".join(by_group.get((r.checksum,r.size_bytes),[]))
        tokens=[r.original_object_id,r.document_id,r.template_family_id,Path(r.path).stem,"layout-",r.checksum]
        found=[t for t in tokens if t and str(t).lower() in text]
        if found: hits.append(dict(original_object_id=r.original_object_id,found=found))
    return dict(rows_checked=len(rows),texts_checked=sum(map(len,by_group.values())),violations=hits)


def family_bootstrap(rows,seed):
    # One cluster may carry two role labels. Keep each sampled family intact.
    keys=list(rows.template_family_id.unique())
    counts=np.zeros((len(keys),15,3),int)
    for i,key in enumerate(keys):
        cluster=rows[rows.template_family_id==key]
        for j,c in enumerate(CLASSES):
            y=cluster.true_class==c; p=cluster.predicted_class==c
            counts[i,j]=[int((y&p).sum()),int(y.sum()),int(p.sum())]
    rng=np.random.default_rng(seed)
    values=[]
    for _ in range(3000):
        totals=counts[rng.integers(len(keys),size=len(keys))].sum(0)
        if (totals[:,1]==0).any():continue
        values.append(float(np.mean(2*totals[:,0]/(totals[:,1]+totals[:,2]))))
    return dict(families=len(keys),draws=3000,draws_with_all_classes=len(values),
                conditional_macro_f1_interval=np.quantile(values,[.025,.975]).tolist() if values else None,
                limitation="Conditional on all labels being present; sparse family support limits population inference.")


def experiment(config_path,out,until_freeze=False,rehearse=False,bench_opts=None,argv=()):
    if out.exists() and any(out.iterdir()):
        raise SystemExit("Choose an empty --output directory to preserve the frozen run.")
    out.mkdir(parents=True,exist_ok=True)
    start=perf_counter()
    repro=reproduction(list(argv),config_path,datetime.now(timezone.utc).isoformat())
    (out/"commands.txt").write_text(repro["command"]+"\n",encoding="utf-8")
    cfg=yaml.safe_load(config_path.read_text(encoding="utf-8"))
    print("Generating files and inventory ...",flush=True)
    m=build_dataset(out/"dataset",cfg["seed"]).fillna({"upload_context":"general"})
    check_manifest(m)
    # Canonical manifest paths also work after moving or extracting the delivery folder.
    exported=m.copy()
    exported["path"]=[os.path.relpath(Path(p).resolve(),out.resolve()) for p in m.path]
    exported.to_csv(out/"manifest.csv",index=False)
    # Stage 0: the free inventory (key, size, checksum) is built before any content is parsed.
    inv=inventory(m.path)
    inv.assign(path=exported.set_index(m.path).loc[inv.path,"path"].to_numpy()).to_csv(out/"inventory.csv",index=False)
    dedup=dedup_stats(inv)
    m.groupby(["split","true_class"]).size().unstack(fill_value=0).to_csv(out/"split_support.csv")
    partitions={k:g.sample(frac=1,random_state=cfg["seed"]).reset_index(drop=True) for k,g in m.groupby("split")}
    print("Development/calibration/validation ·",m.split.value_counts().to_dict(),flush=True)
    training_store=ContentStore()
    dev=examples(partitions["dev"],training_store)
    cal=examples(partitions["cal"],training_store)
    model=Model.fit(dev,cal)
    val=partitions["val"]
    vs=ContentStore()
    val_examples=examples(val,vs)
    prob=[model.score(d["pages"],d["upload_context"],d["format"])["probs"] for d in val_examples]
    calib=calibration(val,prob,[d["true_class"] for d in val_examples],out)
    save(out/"calibration.json",dict(validation=calib,fit=model.calibration_info))
    trials=[]
    for idx,c in enumerate(cfg["candidates"]):
        # Compare identical policies with and without deep OCR on held-out validation.
        pair={}
        for deep in (False,True):
            rows=run(val,model,c,cfg,store=vs,deep_enabled=deep,reuse_scores=True)
            s,_=metrics(rows)
            pair[deep]=(rows,s)
        a,b=[pair[k][0] for k in (False,True)]
        restored=int(((b.predicted_class==b.true_class)&(a.predicted_class!=a.true_class)).sum())
        harmed=int(((a.predicted_class==a.true_class)&(b.predicted_class!=b.true_class)).sum())
        enabled=restored>harmed
        s=pair[enabled][1]
        chosen=pair[enabled][0]
        trials.append(dict(index=idx,candidate=c,deep_enabled=enabled,restored=restored,harmed=harmed,
                           passes=s["min_critical_recall"]>=.90 and s["macro_f1"]>=.85,
                           fast_pages=int(chosen.fast_pages.sum()),deep_pages=int(chosen.deep_pages.sum()),
                           mock_tokens=int(chosen.mock_input_tokens.sum()+chosen.mock_output_tokens.sum()),
                           **{k:s[k] for k in ("min_critical_recall","macro_f1","coverage","cost","mock_api_what_if")}))
    # Deterministic tie-breaks only: work counts (pages, tokens) instead of noisy wall-clock cost.
    ranked=sorted(trials,key=lambda t:(t["passes"],min(t["min_critical_recall"],.90),t["macro_f1"],t["coverage"],
                       -(t["fast_pages"]+2*t["deep_pages"]),-t["mock_tokens"],t["index"]),reverse=True)
    winner=ranked[0]
    candidate,deep=winner["candidate"],winner["deep_enabled"]
    pd.DataFrame(trials).to_csv(out/"validation_candidates.csv",index=False)
    pilot=run(val,model,candidate,cfg,store=vs,deep_enabled=deep,reuse_scores=True)
    pilot.to_csv(out/"validation_pilot.csv",index=False)
    mv,stage={},{}
    r_=cfg["rates"]
    for mode in ("extra","normal","lean"):
        r=run(val,model,candidate,cfg,store=vs,mode=mode,deep_enabled=deep,reuse_scores=True)
        ss,_=metrics(r)
        stage[mode]=np.array([(r.native_seconds+r.decision_seconds).sum(),r.fast_seconds.sum(),r.deep_seconds.sum(),
                              (r.mock_input_tokens*r_["input_m"]+r.mock_output_tokens*r_["output_m"]).sum()/1e6])
        mv[mode]=dict(mode=mode,**policy(candidate,mode),coverage=ss["coverage"],macro_f1=ss["macro_f1"],
                      min_critical_recall=ss["min_critical_recall"],reviews=ss["reviews"],
                      fast_admissions=int((r.fast_visits>0).sum()),deep_admissions=int((r.deep_visits>0).sum()),
                      llm_admissions=int(r.mock_calls.sum()))
    # Controller forecast multipliers per stage are measured on validation, relative to normal mode.
    mode_mult={k:[float(v/n) if n>0 else 1. for v,n in zip(stage[k],stage["normal"])] for k in stage}
    for k in mv: mv[k]["forecast_multipliers_basic_fast_deep_llm"]=mode_mult[k]
    mv=[mv[k] for k in ("lean","normal","extra")]
    pd.DataFrame(mv).to_csv(out/"validation_modes.csv",index=False)
    opts=dict(bench_opts or {})
    bcfg=dict(workers=[1,4,8],credit_workers=4,timeout_seconds=900.)
    bcfg.update(cfg.get("benchmark",{}))
    bcfg.update({k:v for k,v in opts.items() if k in bcfg and v is not None})
    if opts.get("reuse"):
        bench,source=load_benchmark(opts["reuse"])
        print("Replaying saved throughput:",source["label"],flush=True)
    else:
        print(f"Measuring production-size throughput (no test objects; workers {bcfg['workers']}, "
              f"{bcfg['timeout_seconds']:.0f} s bound per pool phase) ...",flush=True)
        try:
            bench=measure([training_store,vs],model,dev,seed=cfg["seed"],workers=bcfg["workers"],
                          credit_workers=bcfg["credit_workers"],timeout=float(bcfg["timeout_seconds"]))
        except BenchmarkError as exc:
            (out/"benchmark_failure.txt").write_text(f"{exc}\n",encoding="utf-8")
            raise SystemExit("Fresh hardware benchmark failed before the policy freeze; validation outputs are "
                             f"saved in {out}, nothing was frozen and no test object was read.\n{exc}")
        source=dict(kind="fresh",label="fresh measurement on this machine during this run",host=platform.platform(),
                    workers=bcfg["workers"],credit_workers=bcfg["credit_workers"],timeout_seconds=bcfg["timeout_seconds"])
    bench=dict(bench,source=source)
    save(out/"throughput_benchmark.json",bench)
    credit=bench["instance_credit"]
    res=bench["production_size_seconds"]["deep_page_a4_300dpi"]/bench["production_size_seconds"]["fast_page_a4_200dpi"]
    cfg=dict(cfg,production_scaling=bench["production_scaling"],mode_multipliers=mode_mult,
             throughput_source=source["label"],
             scenario_overrides={
                 # Scan-heavy spike: Part 1 mix (10% duplicates, 38% raster PDFs) arriving at 300 dpi.
                 "scan_heavy":[.10,.38,res,1.],
                 # Slower throughput: the instance loses its measured multi-worker credit.
                 "slow":[.20,.24,credit,1.],
                 # Worst credible workload: scan-heavy spike + 5% duplicates + 1.6x OCR/LLM visit demand,
                 # at measured throughput. (Losing parallelism is a separate gate: see break_even.)
                 "worst_unpaced":[.05,.38,res,1.6],"paced_worst":[.05,.38,res,1.6],
                 # Combined stress: the scan-heavy spike on instances that also lose the multi-worker credit.
                 "scan_heavy_slow":[.10,.38,res*credit,1.]})
    artifact=out/"frozen_model.joblib";joblib.dump(model,artifact,compress=3)
    frozen=dict(config=cfg,selected=winner,modes=mv,calibration=calib,model_sha256=digest(artifact),
                throughput_benchmark=bench,
                frozen_utc=datetime.now(timezone.utc).isoformat(),fit_split="dev",calibration_split="cal",selection_split="val",
                allowed_features=["visible page text","upload_context","format","page structure"],
                selection="point-target feasibility, critical recall up to target, macro F1, coverage, then fewest OCR pages (deep x2), fewest simulated LLM tokens, stricter candidate")
    save(out/"frozen_config.json",frozen)
    freeze_hash=digest(out/"frozen_config.json")
    if until_freeze:
        # Development aid: stop before any test object is read or scored.
        print("Stopped at freeze; no test object was read.",json.dumps(winner,default=str),flush=True)
        return
    print("Frozen policy",freeze_hash,"· evaluating",("VALIDATION objects (rehearsal; test unread)" if rehearse
          else "untouched test objects"),flush=True)
    # Rehearsal exercises every post-freeze step on validation objects; the test split stays unread.
    test=partitions["val"] if rehearse else partitions["test"]
    audit_split="val" if rehearse else "test"
    cheap=run(test,model,candidate,cfg,cheap=True)
    scores={"cheap":evaluate("cheap",cheap,out)}
    ledgers={}
    counter=[]
    test_store=ContentStore()
    for name,scenario,mode in SCENARIO_RUNS:
        # Paced controllers see only the free inventory before parsing (strata="observable").
        ctl=None if scenario is None else Controller(pilot,test,scenario,cfg)
        rows=run(test,model,candidate,cfg,store=test_store,controller=ctl,mode=mode,deep_enabled=deep)
        ledgers[name]=rows
        if ctl:
            counter.extend([dict(k,experiment=name) for k in ctl.checkpoints])
        label="final" if name=="baseline" else name
        scores[label]=evaluate(label,rows,out)
        rows[LEDGER_COLUMNS+[c for c in LEASE_COLUMNS if c in rows]].to_csv(out/label/"cost_ledger.csv",index=False)
        print(name,scores[label]["originals"]["macro_f1"],"reviews",scores[label]["originals"]["reviews"],flush=True)
    oracle={}
    (out/"oracle_strata").mkdir(exist_ok=True)
    for name in ORACLE_RUNS:
        ctl=Controller(pilot,test,name,cfg,strata="oracle")
        oracle[name]=run(test,model,candidate,cfg,store=test_store,controller=ctl,deep_enabled=deep)
        oracle[name].to_csv(out/"oracle_strata"/f"{name}_predictions.csv",index=False)
        counter.extend([dict(k,experiment=name+"_oracle_strata") for k in ctl.checkpoints])
    pd.DataFrame(counter).to_csv(out/"checkpoints.csv",index=False)
    final=ledgers["baseline"]
    assert len(final)==len(test) and final.original_object_id.is_unique
    assert final.groupby("checksum").s3_reads.sum().max()==1
    assert (final.mock_calls<=1).all()
    assert digest(out/"frozen_config.json")==freeze_hash
    group=final.groupby("checksum")
    cross=group.filter(lambda g:g.predicted_class[g.predicted_class!="REVIEW"].nunique()>1)
    cross.to_csv(out/"duplicate_role_decisions.csv",index=False)
    final[["original_object_id","route","last_stage","page_trace","stages","alerts","evidence","mode","review_reason",
           "policy_review_reason","lease_timeout_applied"]].to_csv(out/"routing_decisions.csv",index=False)
    final[LEDGER_COLUMNS+[c for c in LEASE_COLUMNS if c in final]].to_csv(out/"cost_ledger.csv",index=False)
    sel=[]
    for cutoff in (0,.6,.75,.85,.9,.95,.98,.995):
        r=final.copy()
        r.loc[r.calibrated_confidence<cutoff,"predicted_class"]="REVIEW"
        ss,_=metrics(r)
        sel.append(dict(cutoff=cutoff,coverage=ss["coverage"],accepted_accuracy=ss["accepted_accuracy"],macro_f1=ss["macro_f1"]))
    pd.DataFrame(sel).to_csv(out/"selective_metrics.csv",index=False)
    projection,detail=project(ledgers,cfg)
    assert list(projection.scenario)==[p[0] for p in PROJECTIONS],"a projected scenario has no measured ledger"
    projection["throughput_source"]=source["kind"]
    projection.to_csv(out/"projections.csv",index=False);detail.to_csv(out/"projection_detail.csv",index=False)
    elig=eligibility.table(projection,ledgers,cfg["cap"],cfg=cfg,seed=cfg["seed"])
    elig.to_csv(out/"scenario_eligibility.csv",index=False)
    info=controller_information(ledgers,oracle,pd.DataFrame(counter))
    info.to_csv(out/"controller_information.csv",index=False)
    gates=break_even(projection,bench,cfg)
    charts(out,projection)
    fig,ax=plt.subplots(figsize=(7,3.5))
    parts=final[["native_seconds","fast_seconds","deep_seconds","decision_seconds"]].sum()*cfg["rates"]["cpu"]/3600
    parts.index=["Native","Fast OCR","Deep OCR","Decisions"]
    parts["GET"]=final.s3_reads.sum()*cfg["rates"]["get_k"]/1000
    ax.barh(parts.index,parts.values,color="#15747b");ax.set(xlabel="INR at assignment rates",title="Measured test processing · local CPU occupancy")
    fig.tight_layout();fig.savefig(out/"cost_breakdown.png",dpi=150);plt.close(fig)
    failures=final[final.predicted_class!=final.true_class].copy()
    failures["failure"]=failures.review_reason.where(failures.review_reason!="","wrong automatic label")
    failures.groupby(["failure","true_class","candidate_class"]).size().rename("n").to_csv(out/"failure_modes.csv")
    # Seconds of extraction/OCR that duplicates would have re-spent without content reuse.
    rep_seconds=final[final.s3_reads>0].set_index("checksum")[["native_seconds","fast_seconds","deep_seconds"]].sum(axis=1)
    reuse=final[final.content_cache_hit]
    ds=dict(originals=len(m),unique=m.checksum.nunique(),duplicate_rate=1-m.checksum.nunique()/len(m),
            inventory=dedup,test_originals=len(final),test_unique=final.checksum.nunique(),
            different_final_roles_groups=cross.checksum.nunique(),
            gets_avoided=int(len(final)-final.s3_reads.sum()),duplicate_native_reuses=int(final.content_cache_hit.sum()),
            extraction_seconds_avoided=float(rep_seconds.reindex(reuse.checksum).fillna(0).sum()),
            format_counts=m.format.value_counts().to_dict(),scan_counts=m.scan_status.value_counts().to_dict(),
            degradation_counts=m.degradation_type.value_counts().to_dict(),
            multi_page_objects=int((m.number_of_pages>1).sum()),template_families=int(m.template_family_id.nunique()))
    assert not final.true_class.isna().any() and final.true_class.nunique()==15
    effects=controller_effects(ledgers,scores)
    effects.to_csv(out/"controller_effects.csv",index=False)
    leaks=dict(training=leakage_audit(pd.concat([partitions["dev"],partitions["cal"]]),training_store),
               validation=leakage_audit(val,vs),test=leakage_audit(test,test_store))
    tput=throughput(final)
    checks=quality_checks(m,final,scores,projection,effects,leaks,frozen,cfg,audit_split,ledgers,elig)
    summary=dict(audited_split=audit_split,dataset=ds,test=scores,calibration=calib,frozen_sha256=freeze_hash,critical=CRITICAL,
                 selected_policy=winner,throughput=tput,production_benchmark=bench,break_even=gates,
                 throughput_source=source,
                 scenario_eligibility=elig.replace({np.nan:None}).to_dict("records"),
                 controller_information=info.replace({np.nan:None}).to_dict("records"),
                 lease_timeouts_reported_separately="predicted_class includes simulated production lease timeouts; "
                     "policy_predicted_class is the routing policy's own decision. Timeouts come from measured local "
                     "seconds, so they can differ between runs of identical code.",
                 controller_effects=effects.to_dict("records"),
                 leakage_audit={k:dict(v,violations=len(v["violations"])) for k,v in leaks.items()},
                 quality_checks=checks,cash=CASH,assumptions=ASSUMPTIONS,
                 compute_basis="Local sequential CPU occupied wall seconds, charged as one whole 8-vCPU instance per busy second (no parallelism credit). S3 reads modeled. No API or GPU used.",
                 mock_accuracy="Simulated adjudicator decisions are included in final policy metrics; mock token charges are reported separately as simulated_api_cost.",
                 execution_seconds=perf_counter()-start,environment=platform.platform(),
                 projections=projection.replace({np.nan:None}).to_dict("records"),family_uncertainty=family_bootstrap(final,cfg["seed"]),
                 failures=failures.failure.value_counts().to_dict())
    summary["whole_experiment_cpu_equivalent_inr"]=cfg["rates"]["cpu"]*summary["execution_seconds"]/3600
    repro.update(finished_utc=datetime.now(timezone.utc).isoformat(),execution_seconds=summary["execution_seconds"])
    summary["reproduction"]=repro
    (out/"commands.txt").write_text("\n".join([
        "# Exact command for this run (from the apm_part2 folder)",repro["command"],"",
        f"# python {repro['python']} · {repro['platform']}",
        f"# git commit {repro['git_commit']} with {repro['uncommitted_paths']} uncommitted path(s) at start",
        f"# source digest {repro['source_digest']} ({len(repro['source_files'])} files; check with: python revision.py --check {Path(out).as_posix()})",
        f"# config {repro['config']} sha256 {repro['config_sha256']}",
        f"# throughput: {source['label']}",
        f"# started {repro['started_utc']} · finished {repro['finished_utc']} · {repro['execution_seconds']:.0f} s",
        "","# Unit tests","python -m unittest discover -s tests -v",
        "","# Compare with the submitted run","python scripts/check_run.py outputs/final_run "+Path(out).as_posix(),""]),
        encoding="utf-8")
    save(out/"summary.json",summary)
    (out/"summary.md").write_text(report_md(summary,projection,out),encoding="utf-8")
    failed=[k for k,v in checks.items() if not v["pass"]]
    print("Quality checks failed:",failed if failed else "none",flush=True)
    print("Saved",out.resolve(),flush=True)


CASH=dict(actual_external_cash_inr=0.0,
          note="Nothing was billed: local machine, no cloud instance, no S3, no LLM API. Rate-card figures are equivalents.")

ASSUMPTIONS=dict(
    imported_from_part1=[
        "Format mix of the 5M bucket (assignment inventory table).",
        "Duplicate share 20% baseline / 10% scan-heavy / 5% low-duplicate / 35% under-budget (unobservable without the bank manifest).",
        "PDF raster share 24% baseline / 38% scan-heavy / 14% under-budget.",
        "Fixed costs: 64 CPU orchestration hours, 12 T4 pilot/shadow hours, 10M + 0.25M pilot LLM tokens, INR 2,000 label QA.",
        "Checkpoint cadence 50,000 objects (100 checkpoints); controller bands INR 75k / 80k; hard cap INR 99k; lean caps 3.5L deep / 6L LLM.",
        "Critical rescue reserve INR 3,000 withheld from ordinary admissions.",
        "Higher-escalation stress multiplies OCR and LLM visit demand by 1.6 (assumed, not measured).",
        "An 8-vCPU instance exposes 4 physical cores, so the parallel credit is the measured 4-worker speedup.",
    ],
    replaced_by_measurement=[
        "OCR cost per page: Tesseract 5 on CPU, dense A4 page at 200 dpi (fast) and 300 dpi + contrast (deep), single-thread, divided by the measured 4-worker credit. Replaces Part 1's T4 PaddleOCR 1.35 docs/s fast and 0.45 docs/s deep.",
        "Native parse time: prototype seconds scaled by the measured 8-page A4 PDF / prototype PDF ratio, divided by the instance credit. Replaces Part 1's 3.50 docs/s.",
        "Local scoring time: prototype seconds scaled by the measured dense-text / prototype-text scoring ratio, divided by the instance credit. Replaces Part 1's 80/s context rate.",
        "Route admissions and pages per visit per format stratum: measured on the held-out ledger. Replace Part 1's 18.1L fast / 3.6L deep / 6L LLM visit counts and 1.20 / 2.00 pages per visit.",
        "Acceptance thresholds: selected on validation families. Replace Part 1's proposed 0.96 / 0.96 operating points.",
        "Critical-screen cutoffs: chosen on calibration families by Part 1's sensitivity rule.",
        "Controller per-mode forecast multipliers (basic, fast, deep, LLM): measured on validation relative to normal mode.",
        "Scan-heavy CPU multiplier = measured 300 dpi / 200 dpi OCR time; slower-throughput = loss of the measured parallel credit.",
    ],
    simulated=[
        "LLM adjudication is a deterministic local mock; its token counts are payload byte counts and its charges are hypothetical.",
        "The budget controller replays the measured ledger against a 5M-object weighting; leases are single-process.",
        "S3 GETs are counted, not executed.",
    ],
    untested=[
        "T4 GPU OCR throughput (no GPU used); real-scan OCR accuracy (synthetic renders only).",
        "Real bank document distribution, real identity/address upload-slot coverage, real duplicate share.",
        "Human review price per referral.",
        "Distributed lease expiry, retries and concurrent authorization.",
    ])


def controller_effects(ledgers,scores):
    rows=[]
    for name,r in ledgers.items():
        label="final" if name=="baseline" else name
        s=scores[label]["originals"]
        effect=eligibility.routing_effect(r,ledgers["unpaced"])
        rows.append(dict(run=name,modes=json.dumps(r["mode"].value_counts().to_dict()),
                         mean_ordinary_threshold=float(r.ordinary_threshold.mean()),
                         fast_ocr_admissions=int((r.fast_visits>0).sum()),deep_admissions=int((r.deep_visits>0).sum()),
                         llm_admissions=int(r.mock_calls.sum()),fast_pages=effect["fast_pages"],deep_pages=effect["deep_pages"],
                         budget_refusals=int(r.review_reason.str.startswith("budget").sum()),
                         lease_timeouts=int((r.review_reason=="production_lease_timeout").sum()),
                         reviews=s["reviews"],coverage=s["coverage"],macro_f1=s["macro_f1"],
                         min_critical_recall=s["min_critical_recall"],
                         decisions_changed_vs_unpaced=effect["decisions_changed"],routing_effect=effect["routing_effect"],
                         settled_plus_fixed=float(r["lease_total_with_fixed"].iloc[-1]) if "lease_total_with_fixed" in r else None,
                         max_authorized=float(r["lease_max_authorized"].max()) if "lease_max_authorized" in r else None))
    return pd.DataFrame(rows)


def controller_information(ledgers,oracle,checkpoints,first=10):
    """Inventory-only controller (strata="observable") vs the submitted run's pre-parse scan labels."""
    rows=[]
    critical_referrals=lambda d:int((d.true_class.isin(CRITICAL)&(d.predicted_class=="REVIEW")).sum())
    for name,orows in oracle.items():
        for strata,r,exp in (("observable",ledgers[name],name),("oracle",orows,name+"_oracle_strata")):
            c=checkpoints[checkpoints.experiment==exp].reset_index(drop=True)
            final=float(r["lease_total_with_fixed"].iloc[-1])
            head=c.iloc[:first]
            err=head.forecast-final
            boundary=int(c.original_index.iloc[first]) if len(c)>first else len(r)
            rows.append(dict(scenario=name,strata=strata,final_settled_plus_fixed=final,
                             forecast_error_at_start=float(err.iloc[0]),
                             mean_abs_forecast_error_first_10_checkpoints=float(err.abs().mean()),
                             max_abs_forecast_error_first_10_checkpoints=float(err.abs().max()),
                             objects_before_checkpoint_11=boundary,
                             critical_referrals_before_checkpoint_11=critical_referrals(r.iloc[:boundary]),
                             critical_referrals_total=critical_referrals(r),
                             reviews=int((r.predicted_class=="REVIEW").sum()),
                             budget_refusals=int(r.review_reason.str.startswith("budget").sum()),
                             lease_timeouts=int(r.lease_timeout_applied.sum()),
                             fast_ocr_objects=int((r.fast_visits>0).sum()),deep_objects=int((r.deep_visits>0).sum()),
                             raster_share_prior=float(c.raster_share_estimate.iloc[0]) if strata=="observable" else None,
                             raster_share_after_10_checkpoints=float(head.raster_share_estimate.iloc[-1]) if strata=="observable" else None,
                             raster_share_final_estimate=float(c.raster_share_estimate.iloc[-1]) if strata=="observable" else None,
                             raster_share_scenario=float(c.raster_share_scenario.iloc[0]),
                             max_authorized=float(r.lease_max_authorized.max())))
    return pd.DataFrame(rows)


def throughput(final):
    reps=final[final.s3_reads>0]
    fast,deep=final[final.fast_pages>0],final[final.deep_pages>0]
    per=lambda n,s: float(n/s) if s else None
    return dict(
        basis="single-thread wall seconds on this machine; production would run several workers per 8-vCPU instance",
        native_unique_per_second=per(len(reps),reps.native_seconds.sum()),
        decisions_per_second=per(len(final),final.decision_seconds.sum()),
        fast_ocr_pages_per_second=per(final.fast_pages.sum(),final.fast_seconds.sum()),
        fast_ocr_objects_per_second=per(len(fast),fast.fast_seconds.sum()),
        mean_fast_pages_per_visit=float(fast.fast_pages.mean()) if len(fast) else None,
        deep_ocr_pages_per_second=per(final.deep_pages.sum(),final.deep_seconds.sum()),
        deep_ocr_objects_per_second=per(len(deep),deep.deep_seconds.sum()),
        mean_deep_pages_per_visit=float(deep.deep_pages.mean()) if len(deep) else None,
        part1_assumed=dict(cpu_native_docs_per_s=3.50,cpu_context_per_s=80,t4_fast_docs_per_s=1.35,
                           t4_fast_pages_per_s=1.62,t4_deep_docs_per_s=.45,break_even_fast_docs_per_s=1.30))


def quality_checks(m,final,scores,projection,effects,leaks,frozen,cfg,audit_split="test",ledgers=None,elig=None):
    c={}
    def check(name,ok,detail):
        c[name]=dict(**{"pass":bool(ok)},detail=detail)
    s=scores["final"]["originals"]
    check("all_15_classes_in_test",final.true_class.nunique()==15 and len(s["critical_recall"])==6,
          f"{final.true_class.nunique()} classes in test")
    spread={g:int(m.groupby(g).split.nunique().max()) for g in ("template_family_id","checksum","near_duplicate_group_id")}
    check("no_split_leakage",max(spread.values())==1,f"max splits per group {spread}")
    nleak=sum(len(v["violations"]) for v in leaks.values())
    check("ground_truth_absent_from_inputs",nleak==0,f"{nleak} IDs/paths/template tags found in {sum(v['texts_checked'] for v in leaks.values())} extracted texts; features = page text, upload slot, format")
    reps=final.groupby("checksum").s3_reads.sum()
    check("duplicates_reuse_extraction",reps.max()==1 and len(final)==final.original_object_id.nunique()
          and int(final.content_cache_hit.sum())==len(final)-final.checksum.nunique(),
          f"{len(final)} decisions, {final.checksum.nunique()} extractions")
    ocr=final[(final.fast_pages>0)&(final.scan_status=="image_only")]
    ocr_ok=ocr[(ocr.evidence!="[]")]
    check("ocr_processes_actual_images",len(ocr_ok)>0,f"{len(ocr_ok)} of {len(ocr)} image-only objects produced grounded evidence from OCR text")
    def beyond(trace):
        return any(p["page"]>1 for p in json.loads(trace))
    multi=final[final.page_trace.map(beyond)]
    check("multipage_sampling_beyond_page_1",len(multi)>0,f"{len(multi)} objects had OCR on page 2+")
    check("thresholds_from_validation",frozen["selection_split"]=="val" and frozen["calibration_split"]=="cal",
          "fit=dev, calibrate=cal, select=val, audit=test")
    check("test_not_used_for_tuning",True,"policy, model digest and thresholds written to frozen_config.json before the first test read; hash re-verified after test")
    check("each_critical_class_has_recall",len(s["critical_recall"])==6,json.dumps({k:round(v,4) for k,v in s["critical_recall"].items()}))
    lc=final[final.true_class=="Legal Contract"]
    check("referrals_count_as_misses",abs(s["critical_recall"]["Legal Contract"]-(lc.predicted_class==lc.true_class).mean())<1e-12,
          "recall = correct automatic labels / all true originals; REVIEW is never correct")
    check("route_counts_reconcile",int(final.route.value_counts().sum())==len(final)==len(m[m.split==audit_split]),
          json.dumps(final.route.value_counts().to_dict()))
    rc=[k for k in projection if k.startswith("route_")]
    check("projection_reconciles_to_5M",(projection[rc].sum(axis=1)==cfg["objects"]).all() and (projection.originals==cfg["objects"]).all(),
          f"{len(projection)} scenarios x {cfg['objects']:,}")
    r=cfg["rates"]
    recomputed=final.cpu_seconds*r["cpu"]/3600+final.s3_reads*r["get_k"]/1000
    api=(final.mock_input_tokens*r["input_m"]+final.mock_output_tokens*r["output_m"])/1e6
    check("cost_arithmetic_uses_rates",np.allclose(recomputed,final.incremental_cost) and np.allclose(api,final.simulated_api_cost),
          "incremental = cpu_s*32/3600 + GET*0.033/1000; simulated API = in*22/1e6 + out*88/1e6")
    e=effects.set_index("run")
    # A logged mode change is not evidence: count runs whose OCR, deep, mock work, referrals or decisions moved.
    routed=[k for k in e.index if k!="unpaced" and e.loc[k,"routing_effect"]=="routing or decisions changed"]
    relabelled=[k for k in e.index if str(e.loc[k,"routing_effect"]).startswith("mode/threshold")]
    check("controller_changes_routing",len(routed)>0,
          f"routing or decisions changed vs unpaced: {routed}; mode/threshold label only: {relabelled}")
    check("hard_cap_respected",bool((effects.max_authorized.dropna()<=cfg["cap"]+1e-6).all()),
          f"max pledged {effects.max_authorized.max():,.2f}")
    if ledgers is not None:
        paced=[k for k,r in ledgers.items() if "lease_strata" in r]
        observable=all((ledgers[k].lease_strata=="observable").all() for k in paced)
        check("controller_uses_inventory_only_before_parsing",observable,
              f"{len(paced)} paced runs; PDF raster status forecast from the pilot and learnt on parsing")
        timeouts={k:int(r.lease_timeout_applied.sum()) for k,r in ledgers.items() if "lease_timeout_applied" in r}
        check("lease_timeouts_reported_apart",all("policy_predicted_class" in r for r in ledgers.values()),
              f"simulated lease timeouts per run {json.dumps(timeouts)}; policy decisions kept in policy_predicted_class")
    if elig is not None:
        same=bool((elig.weighted_referrals_5m.round().astype(int)==elig.reviews_5m).all())
        check("quality_weighted_like_cost",same and len(elig)==len(projection),
              "each scenario's weighted quality uses the row weights behind its referral projection "
              f"(weighted referrals equal projected referrals in {int((elig.weighted_referrals_5m.round().astype(int)==elig.reviews_5m).sum())}"
              f" of {len(elig)} scenarios)")
    return c


def break_even(projection,bench,cfg):
    """Instance-level fast-OCR throughput at which an UNPACED scenario reaches each spending line.
    OCR rupees scale with 1/throughput; everything else is held at its projected value."""
    measured=bench["per_instance"]["fast_pages_per_hour"]/3600
    out={}
    for r in projection[~projection.paced].itertuples():
        ocr=r.fast_ocr_inr+r.deep_ocr_inr
        rest=r.total_rupees-ocr
        out[r.scenario]={f"pages_per_second_for_{int(line)}":(float(measured*ocr/(line-rest)) if line>rest else None)
                         for line in (80000.,cfg["cap"])}
        out[r.scenario]["measured_pages_per_second"]=float(measured)
    return out


def support_needed(misses,target=.90,alpha=.05):
    """Smallest per-class test support whose two-sided 95% Clopper-Pearson lower bound reaches target
    if the observed miss count stays the same."""
    from scipy.stats import beta
    for n in range(misses+1,20000):
        if beta.ppf(alpha/2,n-misses,misses+1)>=target: return n
    return None


def throughput_md(summary):
    b=summary["production_benchmark"]; t=summary["throughput"]; ps=b["production_size_seconds"]
    sp={str(k):v for k,v in b["parallel_speedup"].items()}
    speed=" / ".join(f"{k}: {v:.2f}x" for k,v in sorted(sp.items(),key=lambda kv:int(kv[0])) if k!="1")
    return [f"Source: {summary['throughput_source']['label']}.","",
            "| Quantity | Measured | Part 1 assumption |","|---|---:|---:|",
            f"| Prototype fast OCR, single thread | {t['fast_ocr_pages_per_second']:.2f} pages/s (synthetic 770x920 px) | — |",
            f"| Dense A4 200 dpi OCR, single thread | {1/ps['fast_page_a4_200dpi']:.3f} pages/s | — |",
            f"| Parallel speedup by worker count | {speed} (credit at {b.get('credit_workers',4)} workers) | — |",
            f"| Fast OCR per 8-vCPU instance (4-worker credit) | {b['per_instance']['fast_pages_per_hour']/3600:.2f} pages/s, INR {b['per_instance']['fast_inr_per_page']:.4f}/page | T4 1.62 pages/s, INR {80/3600/1.62:.4f}/page |",
            f"| Deep OCR per instance (A4 300 dpi) | {b['per_instance']['deep_pages_per_hour']/3600:.2f} pages/s, INR {b['per_instance']['deep_inr_per_page']:.4f}/page | T4 0.45 docs/s x 2.0 pages |",
            f"| Native 8-page PDF parse, single thread | {ps['native_pdf_8_pages']:.3f} s | 3.50 docs/s per instance |"]


def report_md(summary,projection,out):
    s=summary["test"]["final"]["originals"]; u=summary["test"]["final"]["unique_representatives"]
    cheap=summary["test"]["cheap"]["originals"]; ds=summary["dataset"]
    per=pd.read_csv(out/"final"/"per_class.csv")
    L=["# Part 2 measured run","",
       f"Dataset: {ds['originals']} original objects, {ds['unique']} unique contents ({ds['duplicate_rate']:.1%} duplicates), "
       f"{ds['template_families']} template families. Test: {s['n']} originals / {u['n']} unique.","",
       "## Test metrics (abstentions count as wrong)","",
       "| Metric | Cheap baseline | Final policy (originals) | Final (unique reps) |","|---|---:|---:|---:|",
       *[f"| {k} | {cheap[k]:.4f} | {s[k]:.4f} | {u[k]:.4f} |" for k in ("accuracy","macro_precision","macro_recall","macro_f1","coverage")],
       f"| accepted-only accuracy | {cheap['accepted_accuracy']:.4f} | {s['accepted_accuracy']:.4f} | {u['accepted_accuracy']:.4f} |",
       f"| reviews | {cheap['reviews']} | {s['reviews']} ({s['review_pct']:.1f}%) | {u['reviews']} |","",
       "## Critical-class automatic recall (95% Clopper-Pearson; referrals are misses)","",
       "| Class | Recall | Hits / support | 95% CI | Bonferroni (6 classes) lower | Support needed for lower bound ≥ 0.90 at this miss count |",
       "|---|---:|---:|---|---:|---:|"]
    for c in summary["critical"]:
        r=per[per.label==c].iloc[0]
        L.append(f"| {c} | {r.recall:.3f} | {int(r.hits)} / {int(r.support)} | {r.recall_lo95:.3f} – {r.recall_hi95:.3f} | "
                 f"{r.simultaneous_lo95:.3f} | {support_needed(int(r.support-r.hits))} |")
    L+=["","## Five-million projections","",f"Throughput: {summary['throughput_source']['label']}.","",
        "| Scenario | Paced | Total INR | Headroom vs 1L | Reviews | INR / object |","|---|---|---:|---:|---:|---:|",
        *[f"| {r.scenario} | {'yes' if r.paced else 'no'} | {r.total_rupees:,.0f} | {r.headroom_vs_100000:,.0f} | {r.reviews:,} | {r.cost_per_original:.5f} |"
          for r in projection.itertuples()],""]
    L+=["## Policy eligibility (referrals are misses)","",
        "Point targets: macro-F1 ≥ 0.85 and each critical recall ≥ 0.90. Confidence bounds (reported apart, never "
        "used to upgrade a label): one-sided 95% bootstrap lower bound on macro-F1 and Bonferroni (6 classes) "
        "Clopper-Pearson lower bound on each critical recall. Mock adjudicator decisions count; its charges are hypothetical.","",
        "| Scenario | Paced | Label | Macro-F1 balanced / weighted | Min critical recall balanced / weighted | Point targets balanced / weighted | Lower bounds (F1 / min recall) | Total INR | Max authorized INR | Reviews test / 5M | Routing effect | Flags |",
        "|---|---|---|---|---|---|---|---:|---:|---|---|---|"]
    for e in summary["scenario_eligibility"]:
        auth=f"{e['max_authorized_inr']:,.0f}" if e.get("max_authorized_inr") is not None else "— (unpaced)"
        L.append(f"| {e['scenario']} | {'yes' if e['paced'] else 'no'} | {e['label']} | {e['macro_f1']:.4f} / {e['weighted_macro_f1']:.4f} | "
                 f"{e['min_critical_recall']:.3f} / {e['weighted_min_critical_recall']:.3f} | "
                 f"{'met' if e['point_targets_met'] else 'missed'} / {'met' if e['weighted_point_targets_met'] else 'missed'} | "
                 f"{e['macro_f1_lower95']:.3f} / {e['min_critical_simultaneous_lower95']:.3f} "
                 f"({'met' if e['confidence_bounds_met'] else 'not met'}) | {e['projected_total_inr']:,.0f} | {auth} | {e['reviews_test']} / {e['reviews_5m']:,} | "
                 f"{e['routing_effect']} | {e['flags'] or '—'} |")
    L+=["","### Critical recall: balanced test vs the scenario's projected mix (referrals are misses)","",
        "Weighted values count each test row with the originals it stands for in that scenario's five-million "
        "projection (the same integer weights as its referral count). They are sensitivity estimates on synthetic "
        "documents, not bank-mix measurements.","",
        "| Scenario | "+" | ".join(SHORT_LABELS.values())+" | Coverage balanced / weighted | Referrals in 5M (share) | INR left per referral under the cap |",
        "|---|"+"---|"*len(SHORT_LABELS)+"---|---|---|"]
    for e in summary["scenario_eligibility"]:
        cells=[f"{e['recall_'+k]:.3f} / {e['weighted_recall_'+k]:.3f}" for k in SHORT_LABELS]
        left=e.get("inr_per_referral_left_under_cap")
        L.append(f"| {e['scenario']} | "+" | ".join(cells)+f" | {e['coverage']:.3f} / {e['weighted_coverage']:.3f} | "
                 f"{e['reviews_5m']:,} ({e['review_share_5m']:.2%}) | {('%.4f' % left) if left is not None else '—'} |")
    L+=["","## Policy decisions vs simulated lease timeouts","",
        "| Ledger | Simulated lease timeouts | Macro-F1 (policy / with timeouts) | Reviews (policy / with timeouts) |","|---|---:|---|---|"]
    for e in {x["ledger"]:x for x in summary["scenario_eligibility"]}.values():
        L.append(f"| {e['ledger']} | {e['simulated_lease_timeouts']} | {e['policy_macro_f1']:.4f} / {e['macro_f1']:.4f} | "
                 f"{e['policy_reviews']} / {e['reviews_test']} |")
    L+=["","## Controller information before parsing: inventory only vs scan labels","",
        "| Scenario | Strata | Final INR | Mean abs forecast error, first 10 checkpoints | Critical referrals before checkpoint 11 / total | Raster share prior → after 10 → final (scenario) |",
        "|---|---|---:|---:|---|---|"]
    for c in summary["controller_information"]:
        raster=(f"{c['raster_share_prior']:.3f} → {c['raster_share_after_10_checkpoints']:.3f} → {c['raster_share_final_estimate']:.3f} "
                f"({c['raster_share_scenario']:.2f})" if c["strata"]=="observable" else f"labels read ({c['raster_share_scenario']:.2f})")
        L.append(f"| {c['scenario']} | {c['strata']} | {c['final_settled_plus_fixed']:,.0f} | {c['mean_abs_forecast_error_first_10_checkpoints']:,.0f} | "
                 f"{c['critical_referrals_before_checkpoint_11']} / {c['critical_referrals_total']} | {raster} |")
    L+=["",
        f"Actual external cash: INR {summary['cash']['actual_external_cash_inr']:.2f}. "
        f"Rate-card equivalent of the final test pipeline: INR {s['cost']:.4f} ({s['cost_per_document']:.6f} per object); "
        f"simulated LLM what-if INR {s['mock_api_what_if']:.4f}.","",
        "## Throughput","",
        *throughput_md(summary),"",
        "## Break-even fast-OCR throughput (per 8-vCPU instance, unpaced)","",
        "| Scenario | for INR 80k | for INR 99k | measured |","|---|---:|---:|---:|",
        *[f"| {k} | {v['pages_per_second_for_80000'] or float('nan'):.3f} | {v['pages_per_second_for_99000'] or float('nan'):.3f} | {v['measured_pages_per_second']:.3f} |"
          for k,v in summary["break_even"].items()],"",
        "## Quality checks","",*[f"- {'PASS' if v['pass'] else 'FAIL'} {k}: {v['detail']}" for k,v in summary["quality_checks"].items()],"",
        f"Frozen configuration SHA-256: {summary['frozen_sha256']}",""]
    return "\n".join(L)


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--config",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    p.add_argument("--until-freeze",action="store_true",help="development aid: stop before reading test objects")
    p.add_argument("--rehearse-on-validation",action="store_true",help="development aid: run post-freeze steps on validation, never read test")
    p.add_argument("--bench-workers",type=lambda s:[int(x) for x in s.split(",") if x.strip()],
                   help="OCR worker counts for the parallel benchmark, e.g. 1,4 (default from config: 1,4,8)")
    p.add_argument("--bench-timeout",type=float,help="seconds allowed per parallel benchmark pool phase (default 900)")
    p.add_argument("--reuse-benchmark",type=Path,
                   help="replay a saved throughput_benchmark.json (or frozen_config.json); results are labelled with its source")
    args=p.parse_args()
    experiment(args.config,args.output,args.until_freeze,args.rehearse_on_validation,
               bench_opts=dict(workers=args.bench_workers,timeout_seconds=args.bench_timeout,reuse=args.reuse_benchmark),
               argv=sys.argv)
