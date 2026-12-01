"""Stage 0: the free inventory. Reads only what S3 Inventory provides: key, size, checksum.

In production these columns arrive with the bucket inventory at no cost. Here the checksum
is computed locally from bytes because the synthetic objects have no S3 metadata.
No content parsing happens here, and no label-bearing field is produced.

    python build_manifest.py --objects outputs/final_run/dataset/objects --output inventory.csv
"""
from __future__ import annotations

import argparse
import hashlib
from pathlib import Path

import pandas as pd

ALIASES = {"jpeg": "jpg", "tif": "tiff", "msg": "eml"}


def fingerprint(path):
    path = Path(path)
    data = path.read_bytes()
    return hashlib.sha256(data).hexdigest(), len(data)


def declared_format(path):
    ext = Path(path).suffix.lower().lstrip(".")
    return ALIASES.get(ext, ext or "other")


def inventory(paths):
    rows = []
    for p in sorted(map(Path, paths)):
        digest, size = fingerprint(p)
        rows.append(dict(object_key=p.name, path=str(p), size_bytes=size, checksum_sha256=digest,
                         checksum_trusted=True, declared_format=declared_format(p)))
    inv = pd.DataFrame(rows)
    # Trusted full-object digest plus byte length defines an extraction group.
    inv["content_group"] = inv.checksum_sha256 + ":" + inv.size_bytes.astype(str)
    inv["group_size"] = inv.groupby("content_group").object_key.transform("size")
    inv["is_representative"] = ~inv.duplicated("content_group")
    return inv


def dedup_stats(inv):
    n, u = len(inv), int(inv.is_representative.sum())
    return dict(original_objects=n, unique_contents=u, duplicate_rate=1-u/n if n else 0.,
                content_reads_avoided=n-u, largest_group=int(inv.group_size.max()) if n else 0)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--objects", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    a = ap.parse_args()
    inv = inventory(p for p in a.objects.iterdir() if p.is_file())
    inv.to_csv(a.output, index=False)
    print(dedup_stats(inv))
