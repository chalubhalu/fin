"""v2.18.0 tests: Full UKG Print Preview YTD Pay Summary extraction, classification, Net RSU, and cross-account funding."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.pdf_parser import parse_paystub_pdf
from tests.conftest import init_and_get_csrf


def _build_synthetic_ukg_print_preview_pdf() -> bytes:
    """Build a 2-page synthetic UKG Print Preview PDF in pure Python (SEC-01: 100% synthetic data)."""
    page1_ops: list[str] = []
    page2_ops: list[str] = []

    def _draw_table(ops: list[str], x0: int, y_top: int, col_widths: list[int], row_h: int, rows: list[list[str]]) -> None:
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
            y_text = y_top - r_idx * row_h - 11
            for c_idx, cell in enumerate(row):
                esc = cell.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
                ops.append(f"BT /F1 7 Tf {cx + 3} {y_text} Td ({esc}) Tj ET")
                cx += col_widths[c_idx]

    page1_ops.append("BT /F1 9 Tf 30 765 Td (11/28/26, 10:09 PM   Google LLC - Pay Summary   Year: 2026) Tj ET")
    page1_ops.append("BT /F1 9 Tf 30 742 Td (Earnings) Tj ET")
    _draw_table(
        page1_ops,
        30,
        734,
        [120, 60, 80],
        16,
        [
            ["Type", "Hours", "Amount"],
            ["Regular Pay", "1,920.0000", "$220,000.00"],
            ["Annual Bonus", "", "$30,000.00"],
            ["Goog Stock Unit", "", "$120,000.00"],
            ["HSA ER Seed", "", "$1,000.00"],
            ["Total", "1,920.0000", "$371,000.00"],
        ],
    )

    page1_ops.append("BT /F1 9 Tf 30 612 Td (Deductions) Tj ET")
    _draw_table(
        page1_ops,
        30,
        604,
        [120, 85, 85],
        16,
        [
            ["Type", "Employee Amount", "Employer Amount"],
            ["401K Pretax", "$23,000.00", "$11,500.00"],
            ["401K After-Tax", "$15,000.00", "$0.00"],
            ["HSA Employee", "$3,300.00", "$0.00"],
            ["HSA ER Update", "$0.00", "$1,000.00"],
            ["Ltd Purpose FSA", "$2,500.00", "$0.00"],
            ["Class C Offset", "$72,000.00", "$0.00"],
        ],
    )

    page1_ops.append("BT /F1 9 Tf 30 462 Td (Taxes) Tj ET")
    _draw_table(
        page1_ops,
        30,
        454,
        [140, 85],
        16,
        [
            ["Type", "Amount"],
            ["Federal Income Tax", "$85,000.00"],
            ["CA State Income Tax", "$32,000.00"],
            ["Employee Medicare", "$5,380.00"],
            ["Social Security Employee", "$10,453.20"],
            ["CA Voluntary Plan", "$1,100.00"],
        ],
    )

    page2_ops.append("BT /F1 9 Tf 30 742 Td (Additional Information) Tj ET")
    _draw_table(
        page2_ops,
        30,
        734,
        [140, 85],
        16,
        [
            ["Type", "Amount"],
            ["Premium OT", "$0.00"],
            ["Qualified Tips", "$0.00"],
        ],
    )

    s1 = "\n".join(page1_ops).encode("latin-1")
    s2 = "\n".join(page2_ops).encode("latin-1")

    objs: list[bytes] = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [4 0 R 6 0 R] /Count 2 >> endobj\n",
        b"3 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        b"4 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >> endobj\n",
        f"5 0 obj << /Length {len(s1)} >> stream\n".encode("latin-1") + s1 + b"\nendstream endobj\n",
        b"6 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 7 0 R /Resources << /Font << /F1 3 0 R >> >> >> endobj\n",
        f"7 0 obj << /Length {len(s2)} >> stream\n".encode("latin-1") + s2 + b"\nendstream endobj\n",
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


def test_ukg_print_preview_pdf_parser_extraction() -> None:
    from app.services.pdf_parser import _normalize_cell_label

    assert _normalize_cell_label("401K After\u2010Tax") == "401K After-Tax"
    assert _normalize_cell_label("401K After\u2014Tax") == "401K After-Tax"
    assert _normalize_cell_label("401K After\u2212Tax") == "401K After-Tax"
    assert _normalize_cell_label("401K After\ufffdTax") == "401K After-Tax"
    pdf_bytes = _build_synthetic_ukg_print_preview_pdf()
    parsed = parse_paystub_pdf(pdf_bytes)

    assert parsed["pay_date"] == "2026-11-28"
    assert parsed["tax_year"] == 2026
    assert parsed["total_hours_decimal"] == "1920.0000"
    assert parsed["pay_periods_per_year"] == 26
    assert parsed["periods_elapsed"] == 24
    assert parsed["is_full_year_summary"] is False

    assert parsed["ytd_regular_minor"] == 22_000_000
    assert parsed["ytd_bonus_minor"] == 3_000_000
    assert parsed["ytd_rsu_minor"] == 12_000_000
    assert parsed["ytd_hsa_er_seed_minor"] == 100_000
    assert parsed["ytd_gross_minor"] == 37_100_000

    assert parsed["ytd_pretax_401k_minor"] == 2_300_000
    assert parsed["ytd_employer_401k_match_minor"] == 1_150_000
    assert parsed["ytd_aftertax_401k_minor"] == 1_500_000
    # HSA ER Update must NOT double-count into ytd_pretax_hsa_minor
    assert parsed["ytd_pretax_hsa_minor"] == 330_000
    assert parsed["ytd_pretax_health_fsa_minor"] == 250_000
    assert parsed["ytd_rsu_offset_minor"] == 7_200_000

    assert parsed["ytd_fed_withheld_minor"] == 8_500_000
    assert parsed["ytd_ca_withheld_minor"] == 3_200_000
    assert parsed["ytd_medicare_withheld_minor"] == 538_000
    assert parsed["ytd_ss_withheld_minor"] == 1_045_320
    assert parsed["ytd_ca_vpdi_withheld_minor"] == 110_000


def test_ukg_print_preview_upload_classifies_and_maps_cross_account_funding(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # Create synthetic destination accounts
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Google 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "investment",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 1_200_000,
                "visibility": "household",
            },
        ).json()["id"]
        rsu_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab RSU Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 8_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        fsa_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "Limited Purpose FSA",
                "account_class": "depository",
                "account_subtype": "fsa",
                "is_liability": False,
                "current_balance_minor": 250_000,
                "visibility": "household",
            },
        ).json()["id"]

        from app.services.rag_service import classify_document_category

        assert classify_document_category("nov_pay_summary.pdf", "Google LLC - Pay Summary\nGoog Stock Unit\n401K Pretax") == "paystubs_w2"

        pdf_bytes = _build_synthetic_ukg_print_preview_pdf()
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"title": "2026 Nov Pay Summary", "category": "paystubs_w2", "visibility": "household"},
            files={"file": ("nov_pay_summary.pdf", pdf_bytes, "application/pdf")},
        )
        assert up.status_code in (200, 201), up.text
        doc = up.json()
        assert doc["category"] == "paystubs_w2"

        ytd = c.get("/api/v1/cashflow/ytd-model-suggestions?scope=household").json()
        assert ytd["sources"][0]["elapsed_months"] == 11

        # Verify tax_summary & effective_tax_bps
        # Total tax = 8500000 + 3200000 + 538000 + 1045320 + 110000 = 13,393,320; gross = 37,100,000 -> 3610 bps
        assert ytd["tax_summary"]["total_tax_minor"] == 13_393_320
        assert ytd["tax_summary"]["effective_tax_bps"] == 3610

        inc_by_kind = {i["kind"]: i for i in ytd["income_items"]}
        # Residual non-RSU tax = (13,393,320 - 4,800,000) / (37,100,000 - 12,000,000) = 8,593,320 / 25,100,000 -> 3424 bps
        assert inc_by_kind["salary"]["effective_tax_bps"] == 3424
        assert inc_by_kind["bonus"]["effective_tax_bps"] == 3424
        # RSU tax = 1 - (7,200,000 / 12,000,000) = 40% -> 4000 bps
        assert inc_by_kind["rsu"]["effective_tax_bps"] == 4000
        assert inc_by_kind["rsu"]["ytd_total_minor"] == 12_000_000
        # Tax conservation: non_rsu_tax + rsu_tax == total_tax_minor
        assert 8_593_320 + (12_000_000 - 7_200_000) == ytd["tax_summary"]["total_tax_minor"]

        # Verify contribution items use Net RSU and map to exact target accounts
        def _contrib(substr: str) -> dict:
            matches = [x for x in ytd["contribution_items"] if substr in x["label"]]
            assert len(matches) == 1, f"Expected 1 match for {substr}, got {[x['label'] for x in ytd['contribution_items']]}"
            return matches[0]

        rsu_c = _contrib("RSU / GSU Net Shares")
        assert rsu_c["ytd_total_minor"] == 7_200_000
        assert rsu_c["target_account_id"] == rsu_id
        assert rsu_c["target_account_name"] == "Schwab RSU Brokerage"

        k401_c = _contrib("401(k) Pre-Tax")
        assert k401_c["target_account_id"] == k401_id
        assert k401_c["target_account_name"] == "Google 401(k)"

        k401_at = _contrib("401(k) After-Tax")
        assert k401_at["target_account_id"] == k401_id

        k401_m = _contrib("401(k) Employer Match")
        assert k401_m["target_account_id"] == k401_id

        hsa_ee = _contrib("HSA Employee")
        assert hsa_ee["ytd_total_minor"] == 330_000
        assert hsa_ee["target_account_id"] == hsa_id
        assert hsa_ee["target_account_name"] == "HealthEquity HSA"

        hsa_er = _contrib("HSA Employer Seed")
        assert hsa_er["ytd_total_minor"] == 100_000
        assert hsa_er["target_account_id"] == hsa_id

        fsa_c = _contrib("Limited Purpose FSA")
        assert fsa_c["ytd_total_minor"] == 250_000
        assert fsa_c["target_account_id"] == fsa_id
        assert fsa_c["target_account_name"] == "Limited Purpose FSA"


def test_single_cell_chrome_print_preview_ukg_tables() -> None:
    """Single-cell borderless-column Chrome Print Preview tables parse to the exact cent and sum 4-decimal hours."""
    from app.services.pdf_parser import _parse_ukg_tables

    tables = [
        [
            ["Regular Pay 1,904.0000 $210,000.00"],
            ["Leave With Pay 16.0000 $2,000.00"],
            ["Annual Bonus $25,000.00"],
            ["Goog Stock 0.0000 $180,000.00 Unit"],
            ["HSA ER Seed $1,000.00"],
        ],
        [
            ["401K Pretax $23,000.00 $11,500.00"],
            ["401K After- $15,000.00 $0.00 Tax"],
            ["HSA $4,300.00 $0.00 Employee"],
            ["HSA ER Update $0.00 $1,000.00"],
            ["Ltd Purpose FSA $2,500.00 $0.00"],
            ["Class C $108,000.00 $0.00 Offset"],
        ],
        [
            ["Federal $80,000.00 Income Tax"],
            ["CA State Income Tax $30,000.00"],
            ["Employee Medicare $5,000.00"],
            ["Social Security Employee $10,453.20"],
            ["CA $1,100.00 Voluntary Plan EE"],
        ],
        [
            ["Premium OT $0.00"],
            ["Qualified Tips $0.00"],
        ],
    ]
    parsed = _parse_ukg_tables(tables)
    assert parsed is not None
    assert parsed["total_hours_decimal"] == "1920.0000"
    assert parsed["ytd_regular_minor"] == 21_200_000
    assert parsed["ytd_bonus_minor"] == 2_500_000
    assert parsed["ytd_rsu_minor"] == 18_000_000
    assert parsed["ytd_hsa_er_seed_minor"] == 100_000
    assert parsed["ytd_gross_minor"] == 41_800_000

    assert parsed["ytd_pretax_401k_minor"] == 2_300_000
    assert parsed["ytd_employer_401k_match_minor"] == 1_150_000
    assert parsed["ytd_aftertax_401k_minor"] == 1_500_000
    assert parsed["ytd_pretax_hsa_minor"] == 430_000
    assert parsed["ytd_pretax_health_fsa_minor"] == 250_000
    assert parsed["ytd_rsu_offset_minor"] == 10_800_000

    assert parsed["ytd_fed_withheld_minor"] == 8_000_000
    assert parsed["ytd_ca_withheld_minor"] == 3_000_000
    assert parsed["ytd_medicare_withheld_minor"] == 500_000
    assert parsed["ytd_ss_withheld_minor"] == 1_045_320
    assert parsed["ytd_ca_vpdi_withheld_minor"] == 110_000


def test_cashflow_model_529_excluded_from_expenses_and_routed_to_investments(tmp_path: Path) -> None:
    """529 recurring/bank outflows (UTAH ED SAV / my529) stay out of Expenses and route to Investment Flows, while tuition stays an expense."""
    from datetime import date
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.db.models import Category, PlaidRecurringStream, Transaction, User

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        my529_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 College Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            edu_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Education & 529"))
            if edu_cat is None:
                edu_cat = Category(household_id=hh, name="Education & 529", group_type="expense")
                db.add(edu_cat)
                db.flush()

            db.add(
                PlaidRecurringStream(
                    household_id=hh,
                    account_id=chk_id,
                    plaid_stream_id="stream_utah_529",
                    direction="outflow",
                    merchant_name="UTAH ED SAV",
                    description="ACH Debit UTAH ED SAV my529",
                    category_name="Education & 529",
                    frequency="monthly",
                    average_amount_minor=50_000,
                    last_amount_minor=50_000,
                    is_active=True,
                    status="mature",
                )
            )
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_529_m1",
                        posted_date=date(2026, 10, 5),
                        amount_minor=-50_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="UTAH ED SAV",
                        merchant_normalized="UTAH ED SAV",
                        description_raw="ACH Debit UTAH ED SAV",
                        category_id=edu_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_529_m2",
                        posted_date=date(2026, 11, 5),
                        amount_minor=-50_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="UTAH ED SAV",
                        merchant_normalized="UTAH ED SAV",
                        description_raw="ACH Debit UTAH ED SAV",
                        category_id=edu_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_tuition_m1",
                        posted_date=date(2026, 10, 10),
                        amount_minor=-120_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Preschool Tuition",
                        merchant_normalized="Preschool Tuition",
                        description_raw="Preschool Tuition",
                        category_id=edu_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="fp_tuition_m2",
                        posted_date=date(2026, 11, 10),
                        amount_minor=-120_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Preschool Tuition",
                        merchant_normalized="Preschool Tuition",
                        description_raw="Preschool Tuition",
                        category_id=edu_cat.id,
                    ),
                ]
            )
            db.commit()

        rec = c.get("/api/v1/cashflow/recurring?scope=household").json()
        assert all("UTAH ED SAV" not in (o.get("merchant_name") or "") for o in rec["outflows"])
        assert any("UTAH ED SAV" in (o.get("merchant_name") or "") for o in rec.get("investment_outflows", []))

        act = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=6").json()
        inv_targets = {f["target_account_id"]: f["monthly_amount_minor"] for f in act.get("inferred_investment_flows", [])}
        assert inv_targets.get(my529_id) == 50_000
        assert all("UTAH ED SAV" not in rc.get("name", "") for rc in act.get("recurring_candidates", []))
        assert any("Preschool Tuition" in rc.get("name", "") for rc in act.get("recurring_candidates", []))
        cat_map = {cat["name"]: cat["typical_minor"] for cat in act.get("categories", [])}
        assert cat_map.get("Education & 529") == 120_000
