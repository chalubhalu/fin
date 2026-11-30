"""v2.20.0 tests: One-click my529 / Plaid error fix (switch-to-statement), non-OAuth 2FA batch sync cooldown, and error normalization."""

from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, InstitutionConnection, Transaction, User
from app.errors import ApiError
from app.main import create_app
from tests.conftest import init_and_get_csrf


class _DummyPlaidTransport:
    def __init__(self, error_exc: Exception | None = None) -> None:
        self.calls: list[str] = []
        self.error_exc = error_exc

    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.calls.append(path)
        if self.error_exc is not None:
            raise self.error_exc
        return {"accounts": []}


def _seed_my529_plaid_connection(app: Any, *, status: str = "error", last_synced_at: str | None = None) -> tuple[str, str]:
    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        hh = user.household_id

        conn = InstitutionConnection(
            household_id=hh,
            owner_user_id=user.id,
            institution_id="my529",
            connector_type="plaid",
            display_name="my529 College Savings",
            status=status,
            status_message="the login details of this item have changed",
            encrypted_credentials_blob=b"dummy-blob",
            nonce=b"dummy-nonce-12",
            last_synced_at=last_synced_at,
        )
        db.add(conn)
        db.flush()

        acc = Account(
            household_id=hh,
            owner_user_id=user.id,
            connection_id=conn.id,
            institution_id="my529",
            name="my529 Plan",
            account_class="investment",
            account_subtype="529",
            current_balance_minor=1_500_000,
            currency="USD",
            visibility="household",
            ownership_scope="individual",
            is_active=True,
            is_hidden=False,
        )
        db.add(acc)
        db.flush()

        db.add(
            Transaction(
                household_id=hh,
                account_id=acc.id,
                idempotency_fingerprint="fp_my529_hist_1",
                posted_date=date(2026, 10, 15),
                amount_minor=50_000,
                currency="USD",
                status="posted",
                merchant_raw="ACH Contribution",
                merchant_normalized="ACH Contribution",
                description_raw="ACH Contribution",
            )
        )
        db.commit()
        return conn.id, acc.id


def test_switch_my529_plaid_connection_to_statement_preserves_accounts_and_history(tmp_path: Path) -> None:
    """POST /api/v1/connections/{id}/switch-to-statement converts my529 Plaid error/needs_reauth to csv_upload + healthy without losing balances or txns."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        conn_id, acc_id = _seed_my529_plaid_connection(app, status="error")

        res = c.post(f"/api/v1/connections/{conn_id}/switch-to-statement", headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.text
        conn_dto = res.json()["connection"]
        assert conn_dto["connector_type"] == "csv_upload"
        assert conn_dto["status"] == "healthy"
        assert "statements" in (conn_dto["status_message"] or "").lower()

        with Session(app.state.vault_runtime.engine) as db:
            acc = db.get(Account, acc_id)
            assert acc is not None
            assert acc.current_balance_minor == 1_500_000
            txs = list(db.scalars(select(Transaction).where(Transaction.account_id == acc_id)))
            assert len(txs) == 1
            assert txs[0].amount_minor == 50_000


def test_batch_sync_skips_my529_on_cooldown_without_calling_plaid(tmp_path: Path) -> None:
    """POST /api/v1/connections/{id}/sync?batch=true skips my529 when recently synced or in needs_reauth/error."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        now_iso = datetime.now(timezone.utc).isoformat()
        conn_id, _ = _seed_my529_plaid_connection(app, status="healthy", last_synced_at=now_iso)

        dummy = _DummyPlaidTransport()
        app.state.plaid_transport = dummy

        res = c.post(f"/api/v1/connections/{conn_id}/sync?batch=true", headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["status"] == "skipped_cooldown"
        assert dummy.calls == []


def test_plaid_reauth_error_message_normalizes_to_needs_reauth_never_error(tmp_path: Path, monkeypatch: Any) -> None:
    """Any Plaid error mentioning 'login details' / 'update mode' / 'mfa' sets conn.status = 'needs_reauth' (never stuck in 'error')."""
    from app.services import plaid_service

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        conn_id, _ = _seed_my529_plaid_connection(app, status="healthy", last_synced_at=None)

        monkeypatch.setattr(
            plaid_service,
            "decrypt_connection_secret",
            lambda *a, **kw: {"access_token": "tok-123", "env": "sandbox"},
        )
        monkeypatch.setattr(
            plaid_service,
            "load_plaid_credentials",
            lambda *a, **kw: {"env": "sandbox", "client_id": "cid", "secret": "sec"},
        )
        app.state.plaid_transport = _DummyPlaidTransport(
            error_exc=ApiError(
                "CONNECTOR_ERROR",
                "Plaid error: the login details of this item have changed; send user through update mode",
                status_code=502,
            )
        )

        res = c.post(f"/api/v1/connections/{conn_id}/sync", headers={"X-CSRF-Token": csrf})
        assert res.status_code == 200, res.text
        assert res.json()["status"] == "needs_reauth"

        with Session(app.state.vault_runtime.engine) as db:
            conn = db.get(InstitutionConnection, conn_id)
            assert conn is not None
            assert conn.status == "needs_reauth"
