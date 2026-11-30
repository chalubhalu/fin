"""v0.13.0 tests: Synthetic Google UKG spatial multi-column paystub PDF, FICA/Sec125 tax math, editable milestones, and historical wealth growth."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_synthetic_ukg_pdf() -> bytes:
    """Build a 100% synthetic single-page PDF with 3 bordered tables (Earnings, Deductions, Taxes) for pdfplumber."""
    ops: list[str] = []

    def _draw_table(x0: int, y_top: int, col_widths: list[int], row_h: int, rows: list[list[str]]) -> None:
        total_w = sum(col_widths)
        total_h = row_h * len(rows)
        # Grid lines
        for r_idx in range(len(rows) + 1):
            y = y_top - r_idx * row_h
            ops.append(f"{x0} {y} m {x0 + total_w} {y} l S")
        cx = x0
        for w in col_widths:
            ops.append(f"{cx} {y_top} m {cx} {y_top - total_h} l S")
            cx += w
        ops.append(f"{cx} {y_top} m {cx} {y_top - total_h} l S")

        # Cell text
        for r_idx, row in enumerate(rows):
            cx = x0
            y_text = y_top - r_idx * row_h - 11
            for c_idx, cell in enumerate(row):
                esc = cell.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"BT /F1 7 Tf {cx + 3} {y_text} Td ({esc}) Tj ET")
                cx += col_widths[c_idx]

    ops.append("BT /F1 10 Tf 30 760 Td (Company: Google LLC   YTD Pay Summary   Year: 2026) Tj ET")

    # Side-by-side Earnings & Deductions tables + Taxes below
    _draw_table(
        30,
        730,
        [110, 50, 70],
        16,
        [
            ["Earnings", "Hours", "YTD"],
            ["Regular Pay", "2,080.00", "200,000.00"],
            ["Annual Bonus", "", "40,000.00"],
            ["Goog Stock Unit", "", "60,000.00"],
            ["HSA ER Seed", "", "1,000.00"],
            ["Group Term Life", "", "500.00"],
            ["Total", "2,080.00", "301,500.00"],
        ],
    )
    _draw_table(
        280,
        730,
        [120, 70, 70],
        16,
        [
            ["Deductions", "Employee", "Employer"],
            ["401K Pretax", "23,500.00", "11,750.00"],
            ["401K After-Tax", "15,000.00", "0.00"],
            ["HSA Employee", "3,300.00", "0.00"],
            ["Medical", "2,400.00", "12,000.00"],
            ["Class C Offset", "60,000.00", "0.00"],
        ],
    )
    _draw_table(
        30,
        560,
        [150, 80],
        16,
        [
            ["Taxes", "YTD"],
            ["Federal Income Tax", "52,000.00"],
            ["CA State Income Tax", "24,000.00"],
            ["Employee Medicare", "4,350.00"],
            ["Social Security Employee Tax", "10,918.20"],
            ["CA Voluntary Plan EE", "1,400.00"],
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


def test_ukg_spatial_paystub_preview_ingest_and_tax_estimate(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "ukg_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        ukg_pdf = _build_synthetic_ukg_pdf()

        prev = c.post(
            "/api/v1/tax/paystubs/preview",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("ukg_summary.pdf", ukg_pdf, "application/pdf")},
        )
        assert prev.status_code == 200
        p = prev.json()
        assert p["is_full_year_summary"] is True
        assert p["annualization_mode"] == "ytd_as_is"
        assert p["ytd_gross_minor"] == 30_150_000
        assert p["ytd_regular_minor"] == 20_000_000
        assert p["ytd_bonus_minor"] == 4_000_000
        assert p["ytd_rsu_minor"] == 6_000_000
        assert p["ytd_hsa_er_seed_minor"] == 100_000
        assert p["ytd_pretax_401k_minor"] == 2_350_000
        assert p["ytd_employer_401k_match_minor"] == 1_175_000
        assert p["ytd_aftertax_401k_minor"] == 1_500_000
        assert p["ytd_pretax_hsa_minor"] == 330_000
        assert p["ytd_pretax_health_fsa_minor"] == 240_000
        assert p["ytd_rsu_offset_minor"] == 6_000_000
        assert p["ytd_fed_withheld_minor"] == 5_200_000
        assert p["ytd_ca_withheld_minor"] == 2_400_000
        assert p["ytd_medicare_withheld_minor"] == 435_000
        assert p["ytd_ss_withheld_minor"] == 1_091_820
        assert p["ytd_ca_vpdi_withheld_minor"] == 140_000
        assert len(p["breakdown"]["earnings_items"]) == 5
        assert len(p["breakdown"]["deduction_items"]) == 5
        assert len(p["breakdown"]["tax_items"]) == 5

        ing = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("ukg_summary.pdf", ukg_pdf, "application/pdf")},
        )
        assert ing.status_code == 201

        est = c.get("/api/v1/tax/estimate?tax_year=2026").json()
        assert est["annualized_gross_minor"] == 30_150_000
        assert est["pretax_health_fsa_minor"] == 240_000
        assert est["employer_401k_match_minor"] == 1_175_000
        assert est["aftertax_401k_minor"] == 1_500_000
        assert est["fica_total_withheld_minor"] == 1_526_820
        assert est["ca_vpdi_withheld_minor"] == 140_000
        assert est["additional_medicare_minor"] > 0


def test_editable_milestone_patch_and_historical_wealth_growth(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "wealth_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Create & edit milestone
        m = c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Old Title", "target_year": 2035, "category": "home", "target_amount_minor": 50_000_000},
        ).json()["milestone"]

        patched = c.patch(
            f"/api/v1/projections/milestones/{m['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Dream Home", "target_year": 2038, "target_amount_minor": 75_000_000},
        )
        assert patched.status_code == 200
        assert patched.json()["title"] == "Dream Home"
        assert patched.json()["target_year"] == 2038
        assert patched.json()["target_amount_minor"] == 75_000_000

        # Current account ($400k) + historical backfill snapshots (2023: $100k, 2024: $200k, 2025: $300k)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Brokerage",
                "institution_id": "schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 40_000_000,
            },
        )

        for dt_str, assets, note in [
            ("2023-12-31", 10_000_000, "2023 Year End"),
            ("2024-12-31", 20_000_000, "2024 Year End"),
            ("2025-12-31", 30_000_000, "2025 Year End"),
        ]:
            s_res = c.post(
                "/api/v1/net-worth/snapshots",
                headers={"X-CSRF-Token": csrf},
                json={"snapshot_date": dt_str, "assets_minor": assets, "liabilities_minor": 0, "note": note},
            )
            assert s_res.status_code == 201

        hist = c.get("/api/v1/net-worth/history?scope=household&range=5Y")
        assert hist.status_code == 200
        hdata = hist.json()
        assert hdata["cagr_bps"] is not None and hdata["cagr_bps"] > 0
        assert len(hdata["custom_snapshots"]) == 3
        assert len(hdata["yoy_growth"]) >= 3
        assert hdata["points"][0]["net_worth_minor"] == 10_000_000
        assert hdata["points"][-1]["net_worth_minor"] == 40_000_000

        del_id = hdata["custom_snapshots"][0]["id"]
        d_res = c.delete(f"/api/v1/net-worth/snapshots/{del_id}", headers={"X-CSRF-Token": csrf})
        assert d_res.status_code == 200


def test_component_aware_annualization_and_2026_irs_caps(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "cap_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        me = c.get("/api/v1/auth/me").json()["user"]

        # Mid-year paystub (13 of 26 biweekly periods):
        # Regular Pay $100,000 -> scales 2x to $200,000
        # Annual Bonus $40,000 + RSU $60,000 -> stays 1x ($100,000) => Total gross = $300,000
        # Pre-tax 401k already at $20,000 -> 2x would be $40,000, clamped at 2026 cap $24,500
        # HSA Employee $6,000 + ER Seed $1,000 -> 2x would exceed $8,750 MFJ cap, clamped at $7,750 EE ($8,750 total)
        # OASDI YTD $11,439 -> already at 2026 cap $11,439, stays $11,439
        res = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            json={
                "partner_user_id": me["id"],
                "tax_year": 2026,
                "source_type": "manual",
                "pay_date": "2026-07-01",
                "pay_periods_per_year": 26,
                "periods_elapsed": 13,
                "is_full_year_summary": False,
                "ytd_gross_minor": 20_000_000,
                "ytd_regular_minor": 10_000_000,
                "ytd_bonus_minor": 4_000_000,
                "ytd_rsu_minor": 6_000_000,
                "ytd_hsa_er_seed_minor": 100_000,
                "ytd_pretax_401k_minor": 2_000_000,
                "ytd_pretax_hsa_minor": 600_000,
                "ytd_ss_withheld_minor": 1_143_900,
                "ytd_fed_withheld_minor": 2_500_000,
                "ytd_ca_withheld_minor": 1_200_000,
            },
        )
        assert res.status_code == 201
        est = c.get("/api/v1/tax/estimate?tax_year=2026").json()
        # $200k regular + $40k bonus + $60k RSU + $1k HSA ER seed = $301,000
        assert est["annualized_gross_minor"] == 30_100_000
        # Fed pretax = $24,500 (401k cap) + $7,750 (HSA EE cap = $8,750 - $1,000 ER seed) = $32,250
        assert est["pretax_deductions_minor"] == 3_225_000
        # OASDI withheld clamped at $11,439.00
        assert est["fica_total_withheld_minor"] == 1_143_900

