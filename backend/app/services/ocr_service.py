"""100% Local On-Device OCR via Apple Vision (macOS) or Tesseract fallback (v3.18.0)."""

from __future__ import annotations

import io
import logging
import shutil
import subprocess
import sys
import tempfile

logger = logging.getLogger(__name__)

_SAFE_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".heic", ".tiff", ".bmp"}

_APPLE_VISION_SWIFT = r"""
import Foundation
import Vision
import AppKit

guard CommandLine.arguments.count > 1 else { exit(1) }
let path = CommandLine.arguments[1]
guard let img = NSImage(contentsOfFile: path),
      let cgImg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    exit(2)
}

var lines: [String] = []
let request = VNRecognizeTextRequest { req, _ in
    guard let obs = req.results as? [VNRecognizedTextObservation] else { return }
    for o in obs {
        if let top = o.topCandidates(1).first {
            lines.append(top.string)
        }
    }
}
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true

let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
do {
    try handler.perform([request])
    print(lines.joined(separator: "\n"))
} catch {
    exit(3)
}
"""


def ocr_image_bytes(content: bytes, ext: str = ".png") -> tuple[str, str]:
    """Run strictly local on-device OCR on image bytes. Returns (text, engine_name). Zero network calls."""
    if not content:
        return ("", "unavailable")
    safe_ext = ext.lower() if ext.lower() in _SAFE_IMAGE_EXTS else ".png"

    # 1. macOS native Apple Vision framework (zero third-party deps)
    if sys.platform == "darwin" and shutil.which("swift"):
        try:
            with tempfile.NamedTemporaryFile(suffix=safe_ext, delete=True) as tmp:
                tmp.write(content)
                tmp.flush()
                proc = subprocess.run(  # noqa: S603, S607
                    ["swift", "-", tmp.name],
                    input=_APPLE_VISION_SWIFT,
                    text=True,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
            if proc.returncode == 0:
                return (proc.stdout.strip(), "apple_vision")
            logger.debug("Apple Vision OCR exited %s: %s", proc.returncode, (proc.stderr or "")[:200])
        except Exception as exc:
            logger.debug("Apple Vision OCR unavailable/failed: %s", exc)

    # 2. Cross-platform local Tesseract fallback
    tesseract_bin = shutil.which("tesseract")
    if tesseract_bin:
        try:
            with tempfile.NamedTemporaryFile(suffix=safe_ext, delete=True) as tmp:
                tmp.write(content)
                tmp.flush()
                proc = subprocess.run(  # noqa: S603
                    [tesseract_bin, tmp.name, "stdout"],
                    text=True,
                    capture_output=True,
                    timeout=15,
                    check=False,
                )
            if proc.returncode == 0:
                return (proc.stdout.strip(), "tesseract")
            logger.debug("Tesseract OCR exited %s: %s", proc.returncode, (proc.stderr or "")[:200])
        except Exception as exc:
            logger.debug("Tesseract OCR unavailable/failed: %s", exc)

    return ("", "unavailable")


def ocr_pdf_bytes(content: bytes, max_pages: int = 5) -> tuple[str, str]:
    """Render up to `max_pages` scanned PDF pages to PNG in memory and run local OCR."""
    if not content:
        return ("", "unavailable")
    try:
        import pdfplumber

        pages_text: list[str] = []
        last_engine = "unavailable"
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages[: max(1, max_pages)]:
                img = page.to_image(resolution=150).original
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                txt, engine = ocr_image_bytes(buf.getvalue(), ext=".png")
                if engine != "unavailable":
                    last_engine = engine
                if txt:
                    pages_text.append(txt)
        return ("\n\n".join(pages_text).strip(), last_engine)
    except Exception as exc:
        logger.debug("PDF OCR fallback failed: %s", exc)
        return ("", "unavailable")
