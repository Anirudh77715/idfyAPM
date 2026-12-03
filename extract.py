"""Content-only parsing. Raster rows have no OCR text until an OCR visit is authorized."""
from __future__ import annotations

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
from PIL import Image, ImageFilter, ImageOps
from pptx import Presentation

os.environ.setdefault("OMP_THREAD_LIMIT", "1")
import tesserocr

_local = threading.local()
ASSETS = Path(__file__).resolve().parent / "assets"


class RenderError(RuntimeError):
    """Pixels could not be produced for a page (corrupt, truncated or mislabelled content)."""


class OcrError(RuntimeError):
    """The OCR engine failed on one page (engine initialisation or recognition error)."""


# Expected per-file failures inside the decode/render library calls of _pixels only. Elsewhere these
# exception types are programming errors and are raised.
RENDER_FAILURES = (OSError, ValueError, RuntimeError, EOFError, IndexError, KeyError, zipfile.BadZipFile,
                   Image.DecompressionBombError)


def _result(pages, error="", visual=False, raster_pages=0, source="file", content_type="", raster_index=None,
            hidden_parts=0):
    """raster_pages: pages with no native text but embedded pixels, observed while parsing (the free
    inventory cannot see this); raster_index: which pages those are (zero-based), so the router knows which
    unread pages could still hold content. source: "attachment" when the pages come from an email's one
    attachment. content_type: what the bytes are ("pdf", "image", "docx", "text", ...), detected from the
    bytes alone, never from the file name: identical bytes always give the identical record, whatever name
    or upload order they arrive with, and OCR renders pixels by this, so a PDF named .jpg is rendered as a
    PDF. hidden_parts: hidden or veryHidden worksheets left out of the pages (not evidence)."""
    raster_index = list(raster_index or [])
    return {"pages": list(pages) or [""], "error": error, "visual": visual,
            "raster_pages": raster_pages or len(raster_index), "raster_index": raster_index,
            "source": source, "content_type": content_type, "hidden_parts": int(hidden_parts)}


def _sniff(data):
    if data.startswith(b"%PDF"):
        return "pdf"
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*")):
        return "image"
    return ""


# RFC 5322 header field name at the very start of the bytes (no spaces, so "Date of birth: ..." is not one).
_HEADER = re.compile(rb"^[!-9;-~]+:")


def _is_email(data):
    """An RFC 5322 message, judged from its bytes: a header block that names it as mail (MIME-Version, or
    From together with To / Subject / Date). A text document whose lines look like "Label: value" is not."""
    if not _HEADER.match(data.lstrip(b"\r\n")[:200]):
        return False
    head = BytesParser(policy=policy.default).parsebytes(data, headersonly=True)
    names = {k.lower() for k in head.keys()}
    return "mime-version" in names or ("from" in names and bool(names & {"to", "subject", "date"}))


def _native_bytes(data):
    """Parse by what the bytes are. The file name and declared format play no part, so the native record
    (cached once per content digest) cannot depend on which copy of identical bytes arrives first."""
    stream = io.BytesIO(data)
    if data.startswith(b"%PDF"):
        with fitz.open(stream=data, filetype="pdf") as doc:
            if doc.needs_pass:
                return _result([""] * len(doc), "encrypted", content_type="pdf")
            texts = [p.get_text(sort=True).strip() for p in doc]
            raster = [i for i, (page, text) in enumerate(zip(doc, texts)) if not text and page.get_images()]
            return _result(texts, visual=True, raster_index=raster, content_type="pdf")
    if data.startswith((b"\xff\xd8\xff", b"\x89PNG", b"II*\x00", b"MM\x00*")):
        with Image.open(stream) as img:
            frames = getattr(img, "n_frames", 1)
            return _result([""] * frames, visual=True, raster_index=range(frames), content_type="image")
    if zipfile.is_zipfile(stream):
        with zipfile.ZipFile(stream) as archive:
            parts = set(archive.namelist())
        stream.seek(0)
        if "word/document.xml" in parts:
            doc = Document(stream)
            text = [p.text for p in doc.paragraphs]
            text.extend(" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows)
            return _result(["\n".join(text)], content_type="docx")
        if "xl/workbook.xml" in parts:
            wb = load_workbook(stream, read_only=True, data_only=True)
            try:
                # Only visible worksheets are evidence. A hidden or veryHidden sheet is not what the
                # submitter shows the bank, so it never becomes page text (it is counted, not read).
                visible = [ws for ws in wb.worksheets if ws.sheet_state == "visible"]
                return _result(["\n".join([ws.title] + [" | ".join(str(v) for v in row if v is not None)
                                for row in ws.values]) for ws in visible] or [""], content_type="xlsx",
                               hidden_parts=len(wb.worksheets) - len(visible))
            finally:
                wb.close()
        if "ppt/presentation.xml" in parts:
            deck = Presentation(stream)
            # Hidden slides (show="0") are not shown to the bank either: counted, never evidence.
            shown = [slide for slide in deck.slides if slide._element.get("show") not in ("0", "false")]
            return _result(["\n".join(s.text for s in slide.shapes if s.has_text_frame) for slide in shown] or [""],
                           content_type="pptx", hidden_parts=len(deck.slides) - len(shown))
        return _result([""], "unsupported_container")
    if _is_email(data):
        msg = BytesParser(policy=policy.default).parsebytes(data)
        attachments = list(msg.iter_attachments())
        if len(attachments) > 1:
            return _result([""], "multi_primary_bundle")
        if attachments:
            attached = _native_bytes(attachments[0].get_payload(decode=True) or b"")
            # A single scanned attachment (image or image-only PDF) keeps its pixels: `ocr` renders them
            # from the attachment. Encrypted or unreadable attachments keep their own review reasons.
            if any(attached["pages"]) or attached["error"] or attached["visual"]:
                return dict(attached, source="attachment")
            return _result([""], "unreadable_attachment")
        body = msg.get_body(preferencelist=("plain",))
        return _result([body.get_content() if body else ""], content_type="eml")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return _result([""], "unsupported_format")
    if "\x00" in text:
        return _result([""], "unsupported_format")   # binary content of a format we do not parse
    # Plain text, whatever the file is called (.txt, .csv, or a mislabelled .pdf): the decoded text as it is.
    return _result([text], content_type="text")


def native(path):
    """Native parse of a file's bytes; the path is only where to read them."""
    try:
        return _native_bytes(Path(path).read_bytes())
    except (ValueError, UnicodeError, OSError, RuntimeError, zipfile.BadZipFile, EOFError, KeyError):
        return _result([""], "unreadable")


def _attachment(path):
    """Bytes of an email's single attachment (the only email shape that reaches pixel OCR)."""
    msg = BytesParser(policy=policy.default).parsebytes(Path(path).read_bytes())
    parts = list(msg.iter_attachments())
    if len(parts) != 1:
        raise ValueError("pixel OCR of an email needs exactly one attachment")
    return parts[0].get_payload(decode=True) or b""


def _pixels(path, index, deep, content_type=None, source=None):
    """Render one page as grayscale. `content_type` and `source` come from the native parse (what the
    bytes are and whether they are an email's single attachment), so rendering follows the detected
    content, not the file name. Without them (direct calls) the bytes are sniffed the same way."""
    path = Path(path)
    try:
        attached = source == "attachment" or (source is None and _is_email(path.read_bytes()))
        data = _attachment(path) if attached else None
        if not content_type:
            if data is not None:
                head = data[:8]
            else:
                with path.open("rb") as handle:
                    head = handle.read(8)
            content_type = _sniff(head) or "image"
        if content_type == "pdf":
            with (fitz.open(stream=data, filetype="pdf") if data is not None
                  else fitz.open(path, filetype="pdf")) as doc:
                page = doc[index]
                pix = page.get_pixmap(matrix=fitz.Matrix(1.8 if deep else 1.35, 1.8 if deep else 1.35),
                                      colorspace=fitz.csGRAY, alpha=False)
                return Image.frombytes("L", (pix.width, pix.height), pix.samples)
        with Image.open(io.BytesIO(data) if data is not None else path) as img:
            img.seek(index)
            return img.convert("L")
    except RENDER_FAILURES as exc:
        raise RenderError(f"{type(exc).__name__}: {exc}") from exc


def _recognize(image, lang="eng"):
    if not hasattr(_local, "apis"):
        _local.apis = {}
    if lang not in _local.apis:
        _local.apis[lang] = tesserocr.PyTessBaseAPI(path=str(ASSETS), lang=lang, psm=tesserocr.PSM.SINGLE_BLOCK)
    api = _local.apis[lang]
    try:
        api.ClearAdaptiveClassifier()
        api.SetImage(image)
        text = api.GetUTF8Text().strip()
        quality = api.MeanTextConf()
    except RuntimeError as exc:   # tesserocr reports engine failures as RuntimeError
        raise OcrError(f"{type(exc).__name__}: {exc}") from exc
    return text, quality


def _read(image, lang="eng", threshold=None):
    """Recognize an image; with `threshold`, also read a copy with mid-tone backgrounds turned white
    (printed colour bands behind ID-card headers) and keep both texts."""
    text, quality = _recognize(image, lang)
    if threshold:
        extra = _recognize(image.point(lambda v: 0 if v < threshold else 255), lang)[0]
        text = f"{text}\n{extra}" if extra else text
    return text, quality


def parse_recover(spec):
    """'unsharp:<radius>:<percent>:<scale>' -> (radius, percent, scale). Part of the OCR cache key."""
    kind, radius, percent, scale = str(spec).split(":")
    if kind != "unsharp":
        raise ValueError(f"unknown recovery pass {spec!r}")
    return float(radius), int(percent), int(scale)


def ocr(path, index, deep=False, lang="eng", upright=False, threshold=None, recover=None, content_type=None,
        source=None):
    """OCR a single zero-based page. Deskew 90-degree scans by observed aspect, never generator tags.

    The defaults reproduce the frozen run. The identity profile (id_profile.py) passes lang="eng+hin"
    and a background `threshold` for identity/address uploads, and upright=True, which also tries a
    landscape page as it is: ID cards are landscape by design, so "wider than tall" does not by itself
    mean "rotated A4 scan". `recover` (id_recovery.py, deep stage only) is a targeted second read:
    the page upscaled and unsharp-masked, read as it is, for card images whose earlier reads carried
    no credential evidence (blurred card backs).
    """
    img = _pixels(path, index, deep, content_type, source)
    if img.getextrema()[0] >= 249:
        return ""
    if deep and recover:
        radius, percent, scale = parse_recover(recover)
        img = ImageOps.autocontrast(img)
        if scale > 1:
            img = img.resize((img.width * scale, img.height * scale), Image.Resampling.LANCZOS)
        img = img.filter(ImageFilter.UnsharpMask(radius=radius, percent=percent, threshold=0))
        return _read(img, lang, threshold)[0]
    if deep:
        img = ImageOps.autocontrast(img)
        if img.width > img.height * 1.14:
            # Try both directions (and, if asked, the page as it is); select by measured recognition quality.
            options = [_read(img.transpose(angle), lang, threshold) for angle in
                       (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270)]
            if upright:
                options.append(_read(img, lang, threshold))
            return max(options, key=lambda t: (t[1], len(t[0])))[0]
        if img.width < 650:
            img = img.resize((img.width * 2, img.height * 2), Image.Resampling.LANCZOS)
    return _read(img, lang, threshold)[0]
