"""v1.6.0 tests: Credit card CSV ingestion sign normalization, real Category assignment, and Cashflow actuals suggestion."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v16_cc_csv_ingestion_and_actuals_suggestion(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v16_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        cc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "mask_last4": "4242",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 200_000,
                "visibility": "household",
            },
        ).json()

        # CSV with positive purchases, a payment, and an internal transfer across 2 months
        csv_bytes = "\n".join(
            [
                "Transaction Date,Description,Category,Amount",
                "2026-09-05,WHOLE FOODS MARKET,Groceries,180.00",
                "2026-09-10,RIVERDALE INTERNET,Utilities,85.00",
                "2026-09-20,PAYMENT THANK YOU,Transfer,-265.00",
                "2026-10-05,TRADER JOES,Groceries,220.00",
                "2026-10-10,RIVERDALE INTERNET,Utilities,85.00",
                "2026-10-15,INTERNAL TRANSFER TO SAVINGS,Transfer,500.00",
            ]
        ).encode("utf-8")

        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Sapphire CSV"},
            files={"file": ("chase-sapphire-4242.csv", csv_bytes, "text/csv")},
        )
        assert up.status_code == 201, up.text
        assert "transactions" in up.json()["routed_targets"]

        txs = c.get(f"/api/v1/transactions?account_id={cc['id']}").json()["items"]
        assert len(txs) == 6
        by_desc = {t["description_raw"]: t for t in txs}
        # Purchases on credit card become negative outflows; payment becomes positive inflow
        cats = c.get("/api/v1/categories").json()["categories"]
        cats_by_name = {cat["name"]: cat["id"] for cat in cats}
        assert by_desc["WHOLE FOODS MARKET"]["amount_minor"] == -18_000
        assert by_desc["WHOLE FOODS MARKET"]["category_id"] == cats_by_name["Groceries"]
        assert by_desc["PAYMENT THANK YOU"]["amount_minor"] == 26_500

        # Mark the internal transfer so actuals-suggestion excludes it
        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "UPDATE transactions SET is_internal_transfer = 1 WHERE description_raw LIKE '%INTERNAL TRANSFER%'"
            )

        act = c.get("/api/v1/cashflow/actuals-suggestion?scope=household&months=6")
        assert act.status_code == 200, act.text
        aj = act.json()
        assert aj["months_analyzed"] == 2
        assert aj["transaction_count"] == 4
        # Sept: 180 + 85 = 265 (26,500); Oct: 220 + 85 = 305 (30,500); typical = 285 (28,500)
        assert aj["monthly_low_minor"] == 26_500
        assert aj["monthly_high_minor"] == 30_500
        assert aj["monthly_typical_minor"] == 28_500
        assert len(aj["categories"]) >= 2
        assert any(r["name"] == "RIVERDALE INTERNET" and r["monthly_amount_minor"] == 8_500 for r in aj["recurring_candidates"])


def test_transactions_include_source_account_metadata(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v194_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "mask_last4": "4242",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 120_000,
                "visibility": "household",
            },
        ).json()

        csv_body = "Transaction Date,Description,Category,Amount\n2026-11-10,RIVERDALE INTERNET,Utilities,85.00\n"
        imp = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Sapphire CSV"},
            files={"file": ("chase-sapphire-4242.csv", csv_body.encode(), "text/csv")},
        )
        assert imp.status_code == 201, imp.text

        txs = c.get(f"/api/v1/transactions?account_id={acc['id']}").json()["items"]
        assert len(txs) == 1
        assert txs[0]["account_name"] == "Chase Sapphire"
        assert txs[0]["account_mask_last4"] == "4242"
        assert txs[0]["institution_id"] == "chase"

        patched = c.patch(
            f"/api/v1/transactions/{txs[0]['id']}",
            headers={"X-CSRF-Token": csrf},
            json={"is_reviewed": True},
        )
        assert patched.status_code == 200
        assert patched.json()["account_name"] == "Chase Sapphire"
        assert patched.json()["account_mask_last4"] == "4242"
        assert patched.json()["institution_id"] == "chase"
