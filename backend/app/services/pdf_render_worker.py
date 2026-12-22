"""Zero-app-import PDFium rendering worker (v3.21.1 P0 SIGSEGV isolation).

This module MUST NOT import FastAPI, SQLAlchemy, or any `app.*` modules so
`multiprocessing` with `spawn` starts fast and isolates `libpdfium` C memory
completely from the main uvicorn server process.
"""

from __future__ import annotations

import io

import pypdfium2 as pdfium
from PIL import Image


def pdfium_page_count(raw_bytes: bytes) -> int:
    """Return 1-based page count for a PDF."""
    pdf = pdfium.PdfDocument(raw_bytes)
    try:
        return len(pdf)
    finally:
        pdf.close()


def pdfium_render_thumbnail(raw_bytes: bytes, max_width: int) -> bytes:
    """Render page 1 of a PDF to PNG bytes scaled to <= max_width."""
    clamped_w = max(160, min(1200, int(max_width)))
    pdf = pdfium.PdfDocument(raw_bytes)
    try:
        if len(pdf) < 1:
            raise ValueError("PDF has no pages.")
        page = pdf[0]
        try:
            page_w = max(1.0, float(page.get_width()))
            scale = max(0.5, min(2.0, clamped_w / page_w))
            bitmap = page.render(scale=scale)
            try:
                pil_img = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        pdf.close()

    if pil_img.width > clamped_w:
        ratio = clamped_w / float(pil_img.width)
        pil_img = pil_img.resize(
            (clamped_w, max(1, int(round(pil_img.height * ratio)))),
            Image.Resampling.LANCZOS,
        )

    out_buf = io.BytesIO()
    pil_img.save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()


def pdfium_render_page(raw_bytes: bytes, page_num: int, scale: float) -> bytes | None:
    """Render a 1-indexed PDF page to PNG bytes (<= 1800px wide), or None if page_num is out of range."""
    if page_num < 1:
        return None
    clamped_scale = round(max(0.75, min(2.5, float(scale))), 2)
    pdf = pdfium.PdfDocument(raw_bytes)
    try:
        total_pages = len(pdf)
        if page_num > total_pages:
            return None
        page = pdf[page_num - 1]
        try:
            bitmap = page.render(scale=clamped_scale)
            try:
                pil_img = bitmap.to_pil().convert("RGB")
            finally:
                bitmap.close()
        finally:
            page.close()
    finally:
        pdf.close()

    if pil_img.width > 1800:
        ratio = 1800.0 / float(pil_img.width)
        pil_img = pil_img.resize(
            (1800, max(1, int(round(pil_img.height * ratio)))),
            Image.Resampling.LANCZOS,
        )

    out_buf = io.BytesIO()
    pil_img.save(out_buf, format="PNG", optimize=True)
    return out_buf.getvalue()
