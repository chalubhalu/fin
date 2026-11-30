"""v1.5.2 tests: Spending Report extraction into Cashflow, mask_last4 auto-matching, and POST /link-account."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v152_spending_report_mask_matching_and_link_account(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v152_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Create 2 credit card accounts so single-account fallback does NOT trigger
        c1 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Everyday Card",
                "mask_last4": "4242",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 120_000,
                "visibility": "household",
            },
        ).json()
        c2 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "amex",
                "name": "Travel Card",
                "mask_last4": "9999",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 50_000,
                "visibility": "household",
            },
        ).json()

        # 1. Spending Report text/PDF routes to Cashflow everyday_expenses with 0 clarifications
        sr_txt = (
            b"Year-End Spending Report 2026\n"
            b"Food & Drink $12,000.00\n"
            b"Groceries $9,600.00\n"
            b"Shopping $4,800.00\n"
            b"Total Spending: $26,400.00\n"
        )
        up_sr = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Spending Report 2026"},
            files={"file": ("Spending Report PDF (2).txt", sr_txt, "text/plain")},
        )
        assert up_sr.status_code == 201, up_sr.text
        sr_doc = up_sr.json()
        assert "cashflow" in sr_doc["routed_targets"]
        assert sr_doc["pending_clarifications"] == []

        cf = c.get("/api/v1/cashflow/model?scope=household").json()
        # 26,400 / 12 = 2,200/mo = 220,000 minor
        assert cf["everyday_expenses"]["typical_minor"] == 220_000
        assert len(cf["everyday_expenses"]["categories"]) == 3

        # 2. Statement with `ending in 4242` auto-links to Everyday Card
        stmt_mask = b"Monthly Card Statement ending in 4242\n2026-10-05 BLUE BOTTLE COFFEE -12.50\nEnding Balance: $1,350.00\n"
        up_mask = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Oct Card Statement"},
            files={"file": ("oct-stmt.txt", stmt_mask, "text/plain")},
        )
        assert up_mask.status_code == 201
        assert up_mask.json()["structured_summary"]["account_id"] == c1["id"]
        assert up_mask.json()["pending_clarifications"] == []

        # 3. Unmatched statement creates clarification; POST /link-account binds & clears clarification
        stmt_unlinked = b"Generic Card Statement\n2026-10-12 TRADER JOES -85.00\nEnding Balance: $750.00\n"
        up_un = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Unlinked Card Statement"},
            files={"file": ("mystery.txt", stmt_unlinked, "text/plain")},
        )
        assert up_un.status_code == 201
        un_doc = up_un.json()
        assert len(un_doc["pending_clarifications"]) == 1

        lnk = c.post(
            f"/api/v1/documents/{un_doc['id']}/link-account",
            headers={"X-CSRF-Token": csrf},
            json={"account_id": c2["id"]},
        )
        assert lnk.status_code == 200, lnk.text
        assert lnk.json()["results"][0]["pending_clarifications"] == []
        assert "transactions" in lnk.json()["results"][0]["routed_targets"]
        txs = c.get(f"/api/v1/transactions?account_id={c2['id']}").json()["items"]
        assert any("TRADER JOES" in t["description_raw"] for t in txs)
