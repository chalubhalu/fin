"""v3.2.0 tests: Encrypted Receipts, Local Naive Bayes Auto-Categorizer & Loan Amortization (SEC-01 synthetic)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AccountLiabilityDetail, Transaction, User
from app.main import create_app
from app.services.analytics.loan_amortization import compute_loan_amortization
from tests.conftest import init_and_get_csrf


def test_receipt_upload_link_unlink_and_idor_guard(tmp_path: Path) -> None:
    """Attach PNG/PDF receipt to transaction, verify VaultDocument storage, unlink, and SEC-03 IDOR 404."""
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
                "current_balance_minor": 300_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            tx = Transaction(
                household_id=user.household_id,
                account_id=chk_id,
                idempotency_fingerprint="fp-rec-1",
                posted_date=date.today(),
                amount_minor=-4_500,
                merchant_raw="TRADER JOES #12",
                merchant_normalized="Trader Joe's",
                description_raw="TRADER JOES #12",
                status="posted",
            )
            db.add(tx)
            db.commit()
            tx_id = tx.id

        # Upload PNG receipt
        png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        up = c.post(
            f"/api/v1/transactions/{tx_id}/receipt",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("tj_receipt.png", png_bytes, "image/png")},
        )
        assert up.status_code == 200, up.text
        doc_id = up.json()["receipt_document_id"]
        assert doc_id is not None
        assert up.json()["transaction"]["receipt_document_id"] == doc_id

        # Content served with image/png
        content_res = c.get(f"/api/v1/documents/{doc_id}/content")
        assert content_res.status_code == 200
        assert content_res.headers["content-type"].startswith("image/png")
        assert content_res.content == png_bytes

        # Unlink receipt
        del_res = c.delete(f"/api/v1/transactions/{tx_id}/receipt", headers={"X-CSRF-Token": csrf})
        assert del_res.status_code == 200
        assert del_res.json()["receipt_document_id"] is None

        # Re-link via JSON document_id
        link_res = c.post(
            f"/api/v1/transactions/{tx_id}/receipt",
            headers={"X-CSRF-Token": csrf},
            json={"document_id": doc_id},
        )
        assert link_res.status_code == 200
        assert link_res.json()["receipt_document_id"] == doc_id

        # SEC-03: unknown document_id or unknown tx_id returns 404
        bad_doc = c.post(
            f"/api/v1/transactions/{tx_id}/receipt",
            headers={"X-CSRF-Token": csrf},
            json={"document_id": "non-existent-doc-id"},
        )
        assert bad_doc.status_code == 404


def test_naive_bayes_auto_categorizer_excludes_split_parent(tmp_path: Path) -> None:
    """Local Naive Bayes trains on categorized txs (ignoring split_parent) and auto-categorizes uncategorized rows."""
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

        cat_coffee = c.post("/api/v1/categories", headers={"X-CSRF-Token": csrf}, json={"name": "Bayes Coffee", "group_type": "expense"}).json()["id"]
        cat_cloud = c.post("/api/v1/categories", headers={"X-CSRF-Token": csrf}, json={"name": "Bayes Cloud", "group_type": "expense"}).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            for i in range(4):
                db.add(
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-b-cof-{i}",
                        posted_date=date.today(),
                        amount_minor=-650,
                        merchant_raw="BLUE BOTTLE COFFEE",
                        merchant_normalized="Blue Bottle Coffee",
                        description_raw="BLUE BOTTLE ESPRESSO",
                        category_id=cat_coffee,
                        is_reviewed=True,
                        status="posted",
                    )
                )
                db.add(
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-b-cld-{i}",
                        posted_date=date.today(),
                        amount_minor=-2_500,
                        merchant_raw="CLOUDFLARE HOSTING",
                        merchant_normalized="Cloudflare",
                        description_raw="CLOUDFLARE PRO PLAN",
                        category_id=cat_cloud,
                        is_reviewed=True,
                        status="posted",
                    )
                )
            # Split parent should be ignored from training/suggestions
            db.add(
                Transaction(
                    household_id=user.household_id,
                    account_id=chk_id,
                    idempotency_fingerprint="fp-b-split-parent",
                    posted_date=date.today(),
                    amount_minor=-1_000,
                    merchant_raw="BLUE BOTTLE COFFEE",
                    merchant_normalized="Blue Bottle Coffee",
                    description_raw="BLUE BOTTLE SPLIT PARENT",
                    category_id=None,
                    status="split_parent",
                )
            )
            target_tx = Transaction(
                household_id=user.household_id,
                account_id=chk_id,
                idempotency_fingerprint="fp-b-target",
                posted_date=date.today(),
                amount_minor=-700,
                merchant_raw="BLUE BOTTLE COFFEE #99",
                merchant_normalized="Blue Bottle Coffee",
                description_raw="BLUE BOTTLE LATTE",
                category_id=None,
                status="posted",
            )
            db.add(target_tx)
            db.commit()
            target_id = target_tx.id

        sug = c.get("/api/v1/transactions/suggest-categories", params={"min_confidence_bps": 6500})
        assert sug.status_code == 200, sug.text
        items = sug.json()["suggestions"]
        assert len(items) == 1
        assert items[0]["transaction_id"] == target_id
        assert items[0]["suggested_category_id"] == cat_coffee
        assert items[0]["confidence_bps"] >= 7500

        dry = c.post(
            "/api/v1/transactions/auto-categorize",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": True, "min_confidence_bps": 7500},
        )
        assert dry.status_code == 200
        assert dry.json()["updated_count"] == 0
        assert dry.json()["suggested_count"] == 1

        apply_res = c.post(
            "/api/v1/transactions/auto-categorize",
            headers={"X-CSRF-Token": csrf},
            json={"dry_run": False, "min_confidence_bps": 7500},
        )
        assert apply_res.status_code == 200
        assert apply_res.json()["updated_count"] == 1

        tx_after = c.get("/api/v1/transactions", params={"tx_ids": target_id}).json()["items"][0]
        assert tx_after["category_id"] == cat_coffee


def test_loan_amortization_exact_math_extra_payment_and_endpoint(tmp_path: Path) -> None:
    """Amortization preserves principal + interest == payment, reaches 0 balance, and computes extra-payment savings."""
    # 0% APR straight-line
    zero_res = compute_loan_amortization(1_200_000, 0, 12)
    assert zero_res["monthly_payment_minor"] == 100_000
    assert zero_res["total_interest_minor"] == 0
    assert zero_res["remaining_months"] == 12
    assert zero_res["schedule"][-1]["remaining_balance_minor"] == 0

    # 6.25% APR 30-year mortgage ($400,000)
    base = compute_loan_amortization(40_000_000, 625, 360)
    assert base["remaining_months"] == 360
    assert base["schedule"][-1]["remaining_balance_minor"] == 0
    for row in base["schedule"]:
        assert row["principal_minor"] + row["interest_minor"] == row["payment_minor"]

    # +$500/mo extra payment saves months & interest
    accel = compute_loan_amortization(40_000_000, 625, 360, extra_monthly_minor=50_000)
    assert accel["months_saved"] > 60
    assert accel["interest_saved_minor"] > 5_000_000
    assert accel["schedule"][-1]["remaining_balance_minor"] == 0

    # Endpoint + negative-amortization 422 guard
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        loan_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Home Mortgage",
                "account_class": "loan",
                "account_subtype": "mortgage",
                "is_liability": True,
                "current_balance_minor": 40_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        res = c.get(f"/api/v1/accounts/{loan_id}/amortization", params={"apr_bps": 625, "term_months": 360, "extra_monthly_minor": 50_000})
        assert res.status_code == 200
        assert res.json()["months_saved"] > 60

        bad_neg = c.get(f"/api/v1/accounts/{loan_id}/amortization", params={"apr_bps": 625, "monthly_payment_minor": 100})
        assert bad_neg.status_code == 422

        # Regression: Plaid-synced AccountLiabilityDetail (even with tiny minimum_payment_minor)
        # must not raise AttributeError on min_payment_minor or override term simulation.
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            db.add(
                AccountLiabilityDetail(
                    household_id=user.household_id,
                    account_id=loan_id,
                    liability_type="mortgage",
                    apr_bps=550,
                    minimum_payment_minor=100,
                )
            )
            db.commit()

        liab_default = c.get(f"/api/v1/accounts/{loan_id}/amortization", params={"term_months": 180})
        assert liab_default.status_code == 200, liab_default.text
        liab_body = liab_default.json()
        assert liab_body["apr_bps"] == 550
        assert liab_body["monthly_payment_minor"] == 326_833
        assert 180 <= liab_body["remaining_months"] <= 181
        assert sum(row["principal_minor"] for row in liab_body["schedule"]) == 40_000_000
        assert liab_body["schedule"][-1]["remaining_balance_minor"] == 0
