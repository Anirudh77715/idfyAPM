"""One freeze record for an opt-in identity profile, written once and enforced by every evaluator.

scripts/freeze_profile_2.py writes the record with `binding()`; scripts/external_aadhaar.py and
scripts/identity_controls.py call `verify()` before they score anything. A record binds:

* the base run: SHA-256 of frozen_model.joblib and of frozen_config.json, plus the selected gate set
  and deep-OCR switch read from that config;
* code and OCR assets: SHA-256 of every listed file (decision path, evaluators, language models,
  the card split, the tuning evidence);
* evaluation data: the run's manifest.csv (synthetic documents, classes and split assignments) and an
  image manifest for the external cards (file, SHA-256, card, side, transform, split).

`verify()` refuses a legacy record that lacks any of these, and refuses to continue on any mismatch.
It returns the record and the identity of the data actually evaluated, which the evaluators write
into their summaries.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = ("model_sha256", "policy_config_sha256", "selected_gate_set", "deep_enabled", "code_sha256",
            "image_manifest", "image_manifest_sha256", "run_manifest_sha256")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def digest(pairs):
    """Order-independent identity of a set of (name, sha256) pairs."""
    return hashlib.sha256("\n".join(f"{n}:{h}" for n, h in sorted(pairs)).encode()).hexdigest()


def _rel(path, root):
    path = Path(path).resolve()
    return path.relative_to(Path(root).resolve()).as_posix() if path.is_relative_to(Path(root).resolve()) else str(path)


def binding(run_dir, code_files, image_manifest, root=ROOT):
    """The hashes a record must hold. Paths in code_files and image_manifest are relative to root."""
    run_dir, root = Path(run_dir), Path(root)
    frozen = json.loads((run_dir/"frozen_config.json").read_text(encoding="utf-8"))
    model = sha256(run_dir/"frozen_model.joblib")
    if model != frozen["model_sha256"]:
        raise SystemExit("frozen_model.joblib does not match the SHA-256 recorded in its frozen_config.json.")
    missing = [f for f in code_files if not (root/f).exists()]
    if missing:
        raise SystemExit("Missing files: " + ", ".join(missing))
    return dict(base_run=_rel(run_dir, root), model_sha256=model,
                policy_config_sha256=sha256(run_dir/"frozen_config.json"),
                selected_gate_set=frozen["selected"]["candidate"], deep_enabled=frozen["selected"]["deep_enabled"],
                run_manifest_sha256=sha256(run_dir/"manifest.csv"),
                image_manifest=Path(image_manifest).as_posix(), image_manifest_sha256=sha256(root/image_manifest),
                code_sha256={f: sha256(root/f) for f in code_files})


def verify(record_path, run_dir, root=ROOT, images=None, assignments=None, documents=None):
    """Refuse to score unless the record's model, policy, code, assets and data identity all match.

    images: external card images about to be scored (each must be in the image manifest with the same
    SHA-256); assignments: {file name: split} the evaluator computed for them (must match the manifest);
    documents: rows of the run manifest about to be scored (each file must match its manifest checksum).
    """
    if record_path is None:
        raise SystemExit("--freeze-record is required: pass the record written by scripts/freeze_profile_2.py.")
    record_path, run_dir, root = Path(record_path), Path(run_dir), Path(root)
    if not record_path.exists():
        raise SystemExit(f"{record_path} does not exist: freeze the profile first (scripts/freeze_profile_2.py).")
    record = json.loads(record_path.read_text(encoding="utf-8"))
    absent = [k for k in REQUIRED if k not in record]
    if absent:
        raise SystemExit(f"{record_path} is a legacy freeze record without {', '.join(absent)}; it cannot bind the "
                         "model, policy and data. Re-freeze with scripts/freeze_profile_2.py.")
    stale = [f for f, h in record["code_sha256"].items() if not (root/f).exists() or sha256(root/f) != h]
    if stale:
        raise SystemExit("Changed since the profile was frozen: " + ", ".join(stale))
    if sha256(run_dir/"frozen_model.joblib") != record["model_sha256"]:
        raise SystemExit(f"Model mismatch: {run_dir}/frozen_model.joblib is not the model the profile was frozen "
                         f"with (base run {record.get('base_run')}).")
    if sha256(run_dir/"frozen_config.json") != record["policy_config_sha256"]:
        raise SystemExit(f"Policy mismatch: {run_dir}/frozen_config.json differs from the configuration recorded "
                         "at freeze.")
    frozen = json.loads((run_dir/"frozen_config.json").read_text(encoding="utf-8"))
    if (frozen["selected"]["candidate"] != record["selected_gate_set"]
            or frozen["selected"]["deep_enabled"] != record["deep_enabled"]):
        raise SystemExit("Policy mismatch: the selected gate set or deep-OCR switch differs from the record.")
    evaluated = dict(freeze_record=_rel(record_path, root), base_run=record.get("base_run"),
                     model_sha256=record["model_sha256"], policy_config_sha256=record["policy_config_sha256"])
    if images is not None:
        manifest_path = root/record["image_manifest"]
        if sha256(manifest_path) != record["image_manifest_sha256"]:
            raise SystemExit(f"Data mismatch: {record['image_manifest']} changed after the freeze.")
        known = pd.read_csv(manifest_path).set_index("file")
        pairs, bad, moved = [], [], []
        for q in images:
            h = sha256(q)
            pairs.append((q.name, h))
            if q.name not in known.index or known.at[q.name, "sha256"] != h:
                bad.append(q.name)
            elif assignments is not None and known.at[q.name, "split"] != assignments.get(q.name):
                moved.append(q.name)
        if bad:
            raise SystemExit(f"Data mismatch: {len(bad)} external images are not in the frozen image manifest "
                             f"or have a different SHA-256 (e.g. {bad[0]}).")
        if moved:
            raise SystemExit(f"Data mismatch: {len(moved)} images are assigned to a different split than at freeze "
                             f"(e.g. {moved[0]}).")
        evaluated.update(image_manifest=record["image_manifest"], images=len(pairs), images_sha256=digest(pairs),
                         splits={str(k): int(v) for k, v in
                                 pd.Series([assignments.get(n) for n, _ in pairs]).value_counts().items()}
                         if assignments is not None else None)
    if documents is not None:
        if sha256(run_dir/"manifest.csv") != record["run_manifest_sha256"]:
            raise SystemExit(f"Data mismatch: {run_dir}/manifest.csv is not the manifest recorded at freeze.")
        bad = [r.document_id for r in documents.itertuples(index=False) if sha256(r.path) != r.checksum]
        if bad:
            raise SystemExit(f"Data mismatch: {len(bad)} generated documents differ from their manifest checksum "
                             f"(e.g. {bad[0]}); regenerate them with the run's seed or use the original run folder.")
        evaluated.update(run_manifest_sha256=record["run_manifest_sha256"], documents=len(documents),
                         documents_sha256=digest(zip(documents.document_id, documents.checksum)))
    return record, evaluated
