"""Package the reviewed revision and its results as one local, verifiable handoff archive.

    python scripts/make_handoff.py --run outputs/address_recovery_run

Refuses unless this checkout's source digest (revision.py) equals the digest the run recorded when it
started, so the archive's code is the code that produced its results. Writes, under outputs/handoff/<run>/:

* idfyAPM_review_<digest12>.zip: source, tests, configs, OCR assets, README / SUBMISSION / IMPLEMENTATION,
  the notebook, docs/ (Part 1 and Part 3 PDFs), the submission run and the runs and evidence it is compared
  with. Generated datasets (regenerable from their seeds), OCR cache pickles, the company brief
  (docs/assignment.md) and every third-party Aadhaar image are left out.
* HANDOFF_MANIFEST.json (also inside the zip): SHA-256 of every packaged file, the source digest, the run.

The folder must not exist yet.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from revision import source_manifest  # noqa: E402

TOP = ("README.md", "SUBMISSION.md", "IMPLEMENTATION.md", "colab_demo.ipynb", ".gitignore", ".github/workflows/ci.yml",
       "docs/APM_Part1_Pipeline_Design_and_Unit_Economics.pdf", "docs/APM_Part3_Approach.pdf",
       "docs/approach/approach.html", "docs/PROTOTYPE_REVIEW.md")
RESULTS = ("outputs/final_run", "outputs/credential_fix_run2", "outputs/credential_checks",
           "outputs/address_recovery_checks", "outputs/recovery_study")
SUMMARY_ONLY = ("outputs/external_aadhaar", "outputs/external_aadhaar_fix", "outputs/external_aadhaar_heldout")
NEVER = ("dataset", "external_data", "__pycache__")
IMAGES = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}


def wanted(rel: Path, summary_only: bool) -> bool:
    if any(part in NEVER for part in rel.parts) or rel.suffix in {".pkl", ".tmp"} or rel.name == "assignment.md":
        return False
    return not (summary_only and rel.suffix.lower() in IMAGES)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", type=Path, required=True)
    a = p.parse_args()
    run = (ROOT/a.run).resolve() if not a.run.is_absolute() else a.run
    recorded = json.loads((run/"summary.json").read_text(encoding="utf-8"))["reproduction"].get("source_digest")
    source = source_manifest()
    if recorded != source["source_digest"]:
        raise SystemExit(f"Source digest {source['source_digest'][:12]}… differs from the run's {str(recorded)[:12]}…: "
                         "this checkout is not the code that produced the run.")
    out = ROOT/"outputs"/"handoff"/run.name
    if out.exists():
        raise SystemExit(f"{out} exists; handoffs are never overwritten.")
    files = set(source["files"])
    files |= {t for t in TOP if (ROOT/t).exists()}
    for folder, summary_only in [(run.relative_to(ROOT).as_posix(), False)] + [(f, False) for f in RESULTS] + \
                                [(f, True) for f in SUMMARY_ONLY]:
        for path in (ROOT/folder).rglob("*"):
            rel = path.relative_to(ROOT)
            if path.is_file() and wanted(rel, summary_only):
                files.add(rel.as_posix())
    missing = [t for t in TOP if not (ROOT/t).exists()]
    digest = source["source_digest"]
    manifest = dict(created_utc=datetime.now(timezone.utc).isoformat(), run=run.relative_to(ROOT).as_posix(),
                    source_digest=digest, source_file_count=source["file_count"], missing_optional=missing,
                    verify="python revision.py --check " + run.relative_to(ROOT).as_posix(),
                    files={f: hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in sorted(files)})
    out.mkdir(parents=True)
    (out/"HANDOFF_MANIFEST.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    archive = out/f"idfyAPM_review_{digest[:12]}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for f in sorted(files):
            z.write(ROOT/f, f"idfyAPM/{f}")
        z.write(out/"HANDOFF_MANIFEST.json", "idfyAPM/HANDOFF_MANIFEST.json")
    print(f"{archive.relative_to(ROOT).as_posix()}: {len(files)} files, {archive.stat().st_size/1e6:.1f} MB, "
          f"source digest {digest}")
    if missing:
        print("Not packaged (missing):", ", ".join(missing))


if __name__ == "__main__":
    sys.exit(main())
