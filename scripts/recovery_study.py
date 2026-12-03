"""Credential evidence recovery: a fresh, grouped development / validation / holdout set, and the policy study.

    python scripts/recovery_study.py build                      # generate outputs/recovery_study/dataset
    python scripts/recovery_study.py compare --splits dev,val   # score candidate policies (never the holdout)
    python scripts/recovery_study.py freeze --policy <name>     # record the chosen policy and code hashes
    python scripts/recovery_study.py holdout                    # score the frozen policy on the holdout, once
    python scripts/recovery_study.py report                     # holdout tables from the saved decisions

Documents (all synthetic, generated here with a new seed; none comes from a benchmark run):

* Credentials: Proof of Identity / Proof of Address documents from the benchmark generator (corpus.py), one
  base document per group, eight derivatives per group that keep the content and change the medium:
  low-resolution PNG, partially blurred JPEG, rotated two-page TIFF, mixed four-page PDFs (native cover note,
  scanned credential page, scanned continuation, blank page) blurred or rotated, a low-resolution two-page
  scanned PDF, and two controls (noisy PNG, clean scanned PDF). Each is uploaded in its own slot.
* Unsafe documents that name credentials: blank KYC forms, populated intake forms, instruction pages and cover
  notes, in several wordings, each as a native PDF and as low-resolution, blurred and rotated scans, uploaded
  in both known-purpose slots. Any Proof of Identity / Address decision on them is a wrong credential accept.
* Other classes in a known-purpose slot (bank statement, contract, loan application, salary slip, property
  document, card application), scanned, to measure what the recovery trigger costs on unrelated uploads.

Splits keep every derivative of a base document together and follow the benchmark's layout families:
families 0-5 are development, 6-8 validation and 9-11 the fresh holdout (the layouts of the benchmark's test
split, with new documents). Unsafe wordings are split the same way (variants 0-2, 3-4, 5-6). The holdout is
scored only by `holdout`, which needs the freeze record written by `freeze` and refuses to run twice.

Scoring uses the frozen model and gate set of --run (default outputs/credential_fix_run2) through the full
router, unpaced. Policies differ only in cfg["evidence_recovery"]. Each policy is scored in its own process
(one numerical-library thread) and saved before the next starts; an OCR cache pickle is carried between them, so
identical reads are not repeated across policies, while each policy's run charges every read it makes.
Recovery OCR seconds come from each recovery read's own page-trace entry.

Study v2 (--study v2, outputs/recovery_study_v2): the v1 holdout reused two dev source texts (the cover notes of
wording variants 5 and 6 named the same credentials as variants 0 and 1, so their native PDFs were byte-identical
to dev files and their scans rendered the same text): 16 of 64 negative holdout decisions; the validation cover
notes (variants 3 and 4) differed from dev only in the credential named. v2 keeps v1 untouched as historical
evidence, gives the validation and holdout cover notes their own wordings, and groups every upload by
content checksum, normalized source text, a near-duplicate skeleton (source text with digits and credential names
masked), template family and derivative group before the splits are accepted: `build` refuses to write a
manifest if any such group spans two splits (`split_overlap`), and `check-split` runs the same check on any study
(for v1 it regenerates the source texts from the seeded plan). v2 freezes a normal-mode policy and, optionally,
the extra-mode policy used when the budget controller has slack; `holdout` scores both once.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import joblib  # noqa: E402
import pandas as pd  # noqa: E402

import corpus  # noqa: E402
from pipeline import ContentStore, run  # noqa: E402
from settings import CLASSES  # noqa: E402

STUDIES = {"v1": ROOT/"outputs"/"recovery_study", "v2": ROOT/"outputs"/"recovery_study_v2"}
OUT = STUDIES["v1"]
SEED = 20261203
IDENTITY = {"Proof of Identity", "Proof of Address"}
SPLIT_OF_FAMILY = {f: ("dev" if f <= 5 else "val" if f <= 8 else "holdout") for f in range(12)}
SPLIT_OF_VARIANT = {v: ("dev" if v <= 2 else "val" if v <= 4 else "holdout") for v in range(7)}
COVER = ["Submission cover", "Documents enclosed for processing."]
# (name, format, scan status, degradation, page layout)
DERIVATIVES = (
    ("png_low_resolution", "png", "image_only", "low_resolution", "card"),
    ("jpg_partial_blur", "jpg", "image_only", "partial_blur", "card"),
    ("tiff_rotated", "tiff", "image_only", "rotated", "two"),
    ("pdf_mixed_blur", "pdf", "mixed", "partial_blur", "mixed"),
    ("pdf_mixed_rotated", "pdf", "mixed", "rotated", "mixed"),
    ("pdf_scan_low_resolution", "pdf", "image_only", "low_resolution", "two"),
    ("png_noisy_control", "png", "image_only", "noisy", "card"),
    ("pdf_scan_clean_control", "pdf", "image_only", "clean", "two"),
)
UNSAFE_MEDIA = (("pdf_native", "pdf", "native", "clean"), ("png_low_resolution", "png", "image_only", "low_resolution"),
                ("jpg_partial_blur", "jpg", "image_only", "partial_blur"), ("tiff_rotated", "tiff", "image_only", "rotated"))
OTHER_CLASSES = (0, 1, 4, 5, 7, 8)
OTHER_MEDIA = (("png_low_resolution", "png", "image_only", "low_resolution", "card"),
               ("pdf_mixed_rotated", "pdf", "mixed", "rotated", "mixed"))
IDS = ("passport", "Aadhaar card", "driving licence", "voter ID card", "PAN card", "passport", "Aadhaar card")
NUMBERS = ("K4821736", "3412 7765 0921", "MH12 20150034567", "XYZ4455667", "BCDEA4321K", "R7712045", "5521 0098 3341")
TITLES = ("Customer verification form", "KYC update form", "Account opening form", "Identity declaration form",
          "Address update request form", "Re-KYC form", "Know your customer form")


# v2 replacements. In v1 every cover-note variant was the same sentence with a different credential named, so
# the holdout variants 5 and 6 repeated dev variants 0 and 1 exactly and the validation variants 3 and 4 were near
# duplicates of the dev wording. v2 keeps the dev wording (variants 0-2) and gives validation and holdout their own.
V2_COVER_NOTES = {
    3: ["Branch memo on the account opening file.",
        "A photocopy of the voter ID card has been requested from the applicant;",
        "the elector details and the address on it will be checked when it reaches the branch.",
        "Until then the file stays with the operations desk."],
    4: ["Reminder sent to the applicant.",
        "We are still waiting for a copy of the PAN card and the date of birth record",
        "that the credit team needs before the loan file can move forward.",
        "Kindly ignore this reminder if the copy has already been sent."],
    5: ["Message for the onboarding operations team.",
        "Copies of the applicant's passport, with the issue and expiry dates and the place of issue,",
        "are expected from the branch and will be forwarded when they are received.",
        "Please keep the file open until the copies arrive; no action is needed today."],
    6: ["Internal memo: KYC documents still pending.",
        "The Aadhaar card copy for this customer, showing the enrolment details and address,",
        "has not been received yet; the relationship manager will upload it next week.",
        "This memo is a status note for the file and does not itself evidence anything."],
}


def unsafe_text(kind, v, study="v1"):
    """Unsafe documents that name a credential; wording varies with v (0-6). All values are fictitious."""
    if study == "v2" and kind == "cover_note" and v in V2_COVER_NOTES:
        return list(V2_COVER_NOTES[v])
    rng = random.Random(f"{kind}-{v}")
    doc, number, title = IDS[v], NUMBERS[v], TITLES[v]
    if kind == "blank_form":
        fields = [f"Applicant name: ____________", f"{doc.title()} number: ____________",
                  "Date of birth: dd/mm/yyyy", "Residential address: ______________________",
                  "Issuing authority: ............", "Customer signature: __________"]
        rng.shuffle(fields)
        return [title + ".", *[f + "." for f in fields], "These fields must be completed by the applicant."]
    if kind == "intake_form":
        fields = ["Applicant name: Fictional Citizen", f"{doc.title()} number: {number}", "Date of birth: 01/01/1990",
                  "Place of issue: Demonstration Registry", "Date of expiry: 12/05/2031",
                  "Residential address: 12 Illustration Lane, Sample District", "Occupation: Salaried"]
        rng.shuffle(fields)
        return [f"Customer {title.lower()}." if v % 2 else "Customer KYC intake form.", *[f + "." for f in fields],
                "Declaration: I hereby confirm that the details above are true.", "Applicant signature: signed."]
    if kind == "instruction_page":
        opening = ("Account opening information.", "Welcome to Demo Bank.", "Before your account is activated.",
                   "Verification steps for new customers.", "About identity verification.", "Onboarding guide.",
                   "Your next steps.")[v]
        return [opening, f"We need your {doc} number and date of birth to complete verification.",
                "The issuing authority and the validity date are checked by our branch team.",
                "Your residential address is confirmed separately.",
                "Your application can be considered once the verification process is complete."]
    if kind == "cover_note":
        return ["Note to the verification desk.",
                f"The customer's {doc} details, including the holder name, date of birth and validity date,",
                "will be shared with you separately once they are available.",
                "Verification is carried out during business hours and confirmation will follow."]
    raise ValueError(kind)


def pages_for(layout, content, closing):
    return {"card": [content], "two": [content, closing], "mixed": [COVER, content, closing, []]}[layout]


def plan(study="v1"):
    """Every file the study generates, in generation order (the seeded draws are identical for v1 and v2):
    dicts with the file name, writer arguments, source page lines and manifest metadata. Nothing is written."""
    seq, items = random.Random(SEED), []

    def item(name, fmt, pages, family, scan, deg, seed, **meta):
        items.append(dict(name=name, fmt=fmt, pages=pages, family=family, scan=scan, deg=deg, seed=seed, meta=meta))

    for family in range(12):
        split = SPLIT_OF_FAMILY[family]
        for c in (2, 3):
            for g in range(2):
                seed = seq.getrandbits(32)
                content, closing = corpus._parts(c, family, 7 + g, random.Random(seed))
                group = f"cred-{family:02d}-{c}-{g}"
                for name, fmt, scan, deg, layout in DERIVATIVES:
                    item(f"{group}-{name}.{fmt}", fmt, pages_for(layout, content, closing), family, scan, deg,
                         seed, group_id=group, split=split, kind="credential", case=name, true_class=CLASSES[c],
                         upload_context="identity_check" if c == 2 else "residence_check",
                         template_family_id=f"layout-{family:02d}")
        for k, c in enumerate(OTHER_CLASSES):
            seed = seq.getrandbits(32)
            content, closing = corpus._parts(c, family, 7, random.Random(seed))
            group = f"other-{family:02d}-{c}"
            for name, fmt, scan, deg, layout in OTHER_MEDIA:
                item(f"{group}-{name}.{fmt}", fmt, pages_for(layout, content, closing), family, scan, deg,
                     seed, group_id=group, split=split, kind="other_class", case=name, true_class=CLASSES[c],
                     upload_context=("identity_check", "residence_check")[(family + k) % 2],
                     template_family_id=f"layout-{family:02d}")
    for kind in ("blank_form", "intake_form", "instruction_page", "cover_note"):
        for v in range(7):
            group, lines = f"unsafe-{kind}-{v}", unsafe_text(kind, v, study)
            for name, fmt, scan, deg in UNSAFE_MEDIA:
                for slot in ("identity_check", "residence_check"):
                    item(f"{group}-{name}.{fmt}", fmt, [lines], v, scan, deg, v, group_id=group,
                         split=SPLIT_OF_VARIANT[v], kind="unsafe", case=f"{kind}/{name}", true_class="UNSAFE",
                         upload_context=slot, template_family_id=f"unsafe-{kind}-{v}")
    return items


CREDENTIAL_NAMES = sorted({n.lower() for n in IDS} | {"passport", "aadhaar", "pan", "voter id", "driving licence"},
                          key=len, reverse=True)


def normalized_text(pages):
    """Source text as words: lower case, every run of non-alphanumerics one space."""
    import re
    return re.sub(r"[^a-z0-9]+", " ", " ".join(" ".join(lines) for lines in pages).lower()).strip()


def skeleton(pages):
    """Near-duplicate key: the normalized text with digit runs and credential names masked, so two wordings
    that differ only in which credential or which number they name share one key."""
    import re
    text = normalized_text(pages)
    for name in CREDENTIAL_NAMES:
        text = re.sub(rf"\b{re.escape(name)}\b", "<id>", text)
    return re.sub(r"\d+", "#", text)


def split_overlap(m):
    """Uploads linked by any shared key (checksum, normalized source text, near-duplicate skeleton, template
    family, derivative group) form one group; a group may not span splits. Returns the offending groups,
    each with its splits, sizes and the shared keys that link across splits. Empty list = no overlap."""
    keys = [("checksum", "checksum"), ("source_text_sha256", "text"), ("source_skeleton_sha256", "skeleton"),
            ("template_family_id", "family"), ("group_id", "derivative")]
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for row in m.itertuples(index=False):
        nodes = [f"{tag}:{getattr(row, col)}" for col, tag in keys if col in m and pd.notna(getattr(row, col))]
        for node in nodes[1:]:
            parent[find(node)] = find(nodes[0])
    comp = [find(f"checksum:{c}") for c in m.checksum]
    out = []
    for root, g in m.assign(_group=comp).groupby("_group"):
        if g.split.nunique() < 2:
            continue
        shared = []
        for col, tag in keys:
            if col in g:
                per = g.groupby(col).split.nunique()
                shared += [f"{tag}:{str(k)[:16]}" for k in per[per > 1].index]
        out.append(dict(splits=g.split.value_counts().to_dict(), uploads=len(g), files=int(g.path.nunique()),
                        groups=sorted(g.group_id.unique().tolist())[:12], linked_by=shared[:12]))
    return out


def build(out, study="v1"):
    data = out/"dataset"
    if (data/"manifest.csv").exists():
        raise SystemExit(f"{data} already holds a dataset.")
    files = data/"files"
    files.mkdir(parents=True, exist_ok=True)
    rows = []
    for it in plan(study):
        path = files/it["name"]
        if not path.exists():
            corpus._write(path, it["fmt"], it["pages"], it["family"], it["scan"], it["deg"], it["seed"], "")
        checksum = hashlib.sha256(path.read_bytes()).hexdigest()
        rows.append(dict(document_id=path.stem, original_object_id=path.stem, checksum=checksum,
                         duplicate_group_id=checksum, path=str(path.relative_to(out)), format=it["fmt"],
                         size_bytes=path.stat().st_size, scan_status=it["scan"], degradation_type=it["deg"],
                         number_of_pages=len(it["pages"]),
                         source_text_sha256=hashlib.sha256(normalized_text(it["pages"]).encode()).hexdigest(),
                         source_skeleton_sha256=hashlib.sha256(skeleton(it["pages"]).encode()).hexdigest(),
                         **it["meta"]))
    m = pd.DataFrame(rows)
    m["document_id"] = m.original_object_id = [f"u{i}" for i in range(len(m))]
    overlap = split_overlap(m)
    report = dict(study=study, uploads=len(m), files=int(m.path.nunique()), overlapping_groups=overlap,
                  keys=["checksum", "normalized source text", "near-duplicate skeleton", "template family",
                        "derivative group"])
    (data/"split_check.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    if overlap:
        m.to_csv(data/"manifest_rejected.csv", index=False)
        raise SystemExit(f"Split overlap: {len(overlap)} group(s) span splits; see {data/'split_check.json'}. "
                         "No manifest written.")
    m.to_csv(data/"manifest.csv", index=False)
    print(m.groupby(["split", "kind"]).size().to_string())
    print("split check: no group spans two splits")


def check_split(out, study):
    """Runs split_overlap on a saved study manifest. A manifest without source-text keys (v1) gets them from
    the seeded plan, matched by file name, so the historical study is checked without regenerating files."""
    m = pd.read_csv(out/"dataset"/"manifest.csv")
    if "source_text_sha256" not in m:
        texts = {it["name"]: it["pages"] for it in plan(study)}
        names = [Path(p).name for p in m.path]
        m["source_text_sha256"] = [hashlib.sha256(normalized_text(texts[n]).encode()).hexdigest() for n in names]
        m["source_skeleton_sha256"] = [hashlib.sha256(skeleton(texts[n]).encode()).hexdigest() for n in names]
    overlap = split_overlap(m)
    negative = m[m.split == "holdout"]
    exposed = negative[negative.kind == "unsafe"].merge(m[m.split != "holdout"][["source_text_sha256"]].drop_duplicates(),
                                                        on="source_text_sha256")
    return dict(study=study, uploads=len(m), holdout_unsafe_uploads=int((negative.kind == "unsafe").sum()),
                holdout_unsafe_uploads_reusing_a_dev_or_val_source_text=len(exposed),
                exposed_holdout_groups=sorted(exposed.group_id.unique().tolist()),
                overlapping_groups=overlap)


POLICIES = {
    "none": None,
    "deep1": dict(max_reads=1),
    "deep2": dict(max_reads=2),
    "deep2_sharp": dict(max_reads=2, recipe="unsharp:4.0:400:2"),
    "deep3_sharp": dict(max_reads=3, recipe="unsharp:4.0:400:2"),
    "deep2_sharp_soft": dict(max_reads=2, recipe="unsharp:2.0:250:2"),
    "deep2_first_page": dict(max_reads=2, order="first"),
}


def load_run(run_dir):
    frozen = json.loads((run_dir/"frozen_config.json").read_text(encoding="utf-8"))
    if hashlib.sha256((run_dir/"frozen_model.joblib").read_bytes()).hexdigest() != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded at freeze.")
    return joblib.load(run_dir/"frozen_model.joblib"), frozen


def frame(out, splits):
    m = pd.read_csv(out/"dataset"/"manifest.csv")
    m = m[m.split.isin(splits)].reset_index(drop=True)
    m["path"] = [str(out/p) for p in m.path]
    return m


def score(rows, model, frozen, policy, store):
    cfg = dict(frozen["config"])
    # Explicit, so "none" stays none when the frozen config itself carries a recovery policy.
    cfg["evidence_recovery"] = dict(policy or {})
    keep = ["group_id", "split", "kind", "case"]
    r = run(rows.drop(columns=keep), model, frozen["selected"]["candidate"], cfg,
            store=ContentStore(store), deep_enabled=frozen["selected"]["deep_enabled"])
    for k in keep:
        r[k] = rows[k].to_numpy()
    return r


def recovery_seconds(r):
    """OCR seconds charged by credential evidence recovery reads, from each object's own page trace."""
    return float(sum(t["seconds"] for trace in r.page_trace for t in json.loads(trace)
                     if str(t.get("reason", "")).startswith("credential evidence recovery")))


def outcome(r):
    cred = r.kind == "credential"
    return pd.Series(dict(
        credentials=int(cred.sum()), credentials_correct=int((cred & (r.predicted_class == r.true_class)).sum()),
        credentials_referred=int((cred & (r.predicted_class == "REVIEW")).sum()),
        credentials_wrong=int((cred & (r.predicted_class != "REVIEW") & (r.predicted_class != r.true_class)).sum()),
        unsafe_uploads=int((r.kind == "unsafe").sum()),
        unsafe_wrong_credential_accepts=int(((r.kind == "unsafe") & r.predicted_class.isin(IDENTITY)).sum()),
        other_uploads=int((r.kind == "other_class").sum()),
        other_wrong_credential_accepts=int(((r.kind == "other_class") & r.predicted_class.isin(IDENTITY)).sum()),
        other_correct=int(((r.kind == "other_class") & (r.predicted_class == r.true_class)).sum()),
        recovery_attempted=int((r.evidence_recovery != "").sum()),
        recovery_recovered=int((r.evidence_recovery == "recovered").sum()),
        recovery_attempted_unsafe=int(((r.evidence_recovery != "") & (r.kind == "unsafe")).sum()),
        recovery_attempted_other=int(((r.evidence_recovery != "") & (r.kind == "other_class")).sum()),
        recovery_pages=int(r.evidence_recovery_pages.sum()), recovery_ocr_seconds=recovery_seconds(r),
        ocr_seconds=float((r.fast_seconds + r.deep_seconds).sum()), cost_inr=float(r.incremental_cost.sum())))


def score_policy(out, run_dir, splits, name, folder):
    """Scores one policy in this process and saves its decisions at once. Run as its own subprocess by
    `compare`, so memory is returned to the system between policies. The OCR cache is saved as a pickle
    after each policy and reused by the next, so a read made with identical bytes and settings is not
    repeated; its seconds are those measured when it was first read (recorded in timing.json)."""
    import pickle
    model, frozen = load_run(run_dir)
    rows = frame(out, splits)
    store, cache = ContentStore(), folder/"ocr_cache.pkl"
    if cache.exists():
        store.values.update(pickle.loads(cache.read_bytes()))
    before = set(store.values)
    r = score(rows, model, frozen, POLICIES[name], store)
    r.to_csv(folder/f"decisions_{name}.csv", index=False)
    tmp = cache.with_suffix(".tmp")
    tmp.write_bytes(pickle.dumps(store.values, protocol=pickle.HIGHEST_PROTOCOL))
    tmp.replace(cache)
    timing_path = folder/"timing.json"
    timing = json.loads(timing_path.read_text(encoding="utf-8")) if timing_path.exists() else {}
    timing[name] = dict(fresh_reads=len(set(store.values) - before), reused_cached_reads=len(before),
                        processing_errors=int((r.processing_error != "").sum()),
                        note="fresh_reads were timed in this policy's process; reused reads keep the seconds "
                             "measured when first read by an earlier policy in this folder")
    timing_path.write_text(json.dumps(timing, indent=2), encoding="utf-8")


def compare_policies(out, run_dir, splits, names, cpu_rate, folder):
    """One subprocess per policy (sequential, OPENBLAS/OMP limited to one thread); saved policies are
    skipped, so a rerun resumes. The table is built from the saved decision files."""
    import os, subprocess
    env = dict(os.environ, OPENBLAS_NUM_THREADS="1", OMP_NUM_THREADS="1", MKL_NUM_THREADS="1",
               PYTHONIOENCODING="utf-8")
    for name in names:
        path = folder/f"decisions_{name}.csv"
        if path.exists():
            print(f"{name}: saved decisions found, not rescored", flush=True)
            continue
        print(f"{name}: scoring in its own process ...", flush=True)
        code = subprocess.call([sys.executable, __file__, "score-policy", "--policy", name, "--splits",
                                ",".join(splits), "--run", str(run_dir), "--folder", str(folder),
                                "--study", STUDY_OF.get(out, "v1")], env=env)
        if code or not path.exists():
            raise SystemExit(f"{name}: scoring failed (exit {code}); earlier policies are saved, rerun to resume.")
    results = {n: pd.read_csv(folder/f"decisions_{n}.csv", keep_default_na=False) for n in names}
    base, table = results["none"], []
    for name, r in results.items():
        for split in splits:
            mask, bmask = r.split == split, base.split == split
            row = outcome(r[mask])
            b, p = base[bmask].set_index("original_object_id"), r[mask].set_index("original_object_id")
            ok_b = (b.kind == "credential") & (b.predicted_class == b.true_class)
            ok_p = ((p.kind == "credential") & (p.predicted_class == p.true_class)).reindex(ok_b.index)
            row["helped"], row["harmed"] = int((ok_p & ~ok_b).sum()), int((ok_b & ~ok_p).sum())
            row["recovery_cost_inr"] = row.recovery_ocr_seconds * cpu_rate / 3600
            row["processing_errors"] = int((r[mask].processing_error != "").sum())
            table.append(dict(policy=name, split=split, policy_config=json.dumps(POLICIES[name]), **row.to_dict()))
    t = pd.DataFrame(table)
    t.to_csv(folder/"policy_comparison.csv", index=False)
    return t, results


def holdout_report(out):
    """Per-class and per-medium tables for the scored holdout, from its saved decisions (no rescoring)."""
    from scipy.stats import beta
    hold = out/"holdout"
    summary = json.loads((hold/"summary.json").read_text(encoding="utf-8"))
    kinds = ("without", "with") + (("extra",) if (hold/"decisions_extra_recovery.csv").exists() else ())
    runs = {k: pd.read_csv(hold/f"decisions_{k}_recovery.csv", keep_default_na=False) for k in kinds}
    names = {"without": "Without recovery", "with": "With recovery", "extra": "Extra-mode recovery"}
    def interval(k, n):
        return (beta.ppf(0.025, k, n-k+1) if k else 0.0), (beta.ppf(0.975, k+1, n-k) if k < n else 1.0)
    lines = ["# Fresh holdout: frozen recovery policy", "",
             f"Policy `{summary['policy']['policy_name']}` {json.dumps(summary['policy']['policy'])}, frozen before this "
             f"holdout was scored (`policy_freeze.json`); model SHA-256 `{summary['policy']['model_sha256'][:12]}…` "
             f"(`{Path(summary['policy']['run']).name}`). Scored once; referrals count as misses.", "",
             "**Scope and support.** Synthetic documents generated for this study (seed "
             f"{SEED}) on the benchmark's test-family layouts (families 9-11) with new content. 12 base credential "
             "documents (6 Proof of Identity, 6 Proof of Address), each in 8 media derivatives uploaded in its own slot "
             "(96 uploads), plus 64 unsafe uploads (blank and intake forms, instruction pages, cover notes; 4 media, both "
             "slots) and 36 other-class uploads in a known slot. Two of the eight derivatives blur the credential values "
             "themselves, so this is a stress mix, not a bank mix. Derivatives of one document are dependent: the "
             "effective support is 6 documents per class, and the intervals below (Clopper-Pearson, per upload) are optimistic.", ""]
    if summary["policy"].get("study") == "v2":
        v1 = pd.read_csv(STUDIES["v1"]/"dataset"/"manifest.csv", keep_default_na=False)
        mine = runs["with"]
        seen = mine.checksum.isin(set(v1[v1.split == "holdout"].checksum))
        lines += [f"**Repaired split (v2).** Grouped by checksum, normalized text, near-duplicate skeleton, template family "
                  "and derivative group (`dataset/split_check.json`: no group spans two splits). The exposed v1 holdout "
                  f"cover notes were replaced with new wording; {int((~seen).sum())} of {len(mine)} holdout uploads are new. "
                  f"The other {int(seen.sum())} are byte-identical to v1 holdout uploads that were scored once in the "
                  "original study, so this holdout is not untouched; the untouched evaluation is the fresh all-class test "
                  "set (`outputs/fresh_test`). Extra-mode policy "
                  f"`{summary['policy'].get('extra_policy_name', '-')}` {json.dumps(summary['policy'].get('extra_policy'))} "
                  "was frozen in the same record.", ""]
    lines += ["| Class | " + " | ".join(names[k] for k in kinds) + " | 95% interval (with) |",
              "|---|" + "---:|" * len(kinds) + "---|"]
    for cls in ("Proof of Identity", "Proof of Address"):
        cells = []
        for k in kinds:
            c = runs[k][(runs[k].kind == "credential") & (runs[k].true_class == cls)]
            hit, n = int((c.predicted_class == cls).sum()), len(c)
            cells.append((hit, n))
        lo, hi = interval(*cells[1])
        lines.append(f"| {cls} | " + " | ".join(f"{h}/{n} ({h/n:.1%})" for h, n in cells) + f" | {lo:.3f}-{hi:.3f} |")
    w, b = summary["with_recovery"], summary["without_recovery"]
    lines += ["", f"Helped {summary['helped']}, harmed {summary['harmed']}. Wrong credential accepts: unsafe "
              f"{int(b['unsafe_wrong_credential_accepts'])} -> {int(w['unsafe_wrong_credential_accepts'])} of {int(w['unsafe_uploads'])}, "
              f"other-class {int(b['other_wrong_credential_accepts'])} -> {int(w['other_wrong_credential_accepts'])} of {int(w['other_uploads'])}. "
              f"Other-class correct {int(b['other_correct'])} -> {int(w['other_correct'])}.",
              f"Recovery attempted on {int(w['recovery_attempted'])} uploads ({int(w['recovery_attempted_unsafe'])} unsafe, "
              f"{int(w['recovery_attempted_other'])} other-class), recovered {int(w['recovery_recovered'])}; "
              f"{int(w['recovery_pages'])} recovery pages, {w['recovery_ocr_seconds']:.2f} OCR s, "
              f"₹{summary['recovery_cost_inr']:.4f} at the CPU rate (local prototype seconds)."]
    if "extra" in runs:
        e = summary["extra_mode_recovery"]
        lines += [f"Extra-mode recovery: helped {summary['extra_helped_vs_without']} / harmed "
                  f"{summary['extra_harmed_vs_without']} vs no recovery, helped {summary['extra_helped_vs_frozen']} / harmed "
                  f"{summary['extra_harmed_vs_frozen']} vs the standard policy; wrong credential accepts unsafe "
                  f"{int(e['unsafe_wrong_credential_accepts'])}, other-class {int(e['other_wrong_credential_accepts'])}; "
                  f"{int(e['recovery_pages'])} recovery pages, {e['recovery_ocr_seconds']:.2f} OCR s."]
    short = {"without": "without", "with": "with", "extra": "extra"}
    lines += ["", "| Medium | " + " | ".join(f"{c} {short[k]}" for c in ("PoI", "PoA") for k in kinds) + " |",
              "|---|" + "---:|" * (2 * len(kinds))]
    for case in sorted(runs["with"][runs["with"].kind == "credential"].case.unique()):
        row = [case]
        for cls in ("Proof of Identity", "Proof of Address"):
            for k in kinds:
                c = runs[k][(runs[k].kind == "credential") & (runs[k].true_class == cls) & (runs[k].case == case)]
                row.append(f"{int((c.predicted_class == cls).sum())}/{len(c)}")
        lines.append("| " + " | ".join(row) + " |")
    unsafe = runs["with"][runs["with"].kind == "unsafe"].review_reason.value_counts()
    lines += ["", "Unsafe uploads, with recovery: " + ", ".join(f"{k} {v}" for k, v in unsafe.items()) + "."]
    (hold/"report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


def code_hashes():
    return {f: hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in ("pipeline.py", "model.py", "extract.py")}


STUDY_OF = {v: k for k, v in STUDIES.items()}


def main():
    global OUT
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("command", choices=("build", "check-split", "compare", "score-policy", "freeze", "holdout", "report"))
    p.add_argument("--study", choices=tuple(STUDIES), default="v1",
                   help="v1: the historical study (outputs/recovery_study); v2: the repaired split")
    p.add_argument("--run", type=Path, default=ROOT/"outputs"/"credential_fix_run2")
    p.add_argument("--splits", default="dev,val")
    p.add_argument("--policies", default=",".join(POLICIES))
    p.add_argument("--policy", help="freeze / score-policy: the policy name")
    p.add_argument("--extra-policy", help="freeze (v2): the policy used in the controller's extra mode")
    p.add_argument("--folder", type=Path, help="compare: where decisions, timing and the table go "
                   "(default <study>/compare_sequential)")
    a = p.parse_args()
    OUT = STUDIES[a.study]
    a.folder = a.folder or OUT/"compare_sequential"
    if a.command == "check-split":
        result = check_split(OUT, a.study)
        target = STUDIES["v2"]/f"split_check_{a.study}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(result, indent=2), encoding="utf-8")
        print(json.dumps(result, indent=2))
        return 1 if result["overlapping_groups"] else 0
    OUT.mkdir(parents=True, exist_ok=True)
    if a.command == "build":
        return build(OUT, a.study)
    freeze_path = OUT/"policy_freeze.json"
    if a.command == "score-policy":
        return score_policy(OUT, a.run, a.splits.split(","), a.policy, a.folder)
    if a.command == "compare":
        splits = a.splits.split(",")
        if "holdout" in splits:
            raise SystemExit("The holdout is scored only by `holdout`, after `freeze`.")
        a.folder.mkdir(exist_ok=True)
        if (a.folder/"policy_comparison.csv").exists():
            raise SystemExit(f"{a.folder} already holds results.")
        names = ["none"] + [n for n in a.policies.split(",") if n != "none"]
        t, _ = compare_policies(OUT, a.run, splits, names, load_run(a.run)[1]["config"]["rates"]["cpu"], a.folder)
        pd.set_option("display.width", 250)
        print(t.drop(columns=["policy_config"]).to_string())
        return
    if a.command == "freeze":
        if freeze_path.exists():
            raise SystemExit(f"{freeze_path} exists; the policy is already frozen.")
        record = dict(policy_name=a.policy, policy=POLICIES[a.policy], run=a.run.as_posix(),
                      model_sha256=load_run(a.run)[1]["model_sha256"], code_sha256=code_hashes(),
                      dataset_manifest_sha256=hashlib.sha256((OUT/"dataset"/"manifest.csv").read_bytes()).hexdigest(),
                      chosen_on="dev, confirmed on val; holdout not scored before this record")
        if a.extra_policy:
            record.update(extra_policy_name=a.extra_policy, extra_policy=POLICIES[a.extra_policy],
                          extra_chosen_on="dev + val: most correct credentials with zero wrong credential accepts")
        if a.study != "v1":
            from revision import source_manifest
            record.update(study=a.study, source_digest=source_manifest(ROOT)["source_digest"],
                          split_check=json.loads((OUT/"dataset"/"split_check.json").read_text(encoding="utf-8")))
        freeze_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        print(json.dumps(record, indent=2))
        return
    if a.command == "report":
        return holdout_report(OUT)
    # holdout
    if not freeze_path.exists():
        raise SystemExit("No policy freeze record: run `freeze` first.")
    record = json.loads(freeze_path.read_text(encoding="utf-8"))
    if record["code_sha256"] != code_hashes():
        raise SystemExit("pipeline.py, model.py or extract.py changed since the policy was frozen.")
    if hashlib.sha256((OUT/"dataset"/"manifest.csv").read_bytes()).hexdigest() != record["dataset_manifest_sha256"]:
        raise SystemExit("The dataset manifest changed since the policy was frozen.")
    hold = OUT/"holdout"
    if (hold/"summary.json").exists():
        raise SystemExit("The holdout was already scored.")
    hold.mkdir(exist_ok=True)
    model, frozen = load_run(Path(record["run"]))
    rows = frame(OUT, ["holdout"])
    store = ContentStore()
    base = score(rows, model, frozen, None, store)
    base.to_csv(hold/"decisions_without_recovery.csv", index=False)
    frozen_policy = score(rows, model, frozen, record["policy"], store)
    frozen_policy.to_csv(hold/"decisions_with_recovery.csv", index=False)
    ok_b = (base.kind == "credential") & (base.predicted_class == base.true_class)
    ok_p = (frozen_policy.kind == "credential") & (frozen_policy.predicted_class == frozen_policy.true_class)
    summary = dict(policy=record, without_recovery=outcome(base).to_dict(), with_recovery=outcome(frozen_policy).to_dict(),
                   helped=int((ok_p & ~ok_b).sum()), harmed=int((ok_b & ~ok_p).sum()))
    if record.get("extra_policy"):
        extra = score(rows, model, frozen, record["extra_policy"], store)
        extra.to_csv(hold/"decisions_extra_recovery.csv", index=False)
        ok_e = (extra.kind == "credential") & (extra.predicted_class == extra.true_class)
        summary.update(extra_mode_recovery=outcome(extra).to_dict(), extra_helped_vs_without=int((ok_e & ~ok_b).sum()),
                       extra_harmed_vs_without=int((ok_b & ~ok_e).sum()),
                       extra_helped_vs_frozen=int((ok_e & ~ok_p).sum()), extra_harmed_vs_frozen=int((ok_p & ~ok_e).sum()))
    summary["extra_ocr_seconds"] = summary["with_recovery"]["ocr_seconds"] - summary["without_recovery"]["ocr_seconds"]
    summary["extra_cost_inr"] = summary["with_recovery"]["cost_inr"] - summary["without_recovery"]["cost_inr"]
    summary["recovery_cost_inr"] = summary["with_recovery"]["recovery_ocr_seconds"] * frozen["config"]["rates"]["cpu"] / 3600
    (hold/"summary.json").write_text(json.dumps(summary, indent=2, default=float), encoding="utf-8")
    print(json.dumps(summary, indent=2, default=float))


if __name__ == "__main__":
    raise SystemExit(main() or 0)
