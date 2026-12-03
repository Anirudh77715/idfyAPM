"""Opt-in identity-document profile: the post-freeze fix found by the Aadhaar out-of-distribution check.

The frozen run never uses this module; `outputs/final_run` stays exactly as submitted. `apply(model)`
returns a copy of the frozen model with new evidence vocabulary, and `config(cfg)` adds the OCR profile:

1. Aadhaar vocabulary in the identity and address evidence rules: the word "Aadhaar", UIDAI's English
   and Hindi names, "DOB", "Government of India", in Latin and Devanagari script, taken from the
   standard printed card layout.
2. OCR for identity- and address-slot uploads only: English + Hindi, plus a second read with printed
   colour bands thresholded to white (Aadhaar headers sit on orange/green brush strokes). Deep OCR also
   tries a landscape page as it is (the frozen deep pass assumes any landscape page is a rotated A4 scan).

Developed on the tuning half of the card-level split only (scripts/external_aadhaar.py card_split).
A short-text guard on the critical screens was tried and dropped: it changed no tuning-card decision,
because grounded identity evidence alone stops the Legal Contract screen from alerting on the cards.
Nothing is refitted: the classifier weights, calibration, screen cutoffs and gate set are the frozen ones.
"""
from __future__ import annotations

import copy
import re

import model as base

VERSION = "id-profile-1"
# Aadhaar credential: the word itself, UIDAI's English and Hindi names (the Hindi middle word
# "पहचान" is allowed to be misread), the uidai domain and the enrolment number label.
AADHAAR = (r"आधार|uidai|(?:unique\s+)?identification\s+authority|विशिष्ट.{0,14}प्राधिकरण"
           r"|enrol?l?ment\s+no\s*[.:]")
ISSUER = r"government\s+of\s+ind\w*|भारत\s+सरकार"
BIRTH = r"\bdob\b|year\s+of\s+birth|जन्म\s*(?:तिथि|तारीख)"
SLOT_UPLOADS = ("identity_check", "residence_check")
OCR_PROFILE = {"lang_by_slot": {s: "eng+hin" for s in SLOT_UPLOADS},
               # Second read with mid-tone colour bands turned white (chosen on tuning cards only).
               "threshold_by_slot": {s: 110 for s in SLOT_UPLOADS},
               "upright_landscape": True}


def patterns():
    """Frozen patterns with the Aadhaar terms added to the identity (2) and address (3) concepts.

    Concept positions are unchanged, so the frozen grounding rules (a credential hit among concepts
    0-4 plus the matching upload slot) still decide whether evidence is meaningful.
    """
    out = [list(p) for p in base.PATTERNS]
    for ci in (2, 3):
        out[ci][0] += "|" + AADHAAR   # the Aadhaar credential concept
        out[ci][-2] += "|" + ISSUER   # issuing authority
        out[ci][-1] += "|" + BIRTH    # date of birth
    return out


def apply(frozen_model):
    fixed = copy.copy(frozen_model)
    fixed.regex = [[re.compile(s, re.I) for s in phrases] for phrases in patterns()]
    fixed.credential = re.compile(base.CREDENTIAL.pattern + "|" + AADHAAR, re.I)
    return fixed


def config(cfg):
    return dict(cfg, ocr_profile=copy.deepcopy(OCR_PROFILE))


def describe():
    return dict(version=VERSION, aadhaar_terms=AADHAAR, issuer_terms=ISSUER, birth_terms=BIRTH,
                ocr_profile=OCR_PROFILE)
