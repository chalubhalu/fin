"""Independent QA tests for v0.13.0: Google UKG Spatial PDF Parser, Component-Aware Tax Annualization, Editable Milestones & Historical Wealth Growth."""

from __future__ import annotations

from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _build_3col_ukg_pdf() -> bytes:
    """Build a 100% synthetic Google UKG-style 3-column PDF with explicit vector table grids for pdfplumber."""
    cmds: list[str] = ["0.5 w"]

    def draw_table(x_cols: list[float], y_rows: list[float], cells: list[list[str]]) -> None:
        # Draw horizontal & vertical grid lines
        for y in y_rows:
            cmds.append(f"{x_cols[0]} {y} m {x_cols[-1]} {y} l S")
        for x in x_cols:
            cmds.append(f"{x} {y_rows[0]} m {x} {y_rows[-1]} l S")
        # Place text inside each cell (supports \n wrapped lines)
        for r_idx, row in enumerate(cells):
            y_top = y_rows[r_idx]
            for c_idx, text in enumerate(row):
                if not text:
                    continue
                x = x_cols[c_idx] + 3
                for l_idx, line in enumerate(text.split("\n")):
                    y_txt = y_top - 10 - (l_idx * 9)
                    esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                    cmds.append(f"BT /F1 7 Tf {x} {y_txt} Td ({esc}) Tj ET")

    # Header
    cmds.append("BT /F1 10 Tf 30 765 Td (Company Google LLC   Year 2026   Pay Summary) Tj ET")

    # Table 1: Earnings (left: x=25..205)
    e_cols = [25, 105, 145, 205]
    e_rows = [740, 720, 700, 680, 656, 636, 616, 596, 576]
    e_cells = [
        ["Earnings", "Hours", "Amount"],
        ["Regular Pay", "2080.00", "200,000.00"],
        ["Annual Bonus", "", "30,000.00"],
        ["Goog Stock\nUnit", "", "40,000.00"],
        ["HSA ER Seed", "", "1,000.00"],
        ["Backup Care", "", "500.00"],
        ["InternetStipend", "", "1,200.00"],
        ["Total", "2080.00", "272,700.00"],
    ]
    draw_table(e_cols, e_rows, e_cells)

    # Table 2: Deductions (middle: x=215..415)
    d_cols = [215, 295, 355, 415]
    d_rows = [740, 720, 700, 676, 652, 628, 604, 580, 556]
    d_cells = [
        ["Deductions", "Employee", "Employer"],
        ["401K Pretax", "24,500.00", "12,250.00"],
        ["401K After-\nTax", "20,000.00", ""],
        ["HSA\nEmployee", "7,750.00", ""],
        ["Medical", "2,400.00", "14,000.00"],
        ["Ltd Purpose\nFSA", "1,200.00", ""],
        ["Class C Offset", "40,000.00", ""],
        ["Total", "95,850.00", "26,250.00"],
    ]
    draw_table(d_cols, d_rows, d_cells)

    # Table 3: Taxes (right: x=425..585)
    t_cols = [425, 520, 585]
    t_rows = [740, 720, 696, 672, 652, 632, 608, 588]
    t_cells = [
        ["Taxes", "Amount"],
        ["Federal\nIncome Tax", "52,000.00"],
        ["CA State\nIncome Tax", "22,000.00"],
        ["Employee Medicare", "4,100.00"],
        ["Social Security Employee Tax", "11,439.00"],
        ["CA Voluntary\nPlan EE", "1,800.00"],
        ["Total", "91,339.00"],
    ]
    draw_table(t_cols, t_rows, t_cells)

    stream_bytes = "\n".join(cmds).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(buf)


def _init_v013_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v013", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "UKG & Wealth Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v013_ukg_3col_pdf_parser_and_itemized_categories(tmp_path: Path) -> None:
    """Verify spatial 3-column Google UKG PDF extracts wrapped labels, EE/ER deductions, FICA & CA VPDI."""
    client, _uid, csrf = _init_v013_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    ukg_pdf = _build_3col_ukg_pdf()
    prev = client.post(
        "/api/v1/tax/paystubs/preview",
        headers=h,
        files={"file": ("google_ukg_2026.pdf", ukg_pdf, "application/pdf")},
    )
    assert prev.status_code == 200, prev.text
    data = prev.json()
    assert data["is_full_year_summary"] is True
    assert data["annualization_mode"] == "ytd_as_is"
    assert data["ytd_regular_minor"] == 20_000_000
    assert data["ytd_bonus_minor"] == 3_000_000
    assert data["ytd_rsu_minor"] == 4_000_000
    assert data["ytd_hsa_er_seed_minor"] == 100_000
    assert data["ytd_employer_401k_match_minor"] == 1_225_000
    assert data["ytd_aftertax_401k_minor"] == 2_000_000
    assert data["ytd_pretax_hsa_minor"] == 775_000
    assert data["ytd_pretax_health_fsa_minor"] == 360_000  # Medical 2400 + Ltd Purpose FSA 1200
    assert data["ytd_rsu_offset_minor"] == 4_000_000
    assert data["ytd_fed_withheld_minor"] == 5_200_000
    assert data["ytd_ca_withheld_minor"] == 2_200_000
    assert data["ytd_medicare_withheld_minor"] == 410_000
    assert data["ytd_ss_withheld_minor"] == 1_143_900
    assert data["ytd_ca_vpdi_withheld_minor"] == 180_000
    assert len(data["breakdown"]["earnings_items"]) >= 5
    assert len(data["breakdown"]["deduction_items"]) >= 5
    assert len(data["breakdown"]["tax_items"]) >= 5


def test_v013_component_aware_annualization_and_2026_caps(tmp_path: Path) -> None:
    """Verify mid-year (13/26) paystub scales Regular Pay 2x, keeps Bonus/RSU 1x, and clamps 2026 IRS caps."""
    client, uid, csrf = _init_v013_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Ingest a partial-year (13/26) paystub with itemized breakdown JSON via form/json
    ing = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        json={
            "user_id": uid,
            "employer_name": "Google LLC",
            "pay_date": "2026-07-01",
            "pay_periods_per_year": 26,
            "periods_elapsed": 13,
            "is_full_year_summary": False,
            "ytd_gross_minor": 17_000_000,  # $100k reg + $30k bonus + $40k RSU
            "ytd_regular_minor": 10_000_000,
            "ytd_bonus_minor": 3_000_000,
            "ytd_rsu_minor": 4_000_000,
            "ytd_pretax_401k_minor": 2_450_000,  # Already at $24,500 2026 cap!
            "ytd_pretax_hsa_minor": 875_000,  # Already at $8,750 2026 family cap!
            "ytd_pretax_health_fsa_minor": 120_000,  # $1,200 mid-year -> $2,400 annualized
            "ytd_fed_withheld_minor": 3_000_000,
            "ytd_ca_withheld_minor": 1_200_000,
            "ytd_ss_withheld_minor": 1_143_900,  # Already at $11,439 OASDI cap!
            "ytd_medicare_withheld_minor": 246_500,
        },
    )
    assert ing.status_code == 201, ing.text

    est = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    # Regular $100k * 2 = $200k + $30k bonus (1x) + $40k RSU (1x) = $270,000 ($27,000,000 minor)
    assert est["annualized_gross_minor"] == 27_000_000
    # OASDI must be clamped at $11,439.00 (1,143,900 minor), NOT doubled to $22,878
    assert est["ss_liability_minor"] == 1_143_900


def test_v013_editable_milestones_and_historical_wealth(tmp_path: Path) -> None:
    """Verify PATCH /projections/milestones/{id} and historical wealth snapshots + CAGR/YoY."""
    client, _uid, csrf = _init_v013_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # 1. Create and edit milestone
    ms = client.post(
        "/api/v1/projections/milestones",
        headers=h,
        json={
            "title": "Home Down Payment",
            "category": "home",
            "target_year": 2030,
            "target_amount_minor": 30_000_000,
            "impact_minor": 0,
        },
    )
    assert ms.status_code == 201, ms.text
    ms_id = ms.json()["id"]

    upd = client.patch(
        f"/api/v1/projections/milestones/{ms_id}",
        headers=h,
        json={"title": "SF Home Purchase", "target_year": 2031, "target_amount_minor": 40_000_000},
    )
    assert upd.status_code == 200, upd.text
    assert upd.json()["title"] == "SF Home Purchase"
    assert upd.json()["target_year"] == 2031
    assert upd.json()["target_amount_minor"] == 40_000_000

    # 2. Historical wealth snapshots + CAGR & YoY growth
    snaps = [
        ("2023-12-31", 10_000_000, 0, "2023 Year End"),
        ("2024-12-31", 15_000_000, 0, "2024 Year End"),
        ("2025-12-31", 22_500_000, 0, "2025 Year End"),
    ]
    created_ids = []
    for dt, assets, liab, note in snaps:
        r = client.post(
            "/api/v1/net-worth/snapshots",
            headers=h,
            json={"snapshot_date": dt, "assets_minor": assets, "liabilities_minor": liab, "note": note},
        )
        assert r.status_code == 201, r.text
        created_ids.append(r.json()["id"])

    hist = client.get("/api/v1/net-worth/history?scope=household&range=5Y").json()
    assert hist["cagr_bps"] is not None and hist["cagr_bps"] > 0
    assert len(hist["yoy_growth"]) >= 2
    assert len(hist["custom_snapshots"]) == 3

    # Delete one custom snapshot
    assert client.delete(f"/api/v1/net-worth/snapshots/{created_ids[0]}", headers=h).status_code == 200
    hist2 = client.get("/api/v1/net-worth/history?scope=household&range=5Y").json()
    assert len(hist2["custom_snapshots"]) == 2
