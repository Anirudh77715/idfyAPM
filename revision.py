"""Revision identity for runs made from a local checkout that has not been committed.

A git commit names the code only when the working tree is clean. This digest names it either way: SHA-256
over every file that can change a result (Python sources, tests, scripts, configs, requirements, OCR
assets), with CRLF line endings normalised to LF in text files so a Windows working copy and a git clone of
the same content give the same digest.

    python revision.py                    # print the digest and the file count
    python revision.py --check RUN        # compare with the digest RUN/summary.json recorded at its start
    python revision.py --write FILE       # save the per-file manifest (JSON)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PATTERNS = ("*.py", "scripts/*.py", "tests/*.py", "configs/*.yaml", "requirements.txt", "assets/*")
TEXT = {".py", ".yaml", ".yml", ".txt", ".md", ".csv", ".json"}


def source_manifest(root: Path = ROOT) -> dict:
    files = {}
    for pattern in PATTERNS:
        for path in sorted(root.glob(pattern)):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            data = path.read_bytes()
            if path.suffix.lower() in TEXT:
                data = data.replace(b"\r\n", b"\n")
            files[path.relative_to(root).as_posix()] = hashlib.sha256(data).hexdigest()
    lines = "".join(f"{name}\t{sha}\n" for name, sha in sorted(files.items()))
    return dict(source_digest=hashlib.sha256(lines.encode()).hexdigest(), file_count=len(files), files=files)


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--check", type=Path, help="a run folder whose summary.json records reproduction.source_digest")
    p.add_argument("--write", type=Path, help="write the per-file manifest here")
    a = p.parse_args()
    m = source_manifest()
    print(f"source digest {m['source_digest']} ({m['file_count']} files)")
    if a.write:
        a.write.write_text(json.dumps(m, indent=2), encoding="utf-8")
    if a.check:
        recorded = json.loads((a.check/"summary.json").read_text(encoding="utf-8"))["reproduction"].get("source_digest")
        print(f"{a.check.as_posix()} recorded {recorded}")
        if recorded != m["source_digest"]:
            raise SystemExit("MISMATCH: this checkout is not the code that produced the run.")
        print("MATCH: this checkout is the code that produced the run.")


if __name__ == "__main__":
    sys.exit(main())
