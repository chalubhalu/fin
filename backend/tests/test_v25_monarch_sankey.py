"""v2.5.0 tests: Monarch-style interactive Cashflow Sankey metadata, multi-category/tx filters, and inline transaction edits."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_monarch_sankey_metadata_filters_and_live_patch(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v25_sankey", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()

        today = date.today()
        month_str = today.strftime("%Y-%m")
        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            hh_id = conn.exec_driver_sql("SELECT household_id FROM accounts WHERE id = ?", (chk["id"],)).scalar_one()
            for cid, cname, cgrp in [
                ("cat-pay", "Payroll", "income"),
                ("cat-groc", "Groceries", "expense"),
                ("cat-din", "Dining", "expense"),
            ]:
                conn.exec_driver_sql(
                    "INSERT INTO categories (id, household_id, name, group_type, color, is_system) VALUES (?, ?, ?, ?, '#64748B', 0)",
                    (cid, hh_id, cname, cgrp),
                )

            d1 = f"{month_str}-05"
            tx_rows = [
                ("tx-pay", 1_000_000, "cat-pay", "GUSTO PAYROLL"),
                ("tx-venmo", 50_000, None, "VENMO CASHOUT"),  # Uncategorized non-payroll -> Other Income
                ("tx-groc", -120_000, "cat-groc", "WHOLE FOODS"),
                ("tx-din", -80_000, "cat-din", "CAFE"),
                ("tx-uncat-exp", -30_000, None, "CORNER STORE"),
            ]
            for tid, amt, cid, desc in tx_rows:
                conn.exec_driver_sql(
                    """
                    INSERT INTO transactions (
                        id, household_id, account_id, idempotency_fingerprint, posted_date, amount_minor, currency, status,
                        merchant_raw, merchant_normalized, description_raw, notes, category_id,
                        is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'USD', 'posted', ?, ?, ?, '', ?, 0, 0, 0, 0, '2026-11-28T00:00:00Z')
                    """,
                    (tid, hh_id, chk["id"], tid, d1, amt, desc, desc, desc, cid),
                )

        # 1. Verify period_start, period_end, pct_of_income_bps, category_ids, tx_ids, and Other Income split
        sankey = c.get(f"/api/v1/cashflow/summary?month={month_str}").json()
        assert sankey["period_start"] == f"{month_str}-01"
        assert sankey["period_end"].startswith(month_str)
        nodes = {n["label"]: n for n in sankey["sankey_nodes"]}
        assert "Salary & Payroll" in nodes
        assert "Other Income" in nodes
        assert "tx-venmo" in nodes["Other Income"]["tx_ids"]
        assert "__uncategorized__" in nodes["Other Income"]["category_ids"]
        assert nodes["Salary & Payroll"]["pct_of_income_bps"] is not None

        # 2. Verify category_ids (including __uncategorized__) and tx_ids filters on GET /api/v1/transactions
        res_cat = c.get("/api/v1/transactions?category_ids=cat-groc,__uncategorized__").json()["items"]
        assert {t["id"] for t in res_cat} == {"tx-groc", "tx-venmo", "tx-uncat-exp"}

        res_tx = c.get("/api/v1/transactions?tx_ids=tx-pay,tx-din").json()["items"]
        assert {t["id"] for t in res_tx} == {"tx-pay", "tx-din"}

        # 3. PATCH category_id, is_excluded_from_cashflow, and is_internal_transfer updates Sankey live
        p1 = c.patch(
            "/api/v1/transactions/tx-uncat-exp",
            headers={"X-CSRF-Token": csrf},
            json={"category_id": "cat-groc"},
        )
        assert p1.status_code == 200
        assert p1.json()["category_id"] == "cat-groc"

        p2 = c.patch(
            "/api/v1/transactions/tx-venmo",
            headers={"X-CSRF-Token": csrf},
            json={"is_internal_transfer": True},
        )
        assert p2.status_code == 200
        assert p2.json()["is_internal_transfer"] is True

        p3 = c.patch(
            "/api/v1/transactions/tx-din",
            headers={"X-CSRF-Token": csrf},
            json={"is_excluded_from_cashflow": True},
        )
        assert p3.status_code == 200
        assert p3.json()["is_excluded_from_cashflow"] is True

        sankey2 = c.get(f"/api/v1/cashflow/summary?month={month_str}").json()
        assert sankey2["income_minor"] == 1_000_000  # tx-venmo excluded as transfer
        assert sankey2["expense_minor"] == 150_000   # tx-din excluded; tx-groc ($1200) + tx-uncat-exp ($300)
