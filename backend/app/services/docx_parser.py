"""Hardened stdlib-only .docx parser with zip-bomb & XXE defenses (v3.18.0)."""

from __future__ import annotations

import io
import zipfile

import defusedxml.ElementTree as ET

from app.errors import ApiError

MAX_DOCX_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb cap


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def validate_docx_bytes(content: bytes) -> None:
    if len(content) > MAX_DOCX_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "DOCX file exceeds 10 MB limit.", status_code=413)
    if not content.startswith(b"PK\x03\x04"):
        raise ApiError("PARSE_ERROR", "Invalid DOCX file signature (expected PKZIP header).", status_code=422)
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            total_uncompressed = sum(max(0, info.file_size) for info in infos)
            if total_uncompressed > MAX_DOCX_UNCOMPRESSED_BYTES:
                raise ApiError("PARSE_ERROR", "DOCX archive exceeds maximum uncompressed size.", status_code=422)
            names = set(zf.namelist())
            if "word/document.xml" not in names:
                raise ApiError("PARSE_ERROR", "DOCX archive is missing word/document.xml.", status_code=422)
            for name in names:
                low = name.lower()
                if low.endswith(".xml") or low.endswith(".rels"):
                    raw_xml = zf.read(name).upper()
                    if b"<!DOCTYPE" in raw_xml or b"<!ENTITY" in raw_xml:
                        raise ApiError("PARSE_ERROR", "Unsafe XML DOCTYPE/ENTITY rejected in DOCX.", status_code=422)
    except ApiError:
        raise
    except zipfile.BadZipFile as exc:
        raise ApiError("PARSE_ERROR", f"Corrupt DOCX zip archive: {exc}", status_code=422) from exc


def _extract_paragraph_text(p_elem: ET.Element) -> str:
    parts: list[str] = []
    for elem in p_elem.iter():
        tag = _local_tag(elem.tag)
        if tag == "t" and elem.text:
            parts.append(elem.text)
        elif tag == "tab":
            parts.append("\t")
        elif tag == "br":
            parts.append("\n")
    return "".join(parts).strip()


def extract_docx_text(content: bytes) -> str:
    """Extract clean paragraph text and pipe-separated table rows from a hardened .docx archive."""
    validate_docx_bytes(content)
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        root = ET.fromstring(zf.read("word/document.xml"))

    body = None
    for child in root:
        if _local_tag(child.tag) == "body":
            body = child
            break
    container = body if body is not None else root

    lines: list[str] = []
    for child in container:
        tag = _local_tag(child.tag)
        if tag == "p":
            txt = _extract_paragraph_text(child)
            if txt:
                lines.append(txt)
        elif tag == "tbl":
            for tr in child:
                if _local_tag(tr.tag) != "tr":
                    continue
                cells: list[str] = []
                for tc in tr:
                    if _local_tag(tc.tag) != "tc":
                        continue
                    cell_parts = [
                        _extract_paragraph_text(p)
                        for p in tc
                        if _local_tag(p.tag) == "p"
                    ]
                    cell_text = " ".join(part for part in cell_parts if part).strip()
                    cells.append(cell_text)
                if any(cells):
                    lines.append(" | ".join(cells))
    return "\n".join(lines)
