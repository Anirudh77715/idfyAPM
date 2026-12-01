"""Evaluation on originals, and separately the first object per checksum group."""
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy.stats import beta
from sklearn.metrics import precision_recall_fscore_support

from settings import CLASSES, CRITICAL


def interval(hits, n, alpha=.05):
    if not n:
        return [0., 1.]
    return [0. if not hits else float(beta.ppf(alpha/2,hits,n-hits+1)),
            1. if hits==n else float(beta.ppf(1-alpha/2,hits+1,n-hits))]


def metrics(rows):
    y, p = rows.true_class, rows.predicted_class
    accepted = p != "REVIEW"
    pr,rc,f1,support = precision_recall_fscore_support(y,p,labels=CLASSES,zero_division=0)
    table = pd.DataFrame(dict(label=CLASSES,precision=pr,recall=rc,f1=f1,support=support))
    for i, label in enumerate(CLASSES):
        hits,n = int(((p==label)&(y==label)).sum()),int(support[i])
        table.loc[i,"hits"]=hits
        table.loc[i,["recall_lo95","recall_hi95"]]=interval(hits,n)
        table.loc[i,["simultaneous_lo95","simultaneous_hi95"]]=interval(hits,n,.05/6)
    summary=dict(n=len(rows),accuracy=float((p==y).mean()),macro_precision=float(pr.mean()),
                 macro_recall=float(rc.mean()),macro_f1=float(f1.mean()),coverage=float(accepted.mean()),
                 reviews=int((~accepted).sum()),review_pct=float(100*(~accepted).mean()),
                 accepted_accuracy=float((p[accepted]==y[accepted]).mean()) if accepted.any() else None,
                 min_critical_recall=float(table[table.label.isin(CRITICAL)].recall.min()),
                 seconds=float(rows.cpu_seconds.sum()),cost=float(rows.incremental_cost.sum()),
                 cost_per_document=float(rows.incremental_cost.mean()),
                 mock_api_what_if=float(rows.simulated_api_cost.sum()),
                 critical_recall=dict(zip(CRITICAL,[float(rc[CLASSES.index(x)]) for x in CRITICAL])))
    return summary,table


def calibration(rows, probs, labels, out):
    probs=np.asarray(probs)
    y=np.array([CLASSES.index(l) for l in labels])
    p=probs.max(1)
    correct=probs.argmax(1)==y
    tab=[]
    for i in range(10):
        mask=(p>=i/10)&((p<(i+1)/10) if i<9 else (p<=1.0000001))
        if mask.any():
            tab.append(dict(lower=i/10,n=int(mask.sum()),confidence=float(p[mask].mean()),
                            accuracy=float(correct[mask].mean())))
    bins=pd.DataFrame(tab)
    bins.to_csv(out/"calibration_bins.csv",index=False)
    fig,ax=plt.subplots(figsize=(5,4))
    ax.plot([0,1],[0,1],"--",color="gray")
    ax.scatter(bins.confidence,bins.accuracy,s=30+150*bins.n/len(y),color="#126782")
    ax.set(xlim=(0,1.02),ylim=(0,1.02),xlabel="Calibrated top-class probability",ylabel="Observed correctness",
           title="Validation reliability · occupied bins")
    fig.tight_layout(); fig.savefig(out/"calibration.png",dpi=150); plt.close(fig)
    return dict(ece=float(((bins.accuracy-bins.confidence).abs()*bins.n).sum()/len(y)),
                multiclass_brier=float(np.square(probs-np.eye(len(CLASSES))[y]).sum(axis=1).mean()),
                n=len(y),population="validation records, local classifier before policy gates")


def evaluate(name, rows, out):
    dest=out/name
    dest.mkdir(exist_ok=True)
    rows.to_csv(dest/"predictions.csv",index=False)
    overall,table=metrics(rows)
    table.to_csv(dest/"per_class.csv",index=False)
    rep=rows.drop_duplicates("duplicate_group_id")
    unique,ut=metrics(rep)
    ut.to_csv(dest/"per_class_unique.csv",index=False)
    matrix=pd.crosstab(rows.true_class,rows.predicted_class).reindex(index=CLASSES,columns=CLASSES+["REVIEW"],fill_value=0)
    matrix.to_csv(dest/"confusion.csv")
    rows[rows.review_reason!=""].review_reason.value_counts().rename("count").to_csv(dest/"review_reasons.csv")
    route=rows.groupby("route").agg(objects=("route","size"),cpu_seconds=("cpu_seconds","sum"),
                                    cost=("incremental_cost","sum"),simulated_api=("simulated_api_cost","sum"))
    route.to_csv(dest/"route_cost_time.csv")
    if name=="final":
        fig,ax=plt.subplots(figsize=(12,8))
        ax.imshow(matrix,cmap="Blues",aspect="auto")
        ax.set(yticks=range(15),yticklabels=CLASSES,xticks=range(16),xticklabels=list(range(1,16))+["R"],
               xlabel="Predicted class (assignment order), R = review",title="Held-out originals · counts")
        for (i,j),v in np.ndenumerate(matrix.values):
            if v: ax.text(j,i,str(v),ha="center",va="center",color="white" if v>matrix.values.max()/2 else "black")
        fig.tight_layout(); fig.savefig(dest/"confusion.png",dpi=150); plt.close(fig)
    return dict(originals=overall,unique_representatives=unique)


def charts(out, projection):
    fig,ax=plt.subplots(figsize=(10,4))
    projection.plot.bar(x="scenario",y="total_rupees",ax=ax,color="#126782",legend=False)
    ax.axhline(99000,ls="--",color="#b04623"); ax.set(ylabel="INR / five million objects",xlabel="")
    fig.tight_layout();fig.savefig(out/"scenario_costs.png",dpi=150);plt.close(fig)
    flowchart(out/"pipeline.png")


def flowchart(path):
    """Stage boxes (centre), accept exits (right), review exits (left), controller (far left)."""
    fig,ax=plt.subplots(figsize=(11,9.8)); ax.axis("off"); ax.set_xlim(0,11); ax.set_ylim(-.2,10)
    box=lambda x,y,w,h,t,fc,ec="#2f4f4f",fs=8.6,ls="-": (
        ax.add_patch(plt.Rectangle((x-w/2,y-h/2),w,h,fc=fc,ec=ec,lw=1.3,ls=ls)),
        ax.text(x,y,t,ha="center",va="center",fontsize=fs))
    arrow=lambda a,b,c="#333",s="-|>",ls="-": ax.annotate("",xy=b,xytext=a,arrowprops=dict(arrowstyle=s,color=c,lw=1.1,ls=ls))
    stages=[
        (9.2,"0  FREE INVENTORY  (no GET, no compute)\nGroup by SHA-256 + length; keep every original key + upload slot"),
        (7.75,"1  NATIVE PARSE + LOCAL CLASSIFIER  (CPU)\nTrue-format dispatch; text from first/last page (+ interior if weak)\nTF-IDF word+char LR, regex evidence, 6 critical OVR screens"),
        (6.15,"2  SELECTIVE FAST OCR  (CPU Tesseract, ≤3 pages)\nOnly visual pages with weak/absent text; boundaries first,\nthen page 2 / midpoint / penultimate if cover, blank or inconclusive"),
        (4.55,"3  TARGETED OCR  (≤2 pages; enabled only if it wins on validation)\nHigher-res render, autocontrast, rotation by measured OCR quality,\nunread interior pages"),
        (2.95,"4  BOUNDED ADJUDICATOR  (simulated LLM, one call)\n≤1,200 in / 32 out tokens; redacted page-indexed spans\nreturns class ID + span ID; span verified locally; own calibrated gate"),
        (1.35,"5  OUTPUT: one row per ORIGINAL object\nlabel or REVIEW + review_reason, evidence, route, cost, cumulative cost"),
    ]
    for k,(y,t) in enumerate(stages):
        governed=k in (2,3,4)
        box(5.5,y,5.0,1.05 if "\n" in t else .7,t,"#e8f3f3","#38469a" if governed else "#2f4f4f",
            ls=":" if governed else "-")
    for (y1,_),(y2,_) in zip(stages,stages[1:]):
        arrow((5.5,y1-.55),(5.5,y2+.55))
    accept=("ACCEPT\n\ncalibrated p ≥ gate\n(ordinary or critical)\n\ngrounded class\nevidence present\n\n"
            "no competing\ncritical-screen alert\n\nupload slot present\nfor ID / address")
    box(9.65,5.35,2.3,5.7,accept,"#e9f5e4","#3c6e2f",8.4)
    review=("REVIEW\n(counted as a miss)\n\nencrypted / unreadable\nmulti-document bundle\nmissing ID/address slot\n"
            "critical conflict\nno grounded evidence\nbelow final gate\nunverified adjudication\nbudget refusal\nlease timeout")
    box(1.35,5.35,2.3,5.7,review,"#fbeee6","#a14a1f",8.4)
    for y,_ in stages[1:5]:
        arrow((8.0,y),(8.5,y),"#3c6e2f")
        arrow((3.0,y),(2.5,y),"#a14a1f",ls="--")
    arrow((9.65,2.5),(8.0,1.45),"#3c6e2f")
    arrow((1.35,2.5),(3.0,1.45),"#a14a1f")
    ctl=("BUDGET CONTROLLER (governs dotted stages) · reforecast every 1% of 5M = settled + committed + remaining basic"
         " + escalation + fixed + reserve\nlean / normal / extra modes shift ordinary gates and admission caps"
         " · hard cap: authorize only if pledged spend ≤ ₹99,000 · critical gates never relax")
    box(5.5,.25,10.6,.75,ctl,"#eef0fa","#38469a",8)
    ax.set_title("Cheapest sufficient evidence per object · readable ambiguity skips OCR · critical screens never relax",fontsize=10)
    fig.tight_layout(); fig.savefig(path,dpi=160); plt.close(fig)
