"""v3.3.0 tests: Composite SQLite indexes and batched _guarded_today_account_balances parity (SEC-01 synthetic)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Transaction, User
from app.main import create_app
from app.services.analytics.net_worth import _guarded_today_account_balances, _holdings_sum_by_account
from tests.conftest import init_and_get_csrf


def test_composite_indexes_and_batched_guarded_balances_parity(tmp_path: Path) -> None:
    """ensure_schema creates composite indexes and batched _guarded_today_account_balances matches exact guardrails."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # 1) Asset drop anomaly (>=15% and >$10k drop, no matching outflow)
        a_drop = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Drop Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # 2) Asset drop WITH matching outflow -> NOT anomalous
        a_outflow = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Outflow Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # 3) Liability spike (>=50% and >$10k spike, no matching tx)
        l_spike = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Spike Card",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 4_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # 4) Manual verified override today
        a_manual = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Manual Verified",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        yest = today - timedelta(days=1)
        with Session(app.state.vault_runtime.engine) as db:
            # Check all 4 composite indexes exist
            idx_names = {
                row[1]
                for row in db.execute(text("SELECT type, name FROM sqlite_master WHERE type='index'"))
            }
            for expected in (
                "ix_tx_account_posted_status",
                "ix_bsnap_account_date",
                "ix_holding_account_sec",
                "ix_tx_parent_id",
            ):
                assert expected in idx_names

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None

            existing_manual_today = db.scalar(
                select(BalanceSnapshot).where(
                    BalanceSnapshot.account_id == a_manual,
                    BalanceSnapshot.snapshot_date == today,
                )
            )
            if existing_manual_today is not None:
                existing_manual_today.balance_minor = 7_777_700
                existing_manual_today.source = "manual_verified"
            else:
                db.add(
                    BalanceSnapshot(
                        account_id=a_manual,
                        snapshot_date=today,
                        balance_minor=7_777_700,
                        source="manual_verified",
                    )
                )

            db.add_all(
                [
                    BalanceSnapshot(account_id=a_drop, snapshot_date=yest, balance_minor=10_000_000, source="manual"),
                    BalanceSnapshot(account_id=a_outflow, snapshot_date=yest, balance_minor=10_000_000, source="manual"),
                    BalanceSnapshot(account_id=l_spike, snapshot_date=yest, balance_minor=1_000_000, source="manual"),
                    BalanceSnapshot(account_id=a_manual, snapshot_date=yest, balance_minor=10_000_000, source="manual"),
                    Transaction(
                        household_id=user.household_id,
                        account_id=a_outflow,
                        idempotency_fingerprint="fp-out-1",
                        posted_date=yest,
                        amount_minor=-5_000_000,
                        merchant_raw="WIRE OUT",
                        merchant_normalized="Wire Out",
                        description_raw="WIRE TRANSFER OUT",
                        status="posted",
                    ),
                ]
            )
            db.commit()

            accounts = list(db.scalars(select(Account).where(Account.household_id == user.household_id)))
            h_sums = _holdings_sum_by_account(db, [a.id for a in accounts])
            eff, anomalies = _guarded_today_account_balances(db, accounts, h_sums)

            assert eff[a_drop] == 10_000_000
            assert eff[a_outflow] == 5_000_000
            assert eff[l_spike] == 1_000_000
            assert eff[a_manual] == 7_777_700

            dirs = {a["account_id"]: a["direction"] for a in anomalies}
            assert dirs == {a_drop: "asset_drop", l_spike: "liability_spike"}
