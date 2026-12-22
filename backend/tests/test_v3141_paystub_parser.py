"""Regression tests for v3.14.1: Workday/UltiPro paystub PDF parser (6-dec hours guard, 4-col deductions, Pay Summary YTD Gross) (SEC-01)."""

from __future__ import annotations

from app.services.pdf_parser import parse_paystub_pdf


def _build_synthetic_workday_ultipro_pdf() -> bytes:
    """Build a 100% synthetic single-page Workday/UltiPro pay statement PDF (fictional names/employer/numbers)."""
    ops: list[str] = []

    def _draw_table(x0: int, y_top: int, col_widths: list[int], row_h: int, rows: list[list[str]]) -> None:
        total_w = sum(col_widths)
        total_h = row_h * len(rows)
        for r_idx in range(len(rows) + 1):
            y = y_top - r_idx * row_h
            ops.append(f"{x0} {y} m {x0 + total_w} {y} l S")
        cx = x0
        for w in col_widths:
            ops.append(f"{cx} {y_top} m {cx} {y_top - total_h} l S")
            cx += w
        ops.append(f"{cx} {y_top} m {cx} {y_top - total_h} l S")

        for r_idx, row in enumerate(rows):
            cx = x0
            y_text = y_top - r_idx * row_h - 10
            for c_idx, cell in enumerate(row):
                esc = cell.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"BT /F1 6.5 Tf {cx + 2} {y_text} Td ({esc}) Tj ET")
                cx += col_widths[c_idx]

    ops.append("BT /F1 9 Tf 30 765 Td (Employer: Acme Health Corp   Employee: Jordan Sample   Pay Date: 12/26/2026) Tj ET")

    # 1. Earnings table with 6-decimal Total Hours row that previously mis-matched as $80.00!
    _draw_table(
        30,
        740,
        [130, 80, 70, 75],
        15,
        [
            ["Earnings", "Hours", "Current", "YTD"],
            ["Regular", "64.000000", "3,653.85", "95,000.00"],
            ["Holiday", "16.000000", "192.31", "5,000.00"],
            ["Total Hours Worked", "64.000000", "Total Hours", "80.000000"],
        ],
    )

    # 2. 4-Column Deductions table (Employee Current | Employee YTD | Employer Current | Employer YTD)
    _draw_table(
        30,
        660,
        [120, 75, 75, 75, 75],
        15,
        [
            ["Deductions", "Employee Current", "Employee YTD", "Employer Current", "Employer YTD"],
            ["401k Pretax", "903.85", "23,500.00", "0.00", "0.00"],
            ["After Tax", "461.54", "12,000.00", "0.00", "0.00"],
            ["401K ER Match", "0.00", "0.00", "173.08", "4,500.00"],
        ],
    )

    # 3. 2-Column Taxes table (Current | YTD) including CA Disability Employee
    _draw_table(
        30,
        575,
        [180, 80, 80],
        15,
        [
            ["Taxes", "Current", "YTD"],
            ["Federal Income Tax", "923.08", "24,000.00"],
            ["CA State Income Tax", "250.00", "6,500.00"],
            ["Employee Medicare", "55.77", "1,450.00"],
            ["Social Security Employee Tax", "238.46", "6,200.00"],
            ["CA Disability Employee", "46.15", "1,200.00"],
        ],
    )

    # 4. Pay Summary table (Gross | FIT Taxable Wages | Taxes | Deductions | Net Pay)
    _draw_table(
        30,
        460,
        [80, 80, 90, 80, 80, 80],
        15,
        [
            ["Pay Summary", "Gross", "FIT Taxable Wages", "Taxes", "Deductions", "Net Pay"],
            ["Current", "3,846.16", "2,942.31", "1,513.46", "1,365.39", "967.31"],
            ["YTD", "100,000.00", "76,500.00", "39,350.00", "35,500.00", "25,150.00"],
        ],
    )

    stream_bytes = "\n".join(ops).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(pdf)


def test_workday_ultipro_paystub_ignores_6dec_hours_and_extracts_all_fields() -> None:
    """6-decimal Total Hours (80.000000) must never overwrite ytd_gross_minor; Pay Summary & 4-col Deductions extract cleanly."""
    pdf_bytes = _build_synthetic_workday_ultipro_pdf()
    parsed = parse_paystub_pdf(pdf_bytes)

    assert parsed["pay_date"] == "2026-12-26"
    assert parsed["tax_year"] == 2026
    assert parsed["is_full_year_summary"] is True
    assert parsed["annualization_mode"] == "ytd_as_is"

    # Authoritative Pay Summary YTD Gross ($100,000.00), NOT $80.00 from 80.000000 hours!
    assert parsed["ytd_gross_minor"] == 10_000_000
    assert parsed["ytd_regular_minor"] == 10_000_000  # Regular ($95k) + Holiday ($5k)

    # 4-Column Deductions (Employee YTD + Employer YTD)
    assert parsed["ytd_pretax_401k_minor"] == 2_350_000
    assert parsed["ytd_aftertax_401k_minor"] == 1_200_000
    assert parsed["ytd_employer_401k_match_minor"] == 450_000

    # 2-Column Taxes (YTD) including CA Disability Employee
    assert parsed["ytd_fed_withheld_minor"] == 2_400_000
    assert parsed["ytd_ca_withheld_minor"] == 650_000
    assert parsed["ytd_medicare_withheld_minor"] == 145_000
    assert parsed["ytd_ss_withheld_minor"] == 620_000
    assert parsed["ytd_ca_vpdi_withheld_minor"] == 120_000
