"""v2.12.1 tests: Comprehensive duplicate transaction cleanup (Plaid pending+posted, re-linked, CSV/PDF)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.migrate import deduplicate_existing_transactions
from app.db.models import Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.transfer_matcher import deduplicate_transactions
from tests.conftest import init_and_get_csrf


def _seed_checking(c: TestClient, csrf: str) -> str:
    return c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "sfcu",
            "name": "SFCU Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500_000,
            "visibility": "household",
        },
    ).json()["id"]


def test_dedup_plaid_pending_posted_relink_and_same_batch_legit(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2121_dedup", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc_id = _seed_checking(c, csrf)

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            hh = user.household_id
            ctx = ViewerContext(user_id=user.id, household_id=hh, session_id="test-session")

            # Test 1: Plaid pending + posted duplicate ("Recology" 2026-09-02, -$142.50)
            rec_posted = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="plaid:rec_posted",
                idempotency_fingerprint="fp_rec_posted",
                posted_date=date(2026, 9, 2),
                amount_minor=-14_250,
                currency="USD",
                status="posted",
                merchant_raw="Recology",
                merchant_normalized="Recology",
                description_raw="Recology",
                created_at="2026-09-02T10:00:00+00:00",
            )
            rec_pending = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="plaid:rec_pending",
                idempotency_fingerprint="fp_rec_pending",
                posted_date=date(2026, 9, 2),
                amount_minor=-14_250,
                currency="USD",
                status="pending",
                merchant_raw="RECOLOGY SAN FRANCISCO",
                merchant_normalized="RECOLOGY SAN FRANCISCO",
                description_raw="RECOLOGY SAN FRANCISCO",
                created_at="2026-09-01T10:00:00+00:00",
            )

            # Test 2: Re-linked Plaid duplicate (posted + posted 10 minutes apart)
            rec_relink = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="plaid:rec_relinked",
                idempotency_fingerprint="fp_rec_relinked",
                posted_date=date(2026, 9, 2),
                amount_minor=-14_250,
                currency="USD",
                status="posted",
                merchant_raw="Recology",
                merchant_normalized="Recology",
                description_raw="Recology",
                created_at="2026-09-02T10:10:00+00:00",
            )

            # Test 3: Two legitimate same-day same-amount purchases imported in same sync (1s apart)
            bb1 = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="plaid:bb_1",
                idempotency_fingerprint="fp_bb_1",
                posted_date=date(2026, 9, 5),
                amount_minor=-575,
                currency="USD",
                status="posted",
                merchant_raw="Blue Bottle",
                merchant_normalized="Blue Bottle",
                description_raw="Blue Bottle",
                created_at="2026-09-05T12:00:00+00:00",
            )
            bb2 = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="plaid:bb_2",
                idempotency_fingerprint="fp_bb_2",
                posted_date=date(2026, 9, 5),
                amount_minor=-575,
                currency="USD",
                status="posted",
                merchant_raw="Blue Bottle",
                merchant_normalized="Blue Bottle",
                description_raw="Blue Bottle",
                created_at="2026-09-05T12:00:01+00:00",
            )

            # Test 4: Plaid vs non-Plaid CSV duplicate with external_tx_id="csv:rec-1" and notes=None
            rec_csv = Transaction(
                household_id=hh,
                account_id=acc_id,
                external_tx_id="csv:rec-1",
                idempotency_fingerprint="fp_rec_csv",
                posted_date=date(2026, 9, 3),
                amount_minor=-14_250,
                currency="USD",
                status="posted",
                merchant_raw="Recology",
                merchant_normalized="Recology",
                description_raw="Recology",
                notes=None,
                created_at="2026-09-03T10:00:00+00:00",
            )

            db.add_all([rec_posted, rec_pending, rec_relink, bb1, bb2, rec_csv])
            db.commit()

            removed = deduplicate_transactions(db, ctx)
            assert removed == 3

            for tx in (rec_posted, bb1, bb2):
                db.refresh(tx)
                assert tx.status == "posted"
            for tx in (rec_pending, rec_relink, rec_csv):
                db.refresh(tx)
                assert tx.status == "removed"
                assert tx.is_excluded_from_cashflow is True

            # Test 5: Reset all and verify startup deduplicate_existing_transactions cleans them idempotently
            rec_pending.status = "pending"
            rec_pending.is_excluded_from_cashflow = False
            for tx in (rec_relink, rec_csv):
                tx.status = "posted"
                tx.is_excluded_from_cashflow = False
            db.commit()

        with app.state.vault_runtime.engine.begin() as conn:
            removed_startup = deduplicate_existing_transactions(conn)
            assert removed_startup == 3
            assert deduplicate_existing_transactions(conn) == 0

        with Session(app.state.vault_runtime.engine) as db:
            active_rec = list(
                db.scalars(
                    select(Transaction).where(
                        Transaction.account_id == acc_id,
                        Transaction.merchant_normalized == "Recology",
                        Transaction.status != "removed",
                    )
                )
            )
            assert len(active_rec) == 1
            assert active_rec[0].external_tx_id == "plaid:rec_posted"

            active_bb = list(
                db.scalars(
                    select(Transaction).where(
                        Transaction.account_id == acc_id,
                        Transaction.merchant_normalized == "Blue Bottle",
                        Transaction.status != "removed",
                    )
                )
            )
            assert len(active_bb) == 2
