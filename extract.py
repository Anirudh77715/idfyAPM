"""Content-only parsing. Raster rows have no OCR text until an OCR visit is authorized."""
from __future__ import annotations

import csv
import io
import os
import re
import threading
import zipfile
from email import policy
from email.parser import BytesParser
from pathlib import Path

import fitz
from docx import Document
from openpyxl import load_workbook
from PIL import Image, ImageOps
from pptx import Presentation

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
import tesserocr

_local = threading.local()
ASSETS = Path(__file__).resolve().parent / "assets"


def _result(pages, error="", visual=False):
    return {"pages": list(pages) or [""], "error": error, "visual": visual}


def _native_bytes(data, suffix):
    stream = io.BytesIO(data)
    if data.startswith(b"%PDF"):
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                return _result([""] * len(doc), "encrypted")
            return _result([p.get_text(sort=True).strip() for p in doc], visual=True)
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*")):
        with Image.open(stream) as img:
            return _result([""] * getattr(img, "n_frames", 1), visual=True)
    if zipfile.is_zipfile(stream):
        with zipfile.ZipFile(stream) as archive:
            parts = set(archive.namelist())
        stream.seek(0)
        if "word/document.xml" in parts:
            doc = Document(stream)
            text = [p.text for p in doc.paragraphs]
            text.extend(" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
            return _result(["\n".join(text)])
        if "xl/workbook.xml" in parts:
            wb = load_workbook(stream, read_only=True, data_only=True)
            try:
                return _result(["\n".join([ws.title] + [" | ".join(str(v) for v in row if v is not None)
                        for row in ws.values]) for ws in wb.worksheets])
            finally:
                wb.close()
        if "ppt/presentation.xml" in parts:
            deck = Presentation(stream)
            return _result(["\n".join(s.text for s in slide.shapes if s.has_text_frame) for slide in deck.slides])
        return _result([""], "unsupported_container")
    if suffix == ".eml":
        msg = BytesParser(policy=policy.default).parsebytes(data)
        attachments = list(msg.iter_attachments())
        if len(attachments) > 1:
            return _result([""], "multi_primary_bundle")
        if attachments:
            attachment = attachments[0]
            attached = _native_bytes(attachment.get_payload(decode=True) or b"", 
                                     Path(attachment.get_filename() or "").suffix.lower())
            return attached if any(attached["pages"]) or attached["error"] else _result([""], "unreadable_attachment")
        body = msg.get_body(preferencelist=("plain",))
        return _result([body.get_content() if body else ""])
    if suffix in {".txt", ".csv"}:
        text = data.decode("utf-8-sig")
        if suffix == ".csv":
            text = "\n".join(" | ".join(row) for row in csv.reader(io.StringIO(text)))
        return _result([text])
    return _result([""], "unsupported_format")


def native(path):
    path = Path(path)
    try:
        return _native_bytes(path.read_bytes(), path.suffix.lower())
    except (ValueError, UnicodeError, OSError, RuntimeError, zipfile.BadZipFile, EOFError, KeyError):
        return _result([""], "unreadable")


def _pixels(path, index, deep):
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        with fitz.open(path) as doc:
            page = doc[index]
            pix = page.get_pixmap(matrix=fitz.Matrix(1.8 if deep else 1.35, 1.8 if deep else 1.35),
                                  colorspace=fitz.csGRAY, alpha=False)
            return Image.frombytes("L", (pix.width, pix.height), pix.samples)
    with Image.open(path) as img:
        img.seek(index)
        return img.convert("L")


def _recognize(image):
    if not hasattr(_local, "api"):
        _local.api = tesserocr.PyTessBaseAPI(path=str(ASSETS), lang="eng", psm=tesserocr.PSM.SINGLE_BLOCK)
    api = _local.api
    api.ClearAdaptiveClassifier()
    api.SetImage(image)
    text = api.GetUTF8Text().strip()
    quality = api.MeanTextConf()
    return text, quality


def ocr(path, index, deep=False):
    """OCR a single zero-based page. Deskew 90-degree scans by observed aspect, never generator tags."""
    img = _pixels(path, index, deep)
    if img.getextrema()[0] >= 249:
        return ""
    if deep:
        img = ImageOps.autocontrast(img)
        if img.width > img.height * 1.14:
            # Try both directions; select by measured recognition quality.
            options = [_recognize(img.transpose(angle)) for angle in
                       (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270)]
            return max(options, key=lambda t: (t[1], len(t[0])))[0]
        if img.width < 650:
            img = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
    return _recognize(img)[0]
