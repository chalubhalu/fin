"""Hardened stdlib-only .xlsx parser with zip-bomb & XXE defenses (v2.23.0)."""

from __future__ import annotations

import csv
import io
import re
import defusedxml.ElementTree as ET
import zipfile
from datetime import date, timedelta

from app.errors import ApiError

MAX_XLSX_BYTES = 10 * 1024 * 1024  # 10 MB
MAX_XLSX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # 50 MB zip-bomb cap

_CELL_REF_RE = re.compile(r"^([A-Z]+)(\d+)$", re.IGNORECASE)
_MERGE_REF_RE = re.compile(r"^([A-Z]+)(\d+):([A-Z]+)(\d+)$", re.IGNORECASE)
_BUILTIN_DATE_FMT_IDS = set(range(14, 23)) | {45, 46, 47}
_EXCEL_EPOCH = date(1899, 12, 30)


def _tidy_numeric_str(raw: str) -> str:
    """Format Excel numeric text cleanly, eliminating binary float noise like 123.45000000000002."""
    s = raw.strip()
    if not s:
        return s
    try:
        if "." in s or "e" in s.lower():
            num = float(s)
            if num == int(num) and abs(num) < 1e15:
                return str(int(num))
            formatted = f"{num:.8f}".rstrip("0").rstrip(".")
            return formatted
    except ValueError:
        pass
    return s


def _col_letters_to_index(letters: str) -> int:
    idx = 0
    for ch in letters.upper():
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return max(0, idx - 1)


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def validate_xlsx_bytes(content: bytes) -> None:
    if len(content) > MAX_XLSX_BYTES:
        raise ApiError("PAYLOAD_TOO_LARGE", "XLSX file exceeds 10 MB limit.", status_code=413)
    if not content.startswith(b"PK\x03\x04"):
        raise ApiError("PARSE_ERROR", "Invalid XLSX file signature (expected PKZIP header).", status_code=422)
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            total_uncompressed = sum(max(0, info.file_size) for info in infos)
            if total_uncompressed > MAX_XLSX_UNCOMPRESSED_BYTES:
                raise ApiError("PARSE_ERROR", "XLSX archive exceeds maximum uncompressed size.", status_code=422)
            names = set(zf.namelist())
            if "xl/workbook.xml" not in names and "xl/worksheets/sheet1.xml" not in names:
                raise ApiError("PARSE_ERROR", "XLSX archive is missing workbook/worksheet XML.", status_code=422)
            for name in names:
                low = name.lower()
                if low.endswith(".xml") or low.endswith(".rels"):
                    raw_xml = zf.read(name).upper()
                    if b"<!DOCTYPE" in raw_xml or b"<!ENTITY" in raw_xml:
                        raise ApiError("PARSE_ERROR", "Unsafe XML DOCTYPE/ENTITY rejected in XLSX.", status_code=422)
    except ApiError:
        raise
    except zipfile.BadZipFile as exc:
        raise ApiError("PARSE_ERROR", f"Corrupt XLSX zip archive: {exc}", status_code=422) from exc


def _parse_shared_strings(zf: zipfile.ZipFile) -> list[str]:
    if "xl/sharedStrings.xml" not in zf.namelist():
        return []
    root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
    out: list[str] = []
    for si in root:
        if _local_tag(si.tag) != "si":
            continue
        parts: list[str] = []
        for elem in si.iter():
            if _local_tag(elem.tag) == "t" and elem.text is not None:
                parts.append(elem.text)
        out.append("".join(parts))
    return out


def _is_date_format_code(code: str) -> bool:
    cleaned = re.sub(r"\[[^\]]*\]", "", code)
    cleaned = re.sub(r'"[^"]*"', "", cleaned).lower()
    return any(tok in cleaned for tok in ("yy", "dd", "mm"))


def _parse_date_style_indices(zf: zipfile.ZipFile) -> set[int]:
    if "xl/styles.xml" not in zf.namelist():
        return set()
    root = ET.fromstring(zf.read("xl/styles.xml"))
    custom_date_fmt_ids: set[int] = set()
    date_xf_indices: set[int] = set()

    for child in root:
        tag = _local_tag(child.tag)
        if tag == "numFmts":
            for nf in child:
                if _local_tag(nf.tag) == "numFmt":
                    try:
                        fid = int(nf.attrib.get("numFmtId", "-1"))
                    except ValueError:
                        continue
                    code = nf.attrib.get("formatCode", "")
                    if _is_date_format_code(code):
                        custom_date_fmt_ids.add(fid)
        elif tag == "cellXfs":
            xf_idx = 0
            for xf in child:
                if _local_tag(xf.tag) == "xf":
                    try:
                        fid = int(xf.attrib.get("numFmtId", "-1"))
                    except ValueError:
                        fid = -1
                    if fid in _BUILTIN_DATE_FMT_IDS or fid in custom_date_fmt_ids:
                        date_xf_indices.add(xf_idx)
                    xf_idx += 1
    return date_xf_indices


def _ordered_sheet_paths(zf: zipfile.ZipFile) -> list[tuple[str, str]]:
    names = set(zf.namelist())
    if "xl/workbook.xml" in names:
        rels_map: dict[str, str] = {}
        if "xl/_rels/workbook.xml.rels" in names:
            rels_root = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
            for rel in rels_root:
                rid = rel.attrib.get("Id")
                target = rel.attrib.get("Target", "")
                if rid and target:
                    norm = target.lstrip("/")
                    if not norm.startswith("xl/"):
                        norm = f"xl/{norm}"
                    rels_map[rid] = norm

        wb_root = ET.fromstring(zf.read("xl/workbook.xml"))
        ordered: list[tuple[str, str]] = []
        for elem in wb_root.iter():
            if _local_tag(elem.tag) == "sheet":
                sname = elem.attrib.get("name", "Sheet")
                rid = next((v for k, v in elem.attrib.items() if k.endswith("}id") or k == "id"), None)
                path = rels_map.get(rid or "")
                if path and path in names:
                    ordered.append((sname, path))
        if ordered:
            return ordered

    fallback = sorted(n for n in names if re.match(r"^xl/worksheets/sheet\d+\.xml$", n, re.IGNORECASE))
    return [(f"Sheet{i + 1}", p) for i, p in enumerate(fallback)]


def parse_xlsx_sheets(content: bytes) -> list[tuple[str, list[list[str]]]]:
    validate_xlsx_bytes(content)
    sheets_out: list[tuple[str, list[list[str]]]] = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared_strings = _parse_shared_strings(zf)
        date_styles = _parse_date_style_indices(zf)
        sheet_specs = _ordered_sheet_paths(zf)

        for sheet_name, sheet_path in sheet_specs:
            root = ET.fromstring(zf.read(sheet_path))
            rows_out: list[list[str]] = []
            for elem in root.iter():
                if _local_tag(elem.tag) != "row":
                    continue
                row_cells: dict[int, str] = {}
                next_col = 0
                for c in elem:
                    if _local_tag(c.tag) != "c":
                        continue
                    ref = c.attrib.get("r", "")
                    m = _CELL_REF_RE.match(ref)
                    col_idx = _col_letters_to_index(m.group(1)) if m else next_col
                    next_col = col_idx + 1

                    ctype = c.attrib.get("t", "")
                    s_attr = c.attrib.get("s")
                    style_idx = int(s_attr) if s_attr and s_attr.isdigit() else -1

                    v_text: str | None = None
                    inline_parts: list[str] = []
                    for child in c:
                        lt = _local_tag(child.tag)
                        if lt == "v" and child.text is not None:
                            v_text = child.text
                        elif lt == "is":
                            for t_el in child.iter():
                                if _local_tag(t_el.tag) == "t" and t_el.text is not None:
                                    inline_parts.append(t_el.text)

                    val_str = ""
                    if ctype == "s" and v_text is not None:
                        s_idx = int(v_text) if v_text.isdigit() else -1
                        val_str = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                    elif ctype == "inlineStr":
                        val_str = "".join(inline_parts)
                    elif ctype == "b" and v_text is not None:
                        val_str = "TRUE" if v_text == "1" else "FALSE"
                    elif ctype == "str" and v_text is not None:
                        val_str = v_text
                    elif v_text is not None:
                        if style_idx in date_styles:
                            try:
                                num = float(v_text)
                                if 0 < num < 2958466:
                                    val_str = (_EXCEL_EPOCH + timedelta(days=int(num))).isoformat()
                                else:
                                    val_str = v_text
                            except ValueError:
                                val_str = v_text
                        else:
                            val_str = _tidy_numeric_str(v_text)

                    row_cells[col_idx] = val_str

                if row_cells:
                    max_col = max(row_cells.keys())
                    row_list = [row_cells.get(i, "") for i in range(max_col + 1)]
                    if any(cell.strip() for cell in row_list):
                        rows_out.append(row_list)
            sheets_out.append((sheet_name, rows_out))
    return sheets_out


def _rows_to_csv_str(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")
    for r in rows:
        writer.writerow(r)
    return buf.getvalue()


def xlsx_to_csv_bytes(content: bytes) -> bytes:
    sheets = [(name, rows) for name, rows in parse_xlsx_sheets(content) if rows]
    if not sheets:
        return b""
    best_name, best_rows = max(sheets, key=lambda item: len(item[1]))
    _ = best_name
    return _rows_to_csv_str(best_rows).encode("utf-8")


def _extract_merge_ranges(root: ET.Element) -> list[tuple[int, int, int, int]]:
    """Return list of (start_row, start_col, end_row, end_col) using 1-based row numbers & 0-based col indices."""
    merges: list[tuple[int, int, int, int]] = []
    for elem in root.iter():
        if _local_tag(elem.tag) == "mergeCell":
            ref = elem.attrib.get("ref", "")
            m = _MERGE_REF_RE.match(ref.strip())
            if m:
                c1 = _col_letters_to_index(m.group(1))
                r1 = int(m.group(2))
                c2 = _col_letters_to_index(m.group(3))
                r2 = int(m.group(4))
                merges.append((r1, c1, r2, c2))
    return merges


def _is_banner_row(row: list[str], row_num: int, merges: list[tuple[int, int, int, int]]) -> str | None:
    """Detect merged or repeated full-width title/banner rows; return collapsed banner text or None."""
    non_empty = [c.strip() for c in row if c.strip()]
    if not non_empty:
        return None
    # Case 1: Single non-empty cell spanning a horizontal merge range (c2 > c1)
    if len(non_empty) == 1:
        for r1, c1, r2, c2 in merges:
            if r1 <= row_num <= r2 and c2 > c1:
                return non_empty[0]
        if len(row) >= 3 and len(non_empty[0]) >= 12:
            return non_empty[0]
    # Case 2: Repeated identical non-empty cells across >= 2 columns (Excel merged-cell export artifact)
    if len(non_empty) >= 2 and len(set(non_empty)) == 1:
        return non_empty[0]
    return None


def extract_xlsx_structured_sheets(content: bytes) -> list[dict[str, object]]:
    """Parse XLSX into structured sheets with collapsed banners, detected table header row, and tidy rows."""
    validate_xlsx_bytes(content)
    out: list[dict[str, object]] = []
    with zipfile.ZipFile(io.BytesIO(content)) as zf:
        shared_strings = _parse_shared_strings(zf)
        date_styles = _parse_date_style_indices(zf)
        sheet_specs = _ordered_sheet_paths(zf)

        for sheet_name, sheet_path in sheet_specs:
            root = ET.fromstring(zf.read(sheet_path))
            merges = _extract_merge_ranges(root)
            numbered_rows: list[tuple[int, list[str]]] = []
            auto_row = 0
            for elem in root.iter():
                if _local_tag(elem.tag) != "row":
                    continue
                r_attr = elem.attrib.get("r")
                row_num = int(r_attr) if r_attr and r_attr.isdigit() else (auto_row + 1)
                auto_row = row_num
                row_cells: dict[int, str] = {}
                next_col = 0
                for c in elem:
                    if _local_tag(c.tag) != "c":
                        continue
                    ref = c.attrib.get("r", "")
                    m = _CELL_REF_RE.match(ref)
                    col_idx = _col_letters_to_index(m.group(1)) if m else next_col
                    next_col = col_idx + 1

                    ctype = c.attrib.get("t", "")
                    s_attr = c.attrib.get("s")
                    style_idx = int(s_attr) if s_attr and s_attr.isdigit() else -1

                    v_text: str | None = None
                    inline_parts: list[str] = []
                    for child in c:
                        lt = _local_tag(child.tag)
                        if lt == "v" and child.text is not None:
                            v_text = child.text
                        elif lt == "is":
                            for t_el in child.iter():
                                if _local_tag(t_el.tag) == "t" and t_el.text is not None:
                                    inline_parts.append(t_el.text)

                    val_str = ""
                    if ctype == "s" and v_text is not None:
                        s_idx = int(v_text) if v_text.isdigit() else -1
                        val_str = shared_strings[s_idx] if 0 <= s_idx < len(shared_strings) else ""
                    elif ctype == "inlineStr":
                        val_str = "".join(inline_parts)
                    elif ctype == "b" and v_text is not None:
                        val_str = "TRUE" if v_text == "1" else "FALSE"
                    elif ctype == "str" and v_text is not None:
                        val_str = v_text
                    elif v_text is not None:
                        if style_idx in date_styles:
                            try:
                                num = float(v_text)
                                if 0 < num < 2958466:
                                    val_str = (_EXCEL_EPOCH + timedelta(days=int(num))).isoformat()
                                else:
                                    val_str = _tidy_numeric_str(v_text)
                            except ValueError:
                                val_str = _tidy_numeric_str(v_text)
                        else:
                            val_str = _tidy_numeric_str(v_text)

                    row_cells[col_idx] = val_str

                if row_cells:
                    max_col = max(row_cells.keys())
                    row_list = [row_cells.get(i, "") for i in range(max_col + 1)]
                    if any(cell.strip() for cell in row_list):
                        numbered_rows.append((row_num, row_list))

            banners: list[str] = []
            header_idx = 0
            for idx, (rnum, rlist) in enumerate(numbered_rows):
                btext = _is_banner_row(rlist, rnum, merges)
                if btext is not None and idx < 6:
                    if btext not in banners:
                        banners.append(btext)
                    header_idx = idx + 1
                else:
                    header_idx = idx
                    break

            table_rows = [rlist for _rnum, rlist in numbered_rows[header_idx:]]
            if not table_rows and numbered_rows:
                table_rows = [rlist for _rnum, rlist in numbered_rows]
                header_idx = 0

            col_count = max((len(r) for r in table_rows[:250]), default=0)
            out.append(
                {
                    "name": sheet_name,
                    "banners": banners,
                    "header_row_index": header_idx,
                    "rows": table_rows,
                    "total_rows": len(table_rows),
                    "col_count": col_count,
                }
            )
    return out


def extract_xlsx_text(content: bytes) -> str:
    sheets = [(name, rows) for name, rows in parse_xlsx_sheets(content) if rows]
    if not sheets:
        return ""
    blocks = [f"Sheet: {name}\n{_rows_to_csv_str(rows).strip()}" for name, rows in sheets]
    return "\n\n".join(blocks)
