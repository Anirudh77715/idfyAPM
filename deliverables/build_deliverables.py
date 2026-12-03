"""Assemble the three assignment deliverables into deliverables/ for one verified revision.

    ..\\.venv\\Scripts\\python.exe deliverables\\build_deliverables.py --run outputs/routing_fix_run --out deliverables\\<folder>

Refuses unless this checkout's source digest (revision.py) equals the digest the run recorded, so the packaged code
is the code that produced the packaged results. Writes into --out (which must not exist):

1. APM_Part1_Pipeline_Design_and_Unit_Economics.pdf   the pipeline design PDF from docs/, byte-for-byte
2. APM_Part2_Prototype_<digest12>.zip                 source, tests, configs, OCR assets, notebook, docs, the submission
                                                      run, the fresh test set (with its documents, needed to rescore it),
                                                      every check of this round and the earlier evidence it cites;
                                                      PACKAGE_MANIFEST.json inside lists the SHA-256 of every file
3. APM_Part3_Approach.pdf                             the two-page approach document for this run
   DELIVERABLES_MANIFEST.json                         SHA-256 of the three files above, digest, run

Left out: draft PDFs and HTML authoring sources, superseded console logs, regenerable benchmark datasets (outputs/*/dataset/, except the fresh test set), OCR cache pickles, __pycache__, the company brief (docs/assignment.md), external_data/, and every image
under an Aadhaar folder (third-party images are never redistributed). This file is outside revision.py's patterns,
so building a package does not change the source digest.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from revision import source_manifest  # noqa: E402

PART1 = "docs/APM_Part1_Pipeline_Design_and_Unit_Economics.pdf"
PART3 = "docs/APM_Part3_Approach_final.pdf"
# Draft PDFs, HTML authoring sources and review notes are deliberately not listed.
TOP = ("README.md", "SUBMISSION.md", "IMPLEMENTATION.md", "colab_demo.ipynb", ".gitignore", ".github/workflows/ci.yml",
       "deliverables/build_deliverables.py", PART1, PART3)
# Folders packaged whole (minus the exclusions). The fresh test set keeps its documents.
RESULTS = ("outputs/fresh_test", "outputs/routing_fix_checks", "outputs/routing_bug_checks", "outputs/recovery_study_v2",
           "outputs/mode_lever_check", "outputs/pre_freeze_model", "outputs/final_run", "outputs/credential_fix_run2",
           "outputs/credential_checks", "outputs/address_recovery_run", "outputs/address_recovery_checks",
           "outputs/recovery_study")
SUMMARY_ONLY = ("outputs/external_aadhaar", "outputs/external_aadhaar_fix", "outputs/external_aadhaar_heldout",
                "outputs/review_aadhaar")
KEEP_DATASET = {"outputs/fresh_test"}
# Study manifests are not packaged: they store Windows paths, so the split-integrity test that reads them only
# works on Windows. Without them that test skips, as it does in the repository.
STUDY_MANIFESTS: set[str] = set()
# Console logs replaced by a later attempt and cited nowhere (the cited ones stay as records).
SUPERSEDED = {"outputs/credential_checks/unit_tests_first_gate.txt", "outputs/credential_checks/credential_fix_run.log",
              "outputs/credential_checks/verify_projection_credential_fix_run.txt",
              "outputs/credential_checks/probe_after.log", "outputs/address_recovery_checks/experiment_started.txt"}
IMAGES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp", ".gif"}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def wanted(folder: str, rel: Path) -> bool:
    parts = rel.parts
    if "__pycache__" in parts or "external_data" in parts or rel.suffix in {".pkl", ".tmp", ".pyc"}:
        return False
    if rel.name == "assignment.md" or rel.as_posix() in SUPERSEDED:
        return False
    if "aadhaar" in rel.as_posix().lower() and rel.suffix.lower() in IMAGES:
        return False
    if "dataset" in parts and folder not in KEEP_DATASET:
        # Study manifests (and their split checks) are kept: the split-integrity tests read them.
        inside = parts[parts.index("dataset") + 1:]
        return folder in STUDY_MANIFESTS and len(inside) == 1 and rel.suffix in {".csv", ".json"}
    return True


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    run = (ROOT / a.run).resolve() if not a.run.is_absolute() else a.run
    out = (ROOT / a.out).resolve() if not a.out.is_absolute() else a.out
    recorded = json.loads((run / "summary.json").read_text(encoding="utf-8"))["reproduction"]["source_digest"]
    source = source_manifest(ROOT)
    digest = source["source_digest"]
    if recorded != digest:
        raise SystemExit(f"Source digest {digest[:12]}… differs from the run's {recorded[:12]}…; not packaging.")
    if out.exists():
        raise SystemExit(f"{out} exists; deliverables are never overwritten.")
    missing = [t for t in TOP if not (ROOT / t).exists()]
    if PART1 in missing or PART3 in missing:
        raise SystemExit(f"Missing deliverable: {missing}")
    files = set(source["files"]) | {t for t in TOP if (ROOT / t).exists()}
    run_rel = run.relative_to(ROOT).as_posix()
    for folder in (run_rel,) + RESULTS + SUMMARY_ONLY:
        base = ROOT / folder
        if not base.exists():
            continue
        for path in base.rglob("*"):
            rel = path.relative_to(ROOT)
            if path.is_file() and wanted(folder, rel):
                if folder in SUMMARY_ONLY and rel.suffix.lower() in IMAGES:
                    continue
                files.add(rel.as_posix())
    out.mkdir(parents=True)
    created = datetime.now(timezone.utc).isoformat()
    package = dict(created_utc=created, run=run_rel, source_digest=digest, source_file_count=source["file_count"],
                   verify=f"python revision.py --check {run_rel}", missing_optional=missing,
                   files={f: sha(ROOT / f) for f in sorted(files)})
    manifest_path = out / "PACKAGE_MANIFEST.json"
    manifest_path.write_text(json.dumps(package, indent=2), encoding="utf-8")
    zip_name = f"APM_Part2_Prototype_{digest[:12]}.zip"
    with zipfile.ZipFile(out / zip_name, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(files):
            z.write(ROOT / f, f"idfyAPM/{f}")
        z.write(manifest_path, "idfyAPM/PACKAGE_MANIFEST.json")
    manifest_path.unlink()
    shutil.copyfile(ROOT / PART1, out / "APM_Part1_Pipeline_Design_and_Unit_Economics.pdf")
    shutil.copyfile(ROOT / PART3, out / "APM_Part3_Approach.pdf")
    deliverables = {name: dict(sha256=sha(out / name), bytes=(out / name).stat().st_size)
                    for name in ("APM_Part1_Pipeline_Design_and_Unit_Economics.pdf", zip_name, "APM_Part3_Approach.pdf")}
    record = dict(created_utc=created, run=run_rel, source_digest=digest, packaged_files=len(files),
                  part1_source=PART1, part3_source=PART3, deliverables=deliverables)
    (out / "DELIVERABLES_MANIFEST.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    for name, d in deliverables.items():
        print(f"{name}: {d['bytes'] / 1e6:.1f} MB, sha256 {d['sha256'][:16]}…")
    print(f"{len(files)} files packaged; source digest {digest}")


if __name__ == "__main__":
    sys.exit(main())
