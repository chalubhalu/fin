"""Cross-surface invariants for v2.18.0: Net RSU (Class C Offset) brokerage funding and HSA ER Update non-double-counting."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.db.models import Category, PlaidRecurringStream, Transaction, User  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.conftest import init_and_get_csrf  # noqa: E402

ORIGIN = "http://127.0.0.1:8420"


def _build_synthetic_ukg_print_preview_pdf() -> bytes:
    """Build a 100% synthetic UKG Print Preview PDF with Class C Offset and HSA ER Update."""
    cmds: list[str] = ["0.5 w"]

    def draw_table(x_cols: list[float], y_rows: list[float], cells: list[list[str]]) -> None:
        for y in y_rows:
            cmds.append(f"{x_cols[0]} {y} m {x_cols[-1]} {y} l S")
        for x in x_cols:
            cmds.append(f"{x} {y_rows[0]} m {x} {y_rows[-1]} l S")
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

    cmds.append("BT /F1 8 Tf 30 770 Td (11/28/26, 10:15 PM   Pay Summary) Tj ET")
    cmds.append("BT /F1 10 Tf 30 754 Td (Company Synthetic Tech LLC   Year 2026) Tj ET")

    cmds.append("BT /F1 8 Tf 25 742 Td (Earnings) Tj ET")
    draw_table(
        [25, 105, 145, 205],
        [736, 718, 700, 682, 664, 646],
        [
            ["Type", "Hours", "Amount"],
            ["Regular Pay", "1,920.0000", "195,000.00"],
            ["Goog Stock Unit", "", "55,000.00"],
            ["HSA ER Seed", "", "1,000.00"],
            ["Total", "1,920.0000", "251,000.00"],
        ],
    )

    cmds.append("BT /F1 8 Tf 215 742 Td (Deductions) Tj ET")
    draw_table(
        [215, 295, 355, 415],
        [736, 718, 700, 682, 664, 646, 628],
        [
            ["Type", "Employee Amount", "Employer Amount"],
            ["401K Pretax", "24,500.00", "12,250.00"],
            ["HSA Employee", "7,750.00", ""],
            ["HSA ER Update", "", "1,000.00"],
            ["Class C Offset", "33,000.00", ""],
            ["Total", "65,250.00", "13,250.00"],
        ],
    )

    cmds.append("BT /F1 8 Tf 425 742 Td (Taxes) Tj ET")
    draw_table(
        [425, 520, 585],
        [736, 718, 700, 682, 664, 646, 628, 610],
        [
            ["Type", "Amount"],
            ["Federal Income Tax", "48,000.00"],
            ["CA State Income Tax", "19,000.00"],
            ["Employee Medicare", "3,700.00"],
            ["Social Security Employee Tax", "11,439.00"],
            ["CA Voluntary Plan EE", "1,600.00"],
            ["Total", "83,739.00"],
        ],
    )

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


def test_net_rsu_brokerage_funding_and_hsa_er_seed_no_double_count(tmp_path: Path) -> None:
    """Verify Net RSU (Class C Offset) funds brokerage without tax double-count and HSA ER Update never double-counts HSA ER Seed."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v218", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="morgan@example.com", passphrase="morgan-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        rsu_acc_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "schwab",
                "name": "Schwab RSU Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 12_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        hsa_acc_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "investment",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 2_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        k401_acc_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 15_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        pdf_bytes = _build_synthetic_ukg_print_preview_pdf()

        # 1. Parser invariant check via preview endpoint
        prev = c.post(
            "/api/v1/tax/paystubs/preview",
            headers=h,
            files={"file": ("ukg_pay_summary_2026_11.pdf", pdf_bytes, "application/pdf")},
        )
        assert prev.status_code == 200, prev.text
        parsed = prev.json()
        assert parsed["is_full_year_summary"] is False
        assert parsed["periods_elapsed"] == 24
        assert parsed["ytd_rsu_minor"] == 5_500_000
        assert parsed["ytd_rsu_offset_minor"] == 3_300_000
        assert parsed["ytd_hsa_er_seed_minor"] == 100_000
        assert parsed["ytd_pretax_hsa_minor"] == 775_000

        # 2. Upload via Document Vault batch endpoint (category="auto") so auto-classification + routing run end-to-end
        up = c.post(
            "/api/v1/documents/upload-batch",
            headers=h,
            files=[("files", ("ukg_pay_summary_2026_11.pdf", pdf_bytes, "application/pdf"))],
            data={"category": "auto", "visibility": "household"},
        )
        assert up.status_code == 200, up.text
        item = up.json()["results"][0]
        assert item["detected_category"] == "paystubs_w2"
        assert item["document"]["category"] == "paystubs_w2"

        # 3. Cashflow YTD Model Suggestions: gross RSU income + Net RSU funding + non-double-counted HSA
        ytd_res = c.get("/api/v1/cashflow/ytd-model-suggestions?scope=household")
        assert ytd_res.status_code == 200, ytd_res.text
        ytd = ytd_res.json()

        rsu_inc = next(i for i in ytd["income_items"] if i["kind"] == "rsu")
        assert rsu_inc["ytd_amount_minor"] == 5_500_000
        assert rsu_inc["effective_tax_bps"] == 4000

        rsu_contrib = next(i for i in ytd["contribution_items"] if i["source"] == "payroll_rsu")
        assert rsu_contrib["ytd_amount_minor"] == 3_300_000
        assert rsu_contrib["monthly_amount_minor"] == 300_000
        assert rsu_contrib["target_account_id"] == rsu_acc_id

        hsa_items = [i for i in ytd["contribution_items"] if "HSA" in i["label"]]
        assert sum(i["ytd_amount_minor"] for i in hsa_items) == 875_000  # 775k EE + 100k ER Seed (never 975k)
        assert all(i["target_account_id"] == hsa_acc_id for i in hsa_items)

        k401_items = [i for i in ytd["contribution_items"] if "401(k)" in i["label"]]
        assert sum(i["ytd_amount_minor"] for i in k401_items) == 3_675_000
        assert all(i["target_account_id"] == k401_acc_id for i in k401_items)

        # 4. Cashflow Actuals Suggestion inferred investment flows: Net RSU + non-double-counted HSA
        actuals = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=1").json()
        inferred = {f["target_account_id"]: f["monthly_amount_minor"] for f in actuals["inferred_investment_flows"]}

        ann_factor = Decimal(26) / Decimal(24)
        expected_net_rsu_monthly = int(
            (Decimal(3_300_000) * ann_factor / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
        )
        expected_hsa_monthly = int(
            (Decimal(875_000) * ann_factor / Decimal(12)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
        )
        assert inferred[rsu_acc_id] == expected_net_rsu_monthly
        assert inferred[hsa_acc_id] == expected_hsa_monthly


def test_529_recurring_and_bank_outflows_routed_to_investments_never_expenses(tmp_path: Path) -> None:
    """Verify 529/UTAH ED SAV outflows never appear in recurring expenses or actuals candidates and always appear in inferred_investment_flows."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v2181_529", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="casey@example.com", passphrase="casey-passphrase-123")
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
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        edu_529_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "my529",
                "name": "my529 College Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 600_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "casey@example.com"))
            assert user is not None
            hh = user.household_id
            edu_cat = db.scalar(select(Category).where(Category.household_id == hh, Category.name == "Education & 529"))
            assert edu_cat is not None

            db.add_all(
                [
                    PlaidRecurringStream(
                        household_id=hh,
                        account_id=chk_id,
                        plaid_stream_id="stream_utah_529",
                        direction="outflow",
                        merchant_name="UTAH ED SAV",
                        description="ACH Debit UTAH ED SAV 529",
                        category_name="Education & 529",
                        frequency="MONTHLY",
                        average_amount_minor=100_000,
                        last_amount_minor=100_000,
                        is_active=True,
                        status="MATURE",
                    ),
                    PlaidRecurringStream(
                        household_id=hh,
                        account_id=chk_id,
                        plaid_stream_id="stream_preschool",
                        direction="outflow",
                        merchant_name="Maple Ridge Preschool Tuition",
                        description="Maple Ridge Preschool Tuition",
                        category_name="Education & 529",
                        frequency="MONTHLY",
                        average_amount_minor=180_000,
                        last_amount_minor=180_000,
                        is_active=True,
                        status="MATURE",
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2181_529_oct",
                        posted_date=date(2026, 10, 10),
                        amount_minor=-100_000,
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
                        idempotency_fingerprint="inv2181_529_nov",
                        posted_date=date(2026, 11, 10),
                        amount_minor=-100_000,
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
                        idempotency_fingerprint="inv2181_tuition_oct",
                        posted_date=date(2026, 10, 12),
                        amount_minor=-180_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Maple Ridge Preschool Tuition",
                        merchant_normalized="Maple Ridge Preschool Tuition",
                        description_raw="Maple Ridge Preschool Tuition",
                        category_id=edu_cat.id,
                    ),
                    Transaction(
                        household_id=hh,
                        account_id=chk_id,
                        idempotency_fingerprint="inv2181_tuition_nov",
                        posted_date=date(2026, 11, 12),
                        amount_minor=-180_000,
                        currency="USD",
                        status="posted",
                        merchant_raw="Maple Ridge Preschool Tuition",
                        merchant_normalized="Maple Ridge Preschool Tuition",
                        description_raw="Maple Ridge Preschool Tuition",
                        category_id=edu_cat.id,
                    ),
                ]
            )
            db.commit()

        # 1. Recurring streams: 529 outflow is excluded from outflows (expenses) and routed to investment_outflows
        rec = c.get("/api/v1/cashflow/recurring?scope=household").json()
        outflow_merchants = [o["merchant_name"] for o in rec["outflows"]]
        inv_outflow_merchants = [o["merchant_name"] for o in rec["investment_outflows"]]
        assert "UTAH ED SAV" not in outflow_merchants
        assert "Maple Ridge Preschool Tuition" in outflow_merchants
        assert "UTAH ED SAV" in inv_outflow_merchants
        assert rec["monthly_recurring_outflow_minor"] == 180_000

        # 2. Actuals suggestion: 529 is excluded from recurring_candidates & expense categories, and included in inferred_investment_flows
        actuals = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=6").json()
        candidate_names = [cand["name"] for cand in actuals["recurring_candidates"]]
        assert not any("utah" in n.lower() or "529" in n.lower() for n in candidate_names)
        assert "Maple Ridge Preschool Tuition" in candidate_names

        edu_cat_actual = next(cat for cat in actuals["categories"] if cat["name"] == "Education & 529")
        assert edu_cat_actual["typical_minor"] == 180_000

        inferred_by_acc = {f["target_account_id"]: f["monthly_amount_minor"] for f in actuals["inferred_investment_flows"]}
        assert inferred_by_acc.get(edu_529_id) == 100_000
