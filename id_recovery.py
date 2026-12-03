"""Opt-in identity profile 2: id-profile-1 plus a targeted second OCR pass for weak cards.

id-profile-1 (id_profile.py, frozen 2026-12-01) left blurred Aadhaar card backs on the review queue:
on its tuning cards, 48 of 50 blurred backs were referred as `unverified_mock_evidence`, because the
deep read found no Aadhaar credential text. This profile keeps id-profile-1 unchanged and adds one rule:

* an `identity_check` or `residence_check` visual upload that is still not accepted after the fast and
  deep OCR stages (the deep stage reads only pages it selects, so it can be skipped), and has no grounded
  evidence, gets one more deep-stage read of its boundary pages: upscaled and unsharp-masked (RECOVER),
  read as it is. The text is added to what the earlier reads produced, then the same frozen model,
  gates and screens decide. Uploads in any other slot never get this pass.

The pass is a separate OCR processing key (the recipe is part of the key), charged as deep OCR and
counted in `recovery_pages`, so its time shows up in cost and in the comparison with id-profile-1.
The recipe was chosen on the tuning half of the card split only. Nothing is refitted.
"""
from __future__ import annotations

import copy

import id_profile

VERSION = "id-profile-2-recovery"
# unsharp:<radius>:<percent>:<upscale>; chosen on tuning data by the rule in scripts/tune_recovery.py
# (outputs/review_aadhaar/tuning_recipes.csv, tuning_selection.json): 494 of 495 tuning-card images,
# 0 wrong, 0 of 624 validation negative-control uploads accepted as an identity document.
RECOVER = "unsharp:4.0:400:2"
SLOT_UPLOADS = id_profile.SLOT_UPLOADS


def apply(frozen_model):
    return id_profile.apply(frozen_model)


def config(cfg):
    out = id_profile.config(cfg)
    out["ocr_profile"] = dict(copy.deepcopy(out["ocr_profile"]), recover_by_slot={s: RECOVER for s in SLOT_UPLOADS})
    return out


def describe():
    return dict(id_profile.describe(), version=VERSION, base_profile=id_profile.VERSION, recover=RECOVER,
                recover_trigger="identity/address-slot visual upload, not accepted and no grounded evidence "
                                "after the fast and deep OCR stages")
