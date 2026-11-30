"""v3.1.0 tests: Split Transactions, Bulk Edit + Tags, Category Manager, and Ordered IF/THEN Rules (SEC-01 synthetic)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Category, Transaction, User
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_split_exact_penny_conservation_zero_double_count_and_unsplit(tmp_path: Path) -> None:
    """Split enforces exact penny conservation, excludes split_parent from Cashflow/Tx list, and unsplits cleanly."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Create 2 expense categories
        cat_groc = c.post(
            "/api/v1/categories",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Organic Groceries", "group_type": "expense", "color": "#16A34A"},
        ).json()["id"]
        cat_home = c.post(
            "/api/v1/categories",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Home Supplies", "group_type": "expense", "color": "#0284C7"},
        ).json()["id"]

        today_str = date.today().isoformat()
        month_str = today_str[:7]
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            tx = Transaction(
                household_id=user.household_id,
                account_id=chk_id,
                external_tx_id="plaid-costco-1",
                idempotency_fingerprint="fp-costco-1",
                posted_date=date.today(),
                amount_minor=-10_000,  # -$100.00
                merchant_raw="COSTCO WHSE",
                merchant_normalized="Costco",
                description_raw="COSTCO WHSE #101",
                category_id=cat_groc,
                status="posted",
            )
            db.add(tx)
            db.commit()
            tx_id = tx.id

        # 1) 1-cent mismatch -> 422
        bad = c.post(
            f"/api/v1/transactions/{tx_id}/split",
            headers={"X-CSRF-Token": csrf},
            json={"splits": [{"amount_minor": -6_000, "category_id": cat_groc}, {"amount_minor": -3_999, "category_id": cat_home}]},
        )
        assert bad.status_code == 422

        # 2) Exact penny split (-6000 + -4000 == -10000)
        ok = c.post(
            f"/api/v1/transactions/{tx_id}/split",
            headers={"X-CSRF-Token": csrf},
            json={
                "splits": [
                    {"amount_minor": -6_000, "category_id": cat_groc, "tags": ["weekly"]},
                    {"amount_minor": -4_000, "category_id": cat_home, "tags": ["household"]},
                ]
            },
        )
        assert ok.status_code == 200, ok.text
        splits = ok.json()["splits"]
        assert len(splits) == 2
        assert sum(s["amount_minor"] for s in splits) == -10_000

        # Parent excluded from /transactions and /cashflow/summary (zero double-counting!)
        tx_list = c.get("/api/v1/transactions").json()
        assert tx_list["total"] == 2
        assert all(item["parent_transaction_id"] == tx_id for item in tx_list["items"])

        cf = c.get("/api/v1/cashflow/summary", params={"month": month_str, "source": "actuals"}).json()
        assert cf["expense_total_minor"] == 10_000

        # 3) Unsplit via child ID restores parent cleanly
        unsplit = c.delete(f"/api/v1/transactions/{splits[0]['id']}/split", headers={"X-CSRF-Token": csrf})
        assert unsplit.status_code == 200
        assert unsplit.json()["restored"]["id"] == tx_id
        assert unsplit.json()["restored"]["status"] == "posted"

        tx_list_after = c.get("/api/v1/transactions").json()
        assert tx_list_after["total"] == 1
        assert tx_list_after["items"][0]["id"] == tx_id


def test_bulk_edit_tags_idor_category_crud_and_rule_chaining(tmp_path: Path) -> None:
    """Bulk edit + tags + IDOR guard, custom category CRUD, and ordered IF/THEN rule stop_processing."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 200_000,
                "visibility": "household",
            },
        ).json()["id"]

        cat1 = c.post("/api/v1/categories", headers={"X-CSRF-Token": csrf}, json={"name": "Coffee", "group_type": "expense"}).json()
        cat2 = c.post("/api/v1/categories", headers={"X-CSRF-Token": csrf}, json={"name": "Dining", "group_type": "expense"}).json()

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            t1 = Transaction(
                household_id=user.household_id,
                account_id=chk_id,
                idempotency_fingerprint="fp-bulk-1",
                posted_date=date.today(),
                amount_minor=-650,
                merchant_raw="STARBUCKS #123",
                merchant_normalized="Starbucks",
                description_raw="STARBUCKS COFFEE",
                status="posted",
            )
            t2 = Transaction(
                household_id=user.household_id,
                account_id=chk_id,
                idempotency_fingerprint="fp-bulk-2",
                posted_date=date.today(),
                amount_minor=-1200,
                merchant_raw="STARBUCKS #456",
                merchant_normalized="Starbucks",
                description_raw="STARBUCKS RESERVE",
                status="posted",
            )
            db.add_all([t1, t2])
            db.commit()
            t1_id, t2_id = t1.id, t2.id

        # Bulk edit
        bulk_res = c.post(
            "/api/v1/transactions/bulk",
            headers={"X-CSRF-Token": csrf},
            json={
                "tx_ids": [t1_id, t2_id],
                "category_id": cat1["id"],
                "add_tags": ["morning", "reimbursable"],
                "is_reviewed": True,
            },
        )
        assert bulk_res.status_code == 200
        assert bulk_res.json()["updated_count"] == 2

        # Tag filter
        tagged = c.get("/api/v1/transactions", params={"tag": "reimbursable"}).json()
        assert tagged["total"] == 2

        # IDOR / unknown tx_id rejected
        bad_bulk = c.post(
            "/api/v1/transactions/bulk",
            headers={"X-CSRF-Token": csrf},
            json={"tx_ids": [t1_id, "non-existent-tx-id"], "is_reviewed": False},
        )
        assert bad_bulk.status_code == 404

        # Category PATCH & safe DELETE (clears category_id on t1/t2)
        p_cat = c.patch(f"/api/v1/categories/{cat1['id']}", headers={"X-CSRF-Token": csrf}, json={"name": "Cafe & Tea"})
        assert p_cat.status_code == 200 and p_cat.json()["name"] == "Cafe & Tea"
        d_cat = c.delete(f"/api/v1/categories/{cat1['id']}", headers={"X-CSRF-Token": csrf})
        assert d_cat.status_code == 200 and d_cat.json()["cleared_transactions"] == 2

        # Ordered rules + stop_processing chaining vs halting
        r1 = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Normalize Starbucks",
                "priority": 10,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "starbucks",
                "assign_merchant_name": "Starbucks Coffee",
                "stop_processing": False,
            },
        ).json()
        r2 = c.post(
            "/api/v1/rules",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Categorize Starbucks as Dining",
                "priority": 20,
                "match_field": "merchant",
                "match_operator": "contains",
                "match_value": "starbucks",
                "assign_category_id": cat2["id"],
                "stop_processing": True,
            },
        ).json()

        # Reorder & apply
        reord = c.put("/api/v1/rules/reorder", headers={"X-CSRF-Token": csrf}, json={"rule_ids": [r1["id"], r2["id"]]})
        assert reord.status_code == 200
        assert [r["priority"] for r in reord.json()["rules"]] == [10, 20]

        app_res = c.post("/api/v1/rules/apply", headers={"X-CSRF-Token": csrf}, json={"dry_run": False})
        assert app_res.status_code == 200
        assert app_res.json()["updated_count"] == 2

        txs_after = c.get("/api/v1/transactions").json()["items"]
        assert all(it["merchant_normalized"] == "Starbucks Coffee" and it["category_id"] == cat2["id"] for it in txs_after)

        # Now flip r1 stop_processing=True, clear category, and verify r2 does NOT run
        c.patch(f"/api/v1/rules/{r1['id']}", headers={"X-CSRF-Token": csrf}, json={"stop_processing": True})
        c.patch(f"/api/v1/transactions/{t1_id}", headers={"X-CSRF-Token": csrf}, json={"merchant_normalized": "STARBUCKS", "category_id": cat2["id"]})
        # Reset category via DB so we can verify r2 is skipped
        with Session(app.state.vault_runtime.engine) as db:
            row = db.get(Transaction, t1_id)
            assert row is not None
            row.category_id = None
            db.commit()
        c.post("/api/v1/rules/apply", headers={"X-CSRF-Token": csrf}, json={"dry_run": False})
        t1_after = c.get("/api/v1/transactions", params={"tx_ids": t1_id}).json()["items"][0]
        assert t1_after["merchant_normalized"] == "Starbucks Coffee"
        assert t1_after["category_id"] is None
