"""v2.24.0 tests: First-Principles Finance System Audit Engine & GET /api/v1/system/finance-audit."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.finance_audit_service import run_first_principles_audit
from tests.conftest import init_and_get_csrf


def test_finance_audit_passes_all_12_checks_on_healthy_vault(tmp_path: Path) -> None:
    """Healthy synthetic vault passes all 12 first-principles checks via service and GET /api/v1/system/finance-audit."""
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
                "current_balance_minor": 2_500_000,
                "visibility": "household",
            },
        ).json()["id"]

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="400.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=10_000_000,
                    cost_basis_minor=8_000_000,
                    quote_source="manual",
                )
            )
            db.commit()

        res = c.get("/api/v1/system/finance-audit?scope=household")
        assert res.status_code == 200, res.text
        body = res.json()
        assert body["overall_status"] == "pass"
        assert body["fail_count"] == 0
        assert body["warn_count"] == 0
        assert body["passed_count"] == 13
        assert body["score_pct"] == 100.0
        assert len(body["checks"]) == 13
        assert chk_id != brok_id


def test_finance_audit_flags_zeroed_investment_balance_and_unexplained_cliff(tmp_path: Path) -> None:
    """Injected zeroed investment balance with holdings and unexplained cliff are accurately flagged."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        zero_inv_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Zeroed Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        cliff_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Cliff Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VOO", name="Vanguard S&P 500 ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=zero_inv_id,
                    security_id=sec.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="500.0000",
                    market_value_minor=5_000_000,
                    quote_source="manual",
                )
            )
            # Inject prior healthy snapshot then crash live balance to $5 on cliff_id
            db.add(
                BalanceSnapshot(
                    account_id=cliff_id,
                    snapshot_date=date.today() - timedelta(days=3),
                    balance_minor=50_000_000,
                    source="plaid",
                )
            )
            cliff_acc = db.get(Account, cliff_id)
            assert cliff_acc is not None
            cliff_acc.current_balance_minor = 500
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")
            audit = run_first_principles_audit(db, vctx, scope="household")
            by_id = {ch["id"]: ch for ch in audit["checks"]}

            assert audit["overall_status"] == "fail"
            assert audit["fail_count"] >= 1
            assert by_id["nw_no_zeroed_investment_accounts"]["status"] == "fail"
            assert by_id["nw_cliff_stability"]["status"] == "warn"
