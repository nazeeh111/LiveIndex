"""Rasterize and OCR trusted local documents. Page boxes use top-left normalized coordinates."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import threading
from collections import defaultdict
from pathlib import Path

from .models import Part, split

# PDFium is not thread-safe, including calls on different documents.
_PDF_LOCK = threading.RLock()


def _png(image):
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _pdf_page(doc, number, pixels):
    with _PDF_LOCK:
        page = doc[number - 1]
        try:
            textpage = page.get_textpage()
            try:
                text = textpage.get_text_bounded().replace("\r\n", "\n")
            finally:
                textpage.close()
            scale = min(3, pixels / max(page.get_size()))
            bitmap = page.render(scale=scale)
            try:
                return _png(bitmap.to_pil()), text
            finally:
                bitmap.close()
        finally:
            page.close()


def _image(raw, number, pixels):
    from PIL import Image, ImageOps

    with Image.open(io.BytesIO(raw)) as image:
        image.seek(number - 1)
        image.thumbnail((pixels, pixels))
        return _png(ImageOps.exif_transpose(image).convert("RGB"))


def render(raw, kind, page, *, pixels=1600):
    if page < 1 or kind not in {"pdf", "image"}:
        raise ValueError("Expected a PDF or image page")
    try:
        if kind == "image":
            return _image(raw, page, pixels)
        import pypdfium2 as pdf

        with _PDF_LOCK, pdf.PdfDocument(raw) as doc:
            if page > len(doc):
                raise ValueError("Page is out of range")
            return _pdf_page(doc, page, pixels)[0]
    except ImportError as exc:
        raise RuntimeError("Install the documents extra to preview pages") from exc


def parse_tsv(tsv, page):
    """Convert Tesseract word boxes to line regions, retaining low-confidence words."""
    width = height = 0
    lines = defaultdict(list)
    for row in tsv.splitlines():
        fields = row.split("\t", 11)
        if len(fields) < 11 or not fields[0].isdigit():
            continue
        x, y, w, h = map(int, fields[6:10])
        if fields[0] == "1":
            width, height = w, h
        elif fields[0] == "5" and len(fields) == 12 and fields[11].strip():
            lines[tuple(fields[1:5])].append((fields[11], x, y, x + w, y + h))
    if not width or not height:
        raise ValueError("No page dimensions in OCR output")
    parts = []
    for words in lines.values():
        text = " ".join(w[0] for w in words)
        x = min(w[1] for w in words)
        y = min(w[2] for w in words)
        right = max(w[3] for w in words)
        bottom = max(w[4] for w in words)
        parts.append(
            Part(
                text,
                page=page,
                box=(x / width, y / height, (right - x) / width, (bottom - y) / height),
            )
        )
    return parts


def _recognize(png, page):
    directory = os.environ.get("LIVEINDEX_OCR_DIR")
    if directory:
        from .ocr import verify

        verify(directory)
        cmd = ["node", str(Path(__file__).with_name("native") / "recognize.cjs"), directory]
    elif shutil.which("tesseract"):
        cmd = ["tesseract", "stdin", "stdout", "-l", "eng", "tsv"]
    else:
        raise RuntimeError("OCR unavailable. Install Tesseract or configure LIVEINDEX_OCR_DIR")
    result = subprocess.run(cmd, input=png, capture_output=True, timeout=120, check=True)
    return parse_tsv(result.stdout.decode("utf-8"), page)


def _portable(raw, pdf):
    from PIL import Image

    parts = []
    issues = []
    doc = None
    if pdf:
        import pypdfium2

        with _PDF_LOCK:
            doc = pypdfium2.PdfDocument(raw)
            pages = len(doc)
    else:
        with Image.open(io.BytesIO(raw)) as image:
            pages = getattr(image, "n_frames", 1)
    try:
        for number in range(1, pages + 1):
            start = len(parts)
            try:
                if doc is not None:
                    png, text = _pdf_page(doc, number, 2200)
                    parts.extend(split(text, page=number))
                else:
                    png = _image(raw, number, 2400)
                recognized = _recognize(png, number)
                parts.extend(recognized)
                if start == len(parts):
                    issues.append(f"page {number} no text recognized")
            except (ValueError, OSError, RuntimeError, subprocess.SubprocessError) as exc:
                issues.append(f"page {number}: {str(exc)[:180]}")
    finally:
        if doc is not None:
            with _PDF_LOCK:
                doc.close()
    return parts, issues


def extract_visual(raw, suffix):
    pdf = suffix == "pdf"
    if sys.platform == "darwin" and not os.environ.get("LIVEINDEX_OCR_DIR"):
        from .apple import recognize

        try:
            result = recognize(raw, pdf)
        except (OSError, RuntimeError):
            if not shutil.which("tesseract"):
                raise
        else:
            if not result["issues"] or not shutil.which("tesseract"):
                parts = []
                for fragment in result["fragments"]:
                    text, page = fragment["text"], fragment["page"]
                    if box := fragment.get("box"):
                        parts.append(Part(text, page=page, box=tuple(box)))
                    else:
                        parts.extend(split(text, page=page))
                return parts, result["issues"]
    try:
        return _portable(raw, pdf)
    except ImportError as exc:
        raise RuntimeError("Install the documents extra for PDF and image extraction") from exc
