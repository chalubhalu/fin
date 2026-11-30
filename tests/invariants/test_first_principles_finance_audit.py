"""First-principles end-to-end Finance System Audit invariants & systemic regression tests (v2.24.0, SEC-01 synthetic)."""

from __future__ import annotations

import io
import zipfile
from datetime import date, timedelta
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.db.models import (  # noqa: E402
    Account,
    BalanceSnapshot,
    Category,
    Holding,
    PaystubSnapshot,
    PlaidRecurringStream,
    Security,
    Transaction,
    User,
)
from app.db.repository import ViewerContext  # noqa: E402
from app.main import create_app  # noqa: E402
from app.services.budget_service import get_flex_budget  # noqa: E402
from app.services.finance_audit_service import run_first_principles_audit  # noqa: E402
from app.services.market_data import refresh_portfolio_quotes  # noqa: E402
from app.services.portfolio_math import (  # noqa: E402
    _classify_portfolio_account_type,
    compute_cashflow_summary,
    compute_net_worth_date_breakdown,
    compute_net_worth_history,
    compute_net_worth_summary,
    compute_net_worth_timeseries,
    compute_realtime_net_worth,
)
from app.services.tax_service import compute_tax_estimate  # noqa: E402
from app.services.statement_scanner import detect_institution  # noqa: E402
from tests.conftest import init_and_get_csrf  # noqa: E402

ORIGIN = "http://127.0.0.1:8420"


def _build_synthetic_healthequity_xlsx() -> bytes:
    """Build a 100% synthetic HealthEquity InvestmentReport_All.xlsx with 2 preamble rows."""
    rows = [
        ["HealthEquity Investment Holdings Report", "", "", "", ""],
        ["As of 2026-11-20", "", "", "", ""],
        ["Fund Name", "Ticker", "Shares", "Price", "Balance"],
        ["Vanguard Institutional Index", "VOO", "10.0000", "500.00", "5000.00"],
    ]
    strings: list[str] = []
    str_idx: dict[str, int] = {}
    for row in rows:
        for cell in row:
            if cell and cell not in str_idx:
                str_idx[cell] = len(strings)
                strings.append(cell)

    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
        + "".join(f"<si><t>{s}</t></si>" for s in strings)
        + "</sst>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cellXfs count="1"><xf numFmtId="0"/></cellXfs></styleSheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Holdings" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    row_xml: list[str] = []
    for r_i, row in enumerate(rows, start=1):
        cells_xml: list[str] = []
        for c_i, val in enumerate(row):
            if not val:
                continue
            col = chr(ord("A") + c_i)
            cells_xml.append(f'<c r="{col}{r_i}" t="s"><v>{str_idx[val]}</v></c>')
        row_xml.append(f'<row r="{r_i}">{"".join(cells_xml)}</row>')
    sheet1_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f"<sheetData>{''.join(row_xml)}</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)
    return buf.getvalue()


def _build_synthetic_pdf(lines: list[str]) -> bytes:
    """Build a minimal valid single-page PDF containing synthetic text lines."""
    stream_cmds = ["BT", "/F1 10 Tf", "36 740 Td"]
    for idx, ln in enumerate(lines):
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx > 0:
            stream_cmds.append("0 -14 Td")
        stream_cmds.append(f"({esc}) Tj")
    stream_cmds.append("ET")
    stream = "\n".join(stream_cmds).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1") + stream + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(out)


def test_end_to_end_synthetic_vault_passes_all_12_first_principles_checks(tmp_path: Path) -> None:
    """Full multi-account synthetic vault passes all 12 first-principles checks after uploads, syncs, quote refreshes, and model overrides."""
    today = date.today()
    target_month = today.strftime("%Y-%m")
    app = create_app(Settings(data_dir=tmp_path / "inv_v224_e2e", secure_cookies=False))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        # 1. Multi-account setup: Checking, HYSA, Credit Card, Mortgage, Real Estate, Brokerage, 401(k), HSA, my529
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 3_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        hysa_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "ally",
                "name": "Ally High-Yield Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 6_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        cc_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 180_000,
                "visibility": "household",
            },
        ).json()["id"]
        loan_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "custom",
                "name": "Synthetic Mortgage",
                "account_class": "loan",
                "account_subtype": "mortgage",
                "is_liability": True,
                "current_balance_minor": 45_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        home_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "custom",
                "name": "Primary Residence",
                "account_class": "real_asset",
                "account_subtype": "real_estate",
                "is_liability": False,
                "current_balance_minor": 75_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 30_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "depository",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]
        edu_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # 2. Upload HealthEquity XLSX holdings to HSA
        xlsx_bytes = _build_synthetic_healthequity_xlsx()
        up_hsa = c.post(
            "/api/v1/documents/upload",
            headers=h,
            data={
                "category": "portfolio_statements",
                "title": "HealthEquity HSA Report",
                "document_date": today.isoformat(),
                "linked_account_id": hsa_id,
            },
            files={"file": ("InvestmentReport_All.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert up_hsa.status_code == 201, up_hsa.text

        # 3. Upload Brokerage positions CSV
        brok_csv = (
            "Symbol,Description,Quantity,Price,Market Value,Cost Basis\n"
            "VTI,Vanguard Total Stock Market ETF,600,250.00,150000.00,120000.00\n"
            "VXUS,Vanguard Total International Stock ETF,1000,50.00,50000.00,45000.00\n"
        ).encode("utf-8")
        up_brok = c.post(
            "/api/v1/documents/upload",
            headers=h,
            data={
                "category": "portfolio_statements",
                "title": "Schwab Positions",
                "document_date": today.isoformat(),
                "linked_account_id": brok_id,
            },
            files={"file": ("schwab_positions.csv", brok_csv, "text/csv")},
        )
        assert up_brok.status_code == 201, up_brok.text

        # 4. Upload 401(k) positions CSV + my529 PDF statement
        k401_csv = (
            "Symbol,Description,Quantity,Price,Market Value,Cost Basis\n"
            "BND,Vanguard Total Bond Market ETF,1000,75.00,75000.00,72000.00\n"
            "VTI,Vanguard Total Stock Market ETF,900,250.00,225000.00,180000.00\n"
        ).encode("utf-8")
        up_401k = c.post(
            "/api/v1/documents/upload",
            headers=h,
            data={
                "category": "portfolio_statements",
                "title": "Vanguard 401k Positions",
                "document_date": today.isoformat(),
                "linked_account_id": k401_id,
            },
            files={"file": ("vanguard_401k.csv", k401_csv, "text/csv")},
        )
        assert up_401k.status_code == 201, up_401k.text

        m529_pdf = _build_synthetic_pdf(
            [
                "my529 Utah Educational Savings Plan Statement",
                f"Period Ending: {today.isoformat()}",
                "Account Number: ...5290",
                "Ending Balance: $20,000.00",
                "Total US Stock Index Option 100.0000 $200.00 $20,000.00",
            ]
        )
        up_529 = c.post(
            "/api/v1/documents/upload",
            headers=h,
            data={
                "category": "portfolio_statements",
                "title": "my529 Statement",
                "document_date": today.isoformat(),
                "linked_account_id": edu_id,
            },
            files={"file": ("my529_statement.pdf", m529_pdf, "application/pdf")},
        )
        assert up_529.status_code == 201, up_529.text

        # 5. Add partner (age 61 -> SECURE 2.0 super catch-up), paystubs, Plaid sync transactions & recurring streams
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            alex.birth_year = today.year - 36
            alex.display_name = "Alex Rivera"
            hh = alex.household_id

            jordan = User(
                household_id=hh,
                email="jordan@example.com",
                display_name="Jordan Rivera",
                role="partner",
                birth_year=today.year - 61,
                password_hash=alex.password_hash,
            )
            db.add(jordan)
            db.flush()

            db.add_all(
                [
                    PaystubSnapshot(
                        household_id=hh,
                        partner_user_id=alex.id,
                        employer_name="Synthetic Tech Corp",
                        pay_date=today,
                        tax_year=today.year,
                        pay_periods_per_year=24,
                        periods_elapsed=22,
                        ytd_gross_minor=24_000_000,
                        ytd_regular_minor=18_000_000,
                        ytd_rsu_minor=6_000_000,
                        ytd_pretax_401k_minor=2_200_000,
                        ytd_employer_401k_match_minor=1_100_000,
                        ytd_aftertax_401k_minor=2_000_000,
                        ytd_pretax_hsa_minor=700_000,
                        ytd_hsa_er_seed_minor=100_000,
                        ytd_fed_withheld_minor=5_200_000,
                        ytd_ca_withheld_minor=2_100_000,
                    ),
                    PaystubSnapshot(
                        household_id=hh,
                        partner_user_id=jordan.id,
                        employer_name="Synthetic Bio Inc",
                        pay_date=today,
                        tax_year=today.year,
                        pay_periods_per_year=24,
                        periods_elapsed=22,
                        ytd_gross_minor=18_000_000,
                        ytd_regular_minor=18_000_000,
                        ytd_pretax_401k_minor=3_300_000,  # within SECURE 2.0 60-63 $35,750 limit
                        ytd_employer_401k_match_minor=1_000_000,
                        ytd_aftertax_401k_minor=2_500_000,
                        ytd_fed_withheld_minor=3_400_000,
                        ytd_ca_withheld_minor=1_400_000,
                    ),
                ]
            )

            sal_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Salary & Income"))
            groc_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Groceries"))
            edu_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Education & 529"))
            assert sal_cat is not None and groc_cat is not None and edu_cat is not None

            tx_dt = today.replace(day=min(15, today.day))
            db.add_all(
                [
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="e2e-sal",
                        posted_date=tx_dt,
                        amount_minor=1_500_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="SYNTHETIC TECH PAYROLL",
                        merchant_normalized="Synthetic Tech Payroll",
                        description_raw="SYNTHETIC TECH PAYROLL",
                        category_id=sal_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=cc_id,
                        idempotency_fingerprint="e2e-groc",
                        posted_date=tx_dt,
                        amount_minor=-85_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="FRESH MARKET",
                        merchant_normalized="Fresh Market",
                        description_raw="FRESH MARKET",
                        category_id=groc_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="e2e-529-contrib",
                        posted_date=tx_dt,
                        amount_minor=-100_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="ACH DEBIT UTAH ED SAV",
                        merchant_normalized="ACH Debit UTAH ED SAV",
                        description_raw="ACH Debit UTAH ED SAV",
                        category_id=edu_cat.id,
                    ),
                    PlaidRecurringStream(
                        household_id=hh,
                        account_id=chk_id,
                        plaid_stream_id="rec-529",
                        direction="outflow",
                        merchant_name="my529",
                        description="ACH DEBIT UTAH ED SAV",
                        category_name="Education & 529",
                        frequency="MONTHLY",
                        average_amount_minor=100_000,
                        last_amount_minor=100_000,
                        predicted_next_date=(today + timedelta(days=20)).isoformat(),
                        is_active=True,
                        status="MATURE",
                    ),
                    PlaidRecurringStream(
                        household_id=hh,
                        account_id=chk_id,
                        plaid_stream_id="rec-internet",
                        direction="outflow",
                        merchant_name="Synthetic Fiber ISP",
                        description="SYNTHETIC FIBER INTERNET",
                        category_name="Bills & Utilities",
                        frequency="MONTHLY",
                        average_amount_minor=8_000,
                        last_amount_minor=8_000,
                        predicted_next_date=(today + timedelta(days=12)).isoformat(),
                        is_active=True,
                        status="MATURE",
                    ),
                ]
            )
            # Add synthetic balance snapshots 2 days ago matching today so no cliff triggers
            d_prev = today - timedelta(days=2)
            for aid, bal in (
                (chk_id, 3_500_000),
                (hysa_id, 6_000_000),
                (cc_id, 180_000),
                (loan_id, 45_000_000),
                (home_id, 75_000_000),
                (brok_id, 20_000_000),
                (k401_id, 30_000_000),
                (hsa_id, 500_000),
                (edu_id, 2_000_000),
            ):
                db.add(BalanceSnapshot(account_id=aid, snapshot_date=d_prev, balance_minor=bal, source="plaid"))
            db.commit()

            vctx = ViewerContext(user_id=alex.id, household_id=hh, session_id="e2e-audit")
            # 6. Refresh portfolio quotes with synthetic fetcher
            q_res = refresh_portfolio_quotes(
                db,
                vctx,
                quote_fetcher=lambda syms: {
                    "VTI": ("255.0000", "yfinance", "250.0000"),
                    "VXUS": ("51.0000", "yfinance", "50.0000"),
                    "BND": ("75.5000", "yfinance", "75.0000"),
                    "VOO": ("505.0000", "yfinance", "500.0000"),
                },
            )
            assert q_res["updated_count"] >= 4

            # Verify real_asset classification & SECURE 2.0 60-63 catch-up parity in tax_service
            home_acc = db.get(Account, home_id)
            assert home_acc is not None
            assert _classify_portfolio_account_type(home_acc) == "real_asset"

            tax_partner = compute_tax_estimate(db, vctx, today.year, scope="partner")
            assert tax_partner["aftertax_401k_minor"] >= 2_500_000

        # 7. User Cashflow Model overrides
        cf_put = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers=h,
            json={
                "income_streams": [
                    {
                        "id": "inc-alex",
                        "name": "Alex Salary",
                        "owner_user_id": None,
                        "cadence": "monthly",
                        "amount_minor": 1_500_000,
                        "gross_monthly_minor": 2_000_000,
                        "pretax_deductions_monthly_minor": 250_000,
                        "effective_tax_bps": 3000,
                        "is_overridden": True,
                    }
                ],
                "fixed_expenses": [
                    {"id": "fx-mtg", "name": "Mortgage", "category": "Housing", "monthly_amount_minor": 350_000}
                ],
                "everyday_expenses": {
                    "low_minor": 150_000,
                    "typical_minor": 200_000,
                    "high_minor": 260_000,
                    "categories": [{"name": "Groceries", "low_minor": 150_000, "typical_minor": 200_000, "high_minor": 260_000}],
                },
                "sporadic_buckets": [{"id": "sp-travel", "name": "Travel", "annual_amount_minor": 1_200_000}],
                "investment_allocations": [
                    {
                        "id": "al-401k",
                        "label": "401k Pretax",
                        "target_account_id": k401_id,
                        "account_name": "Vanguard 401k",
                        "monthly_amount_minor": 200_000,
                        "source": "payroll_pretax",
                    },
                    {
                        "id": "al-529",
                        "label": "my529 Plan",
                        "target_account_id": edu_id,
                        "account_name": "my529 Plan",
                        "monthly_amount_minor": 100_000,
                        "source": "post_tax_surplus",
                    },
                ],
            },
        )
        assert cf_put.status_code == 200, cf_put.text

        # 8. Run Finance System Audit via API and service; assert 100% pass (12/12, 0 fails, 0 warns)
        audit_resp = c.get(f"/api/v1/system/finance-audit?scope=household&month={target_month}")
        assert audit_resp.status_code == 200, audit_resp.text
        audit = audit_resp.json()
        non_pass = [ch for ch in audit["checks"] if ch["status"] != "pass"]
        assert audit["overall_status"] == "pass", non_pass
        assert audit["fail_count"] == 0, audit
        assert audit["warn_count"] == 0, audit
        assert audit["passed_count"] == 13, audit
        assert audit["score_pct"] == 100.0, audit
        assert len(audit["checks"]) == 13

        # Verify real_asset was NOT misclassified as constant_untracked investment
        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        rt_by_id = {a["account_id"]: a for a in rt["accounts"]}
        assert rt_by_id[home_id]["pricing_mode"] == "cash_or_liability"
        assert all(u["account_id"] != home_id for u in rt["untracked_accounts"])


def test_systemic_parity_regressions_fixed(tmp_path: Path) -> None:
    """Verify systemic fixes: missing Uncategorized category in Flex Budget, partial-stale holdings parity, and 0-balance investment coverage."""
    today = date.today()
    month_str = today.strftime("%Y-%m")
    app = create_app(Settings(data_dir=tmp_path / "inv_v224_reg", secure_cookies=False))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="jordan@example.com", passphrase="jordan-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "schwab",
                "name": "Schwab Mixed",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "jordan@example.com"))
            assert user is not None
            hh = user.household_id
            vctx = ViewerContext(user_id=user.id, household_id=hh, session_id="reg-test")

            # Remove "Uncategorized" category row and add an uncategorized transaction -> Flex Budget must NOT raise UnboundLocalError
            db.execute(delete(Category).where(Category.household_id == hh, Category.name == "Uncategorized"))
            db.add(
                Transaction(
                    household_id=hh,
                    account_id=chk_id,
                    idempotency_fingerprint="reg-uncat-exp",
                    posted_date=today.replace(day=1),
                    amount_minor=-42_500,
                    currency="USD",
                    status="posted",
                    merchant_raw="LOCAL CORNER STORE",
                    merchant_normalized="Local Corner Store",
                    description_raw="LOCAL CORNER STORE",
                    category_id=None,
                )
            )

            # Mixed live + stale holdings on 0-balance investment account -> summary & realtime must agree
            s1 = Security(symbol="VTI", name="Vanguard Total Stock", asset_class="us_equity")
            s2 = Security(symbol="VXUS", name="Vanguard Total Intl", asset_class="intl_equity")
            db.add_all([s1, s2])
            db.flush()
            db.add_all(
                [
                    Holding(
                        account_id=brok_id,
                        security_id=s1.id,
                        quantity_decimal="10.0000",
                        unit_price_decimal="250.0000",
                        market_value_minor=250_000,
                        price_is_stale=False,
                        quote_source="yfinance",
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=s2.id,
                        quantity_decimal="20.0000",
                        unit_price_decimal="50.0000",
                        market_value_minor=100_000,
                        price_is_stale=True,
                        quote_source="yfinance",
                    ),
                ]
            )
            db.commit()

            flex = get_flex_budget(db, vctx, "household", month_str, period="monthly")
            cf = compute_cashflow_summary(db, vctx, "household", month=month_str)
            assert flex["total_spent_minor"] == cf["expense_minor"] == 42_500

            nw_sum = compute_net_worth_summary(db, vctx, "household")
            nw_rt = compute_realtime_net_worth(db, vctx, "household")
            assert nw_sum["net_worth_minor"] == nw_rt["net_worth_minor"] == 1_350_000

            # Repair current_balance_minor and verify audit passes 12/12
            brok = db.get(Account, brok_id)
            assert brok is not None
            brok.current_balance_minor = 350_000
            db.commit()

            audit = run_first_principles_audit(db, vctx, scope="household", month=month_str)
            non_pass = [ch for ch in audit["checks"] if ch["status"] != "pass"]
            assert audit["overall_status"] == "pass", non_pass
            assert audit["fail_count"] == 0
            assert audit["passed_count"] == 13

            # Verify detect_institution prioritizes header institution over held fund brand
            assert (
                detect_institution("HealthEquity Investment Holdings Report\nVanguard Institutional Index")
                == "healthequity"
            )
            assert detect_institution("my529 Plan Statement\nVanguard Total Stock Index") == "my529"

            # Verify $0-balance investment account with 0 holdings is still explicitly covered by portfolio_account_coverage
            empty_inv = Account(
                household_id=hh,
                owner_user_id=user.id,
                institution_id="fidelity",
                name="Empty Fidelity IRA",
                account_class="retirement",
                account_subtype="ira",
                is_liability=False,
                current_balance_minor=0,
                visibility="household",
            )
            db.add(empty_inv)
            db.commit()
            audit2 = run_first_principles_audit(db, vctx, scope="household", month=month_str)
            by_id2 = {ch["id"]: ch for ch in audit2["checks"]}
            assert by_id2["portfolio_account_coverage"]["status"] == "pass"

            # Verify 1D/1W/1M/1Y cross-surface NW parity (including 1W intraday bars with a sharp dip)
            bd_today = compute_net_worth_date_breakdown(db, vctx, "household", today)
            nw_sum2 = compute_net_worth_summary(db, vctx, "household")
            nw_rt2 = compute_realtime_net_worth(db, vctx, "household")
            assert nw_sum2["net_worth_minor"] == nw_rt2["net_worth_minor"] == bd_today["net_worth_minor"]

            d_yest = today - timedelta(days=1)
            from decimal import Decimal
            from datetime import datetime as dt_cls

            def _mock_1w_dip(symbols: list[str], rk: str):
                base_d = dt_cls(d_yest.year, d_yest.month, d_yest.day, 10, 0, 0)
                return {
                    s: [
                        ((base_d + timedelta(hours=i)).strftime("%Y-%m-%dT%H:%M:%S"), Decimal("50.00") if i == 1 else Decimal("250.00"))
                        for i in range(4)
                    ]
                    for s in symbols
                }

            for rk in ("1D", "1W", "1M", "1Y"):
                kwargs = {"intraday_fetcher": _mock_1w_dip} if rk in ("1D", "1W") else {}
                ts_r = compute_net_worth_timeseries(db, vctx, "household", rk, **kwargs)
                hist_r = compute_net_worth_history(db, vctx, "household", rk, **kwargs)
                assert ts_r["points"][-1]["net_worth_minor"] == nw_sum2["net_worth_minor"]
                assert hist_r["points"][-1]["net_worth_minor"] == nw_sum2["net_worth_minor"]
