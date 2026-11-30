"""v2.11.1 tests: Enforce Plaid-first authority for latest balances & transactions (PDF fallback only)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.migrate import purge_pdf_txns_covered_by_plaid
from app.db.models import Account, BalanceSnapshot, InstitutionConnection, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.document_pipeline import route_uploaded_document
from tests.conftest import init_and_get_csrf


def _setup_user_and_conn(db: Session, inst_id: str = "chase") -> tuple[User, InstitutionConnection, ViewerContext]:
    user = db.scalar(select(User).where(User.email == "alex@example.com"))
    assert user is not None
    conn = InstitutionConnection(
        household_id=user.household_id,
        owner_user_id=user.id,
        institution_id=inst_id,
        connector_type="plaid",
        display_name=inst_id.title(),
        encrypted_credentials_blob=b"enc",
        nonce=b"nonce1234567",
    )
    db.add(conn)
    db.flush()
    ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")
    return user, conn, ctx


def test_plaid_zero_balance_not_overwritten_by_pdf(tmp_path: Path) -> None:
    """Test 1: Plaid-linked account with $0 balance + PDF with $500 ending balance -> stays $0."""
    settings = Settings(data_dir=tmp_path / "v2111_t1", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user, conn, ctx = _setup_user_and_conn(db)
            card = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:card_0",
                institution_id="chase",
                name="Chase Paid Off Card",
                account_class="credit",
                account_subtype="credit_card",
                is_liability=True,
                current_balance_minor=0,
                currency="USD",
                visibility="household",
            )
            db.add(card)
            db.flush()

            stmt_text = (
                "Chase Card Statement\n"
                "Statement Date: 2026-10-31\n"
                "Ending Balance: $500.00\n"
            )
            route_uploaded_document(
                db,
                ctx,
                category="bank_credit_statements",
                filename="chase_card_oct.pdf",
                content_bytes=b"",
                extracted_text=stmt_text,
                document_date="2026-10-31",
                linked_account_id=card.id,
            )
            db.commit()
            db.refresh(card)
            assert card.current_balance_minor == 0


def test_plaid_covered_txns_skipped_pre_plaid_ingested(tmp_path: Path) -> None:
    """Test 2: Plaid txns starting 2026-10-15 -> PDF 2026-10-20 skipped, 2026-10-05 ingested."""
    settings = Settings(data_dir=tmp_path / "v2111_t2", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user, conn, ctx = _setup_user_and_conn(db)
            chk = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:chk_1",
                institution_id="chase",
                name="Chase Checking",
                account_class="depository",
                account_subtype="checking",
                is_liability=False,
                current_balance_minor=400_000,
                currency="USD",
                visibility="household",
            )
            db.add(chk)
            db.flush()

            db.add(
                Transaction(
                    household_id=user.household_id,
                    account_id=chk.id,
                    external_tx_id="plaid:tx_oct15",
                    idempotency_fingerprint="fp_plaid_oct15",
                    posted_date=date(2026, 10, 15),
                    amount_minor=-2500,
                    currency="USD",
                    status="posted",
                    merchant_raw="TRADER JOES",
                    merchant_normalized="TRADER JOES",
                    description_raw="TRADER JOES",
                )
            )
            db.flush()

            stmt_text = (
                "Chase Checking Statement\n"
                "Ending Balance: $999.00\n"
                "2026-10-05 PRE PLAID CAFE -12.00\n"
                "2026-10-20 PLAID COVERED GROCERY -45.00\n"
            )
            _routed, _clar, summary = route_uploaded_document(
                db,
                ctx,
                category="bank_credit_statements",
                filename="chase_oct.pdf",
                content_bytes=b"",
                extracted_text=stmt_text,
                document_date="2026-10-31",
                linked_account_id=chk.id,
            )
            db.commit()

            assert summary.get("skipped_plaid_covered_txns") == 1
            assert summary.get("ingested_txns") == 1

            db.refresh(chk)
            assert chk.current_balance_minor == 400_000

            txs = list(db.scalars(select(Transaction).where(Transaction.account_id == chk.id)))
            descs = {t.description_raw for t in txs}
            assert "PRE PLAID CAFE" in descs
            assert "PLAID COVERED GROCERY" not in descs


def test_plaid_balance_only_account_ingests_pdf_txns_preserves_balance(tmp_path: Path) -> None:
    """Test 3: Plaid balance-only account (0 Plaid txns) ingests PDF/CSV txns while keeping Plaid balance."""
    settings = Settings(data_dir=tmp_path / "v2111_t3", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user, conn, ctx = _setup_user_and_conn(db, inst_id="schwab")
            inv = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:schwab_eac",
                institution_id="schwab",
                name="Schwab RSU",
                account_class="investment",
                account_subtype="brokerage",
                is_liability=False,
                current_balance_minor=12_500_000,
                currency="USD",
                visibility="household",
            )
            db.add(inv)
            db.flush()

            csv_text = (
                "Date,Action,Symbol,Quantity,Price,Amount\n"
                "10/10/2026,Lapse,ACME,10,$200.00,$2000.00\n"
            )
            _routed, _clar, summary = route_uploaded_document(
                db,
                ctx,
                category="portfolio_statements",
                filename="schwab_eac.csv",
                content_bytes=csv_text.encode("utf-8"),
                extracted_text=csv_text,
                document_date="2026-10-31",
                linked_account_id=inv.id,
            )
            db.commit()

            assert summary.get("ingested_txns") == 1
            db.refresh(inv)
            assert inv.current_balance_minor == 12_500_000


def test_purge_pdf_txns_covered_by_plaid_removes_overlap(tmp_path: Path) -> None:
    """Test 4: purge_pdf_txns_covered_by_plaid removes overlapping PDF rows >= min_plaid_date."""
    settings = Settings(data_dir=tmp_path / "v2111_t4", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user, conn, _ctx = _setup_user_and_conn(db)
            chk = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:chk_4",
                institution_id="chase",
                name="Chase Checking",
                account_class="depository",
                account_subtype="checking",
                is_liability=False,
                current_balance_minor=300_000,
                currency="USD",
                visibility="household",
            )
            db.add(chk)
            db.flush()

            plaid_tx = Transaction(
                household_id=user.household_id,
                account_id=chk.id,
                external_tx_id="plaid:tx_1",
                idempotency_fingerprint="fp_p1",
                posted_date=date(2026, 10, 15),
                amount_minor=-1000,
                currency="USD",
                status="posted",
                merchant_raw="PLAID COFFEE",
                merchant_normalized="PLAID COFFEE",
                description_raw="PLAID COFFEE",
            )
            pre_pdf = Transaction(
                household_id=user.household_id,
                account_id=chk.id,
                external_tx_id=None,
                idempotency_fingerprint="fp_pdf_pre",
                posted_date=date(2026, 10, 5),
                amount_minor=-1500,
                currency="USD",
                status="posted",
                merchant_raw="PRE PDF",
                merchant_normalized="PRE PDF",
                description_raw="PRE PDF",
                notes="Auto-fed from stmt.pdf (Dining)",
            )
            overlap_pdf = Transaction(
                household_id=user.household_id,
                account_id=chk.id,
                external_tx_id=None,
                idempotency_fingerprint="fp_pdf_overlap",
                posted_date=date(2026, 10, 20),
                amount_minor=-2000,
                currency="USD",
                status="posted",
                merchant_raw="OVERLAP PDF",
                merchant_normalized="OVERLAP PDF",
                description_raw="OVERLAP PDF",
                notes="Auto-fed from stmt.pdf (Dining)",
            )
            db.add_all([plaid_tx, pre_pdf, overlap_pdf])
            db.commit()

        with app.state.vault_runtime.engine.begin() as conn_sql:
            purged = purge_pdf_txns_covered_by_plaid(conn_sql)
            assert purged == 1

        with Session(app.state.vault_runtime.engine) as db:
            p = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == "fp_p1"))
            pre = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == "fp_pdf_pre"))
            ov = db.scalar(select(Transaction).where(Transaction.idempotency_fingerprint == "fp_pdf_overlap"))
            assert p is not None and p.status == "posted"
            assert pre is not None and pre.status == "posted"
            assert ov is not None and ov.status == "removed" and ov.is_excluded_from_cashflow is True


def test_manual_account_pdf_updates_balance_and_ingests_all_txns(tmp_path: Path) -> None:
    """Test 5: Manual (non-Plaid) account + PDF continues updating balance and ingesting all txns."""
    settings = Settings(data_dir=tmp_path / "v2111_t5", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")

            manual_chk = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=None,
                external_account_id=None,
                institution_id="sfcu",
                name="Manual Checking",
                account_class="depository",
                account_subtype="checking",
                is_liability=False,
                current_balance_minor=100_000,
                currency="USD",
                visibility="household",
            )
            db.add(manual_chk)
            db.flush()

            stmt_text = (
                "Manual Checking Statement\n"
                "Ending Balance: $250.00\n"
                "2026-10-18 LOCAL MARKET -30.00\n"
            )
            _routed, _clar, summary = route_uploaded_document(
                db,
                ctx,
                category="bank_credit_statements",
                filename="manual_oct.pdf",
                content_bytes=b"",
                extracted_text=stmt_text,
                document_date="2026-10-31",
                linked_account_id=manual_chk.id,
            )
            db.commit()

            assert summary.get("ingested_txns") == 1
            assert summary.get("skipped_plaid_covered_txns") is None
            db.refresh(manual_chk)
            assert manual_chk.current_balance_minor == 25_000
            snaps = list(db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == manual_chk.id)))
            assert len(snaps) == 1
            assert snaps[0].balance_minor == 25_000


def test_my529_plaid_login_required_message_and_balance_preserved(tmp_path: Path) -> None:
    """my529 ITEM_LOGIN_REQUIRED sets clear non-OAuth 2FA message and preserves existing balance."""
    from app.services.plaid_service import PlaidItemLoginRequired, save_plaid_config, sync_plaid_connection
    from app.security.crypto import encrypt_connection_secret

    class _ReauthTransport:
        def post_json(self, env: str, path: str, payload: dict) -> dict:
            raise PlaidItemLoginRequired("ITEM_LOGIN_REQUIRED")

    settings = Settings(data_dir=tmp_path / "v2111_my529", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        dek = app.state.vault_runtime.dek
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            ctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="test-session")

            save_plaid_config(db, ctx, dek, client_id="cid", secret="sec", env="sandbox")
            conn = InstitutionConnection(
                household_id=user.household_id,
                owner_user_id=user.id,
                institution_id="my529",
                connector_type="plaid",
                display_name="my529",
                encrypted_credentials_blob=b"tmp",
                nonce=b"123456789012",
            )
            db.add(conn)
            db.flush()
            blob, nonce = encrypt_connection_secret(
                dek, conn.id, conn.connector_type, conn.owner_user_id, {"access_token": "tok-my529", "env": "sandbox"}
            )
            conn.encrypted_credentials_blob = blob
            conn.nonce = nonce

            acc = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                external_account_id="plaid:my529_1",
                institution_id="my529",
                name="my529 College Savings",
                account_class="investment",
                account_subtype="529",
                is_liability=False,
                current_balance_minor=4_200_000,
                currency="USD",
                visibility="household",
            )
            db.add(acc)
            db.commit()

            sync_plaid_connection(db=db, ctx=ctx, dek=dek, transport=_ReauthTransport(), conn=conn)
            db.refresh(conn)
            db.refresh(acc)
            assert conn.status == "needs_reauth"
            assert "non-OAuth 2FA" in conn.status_message
            assert acc.current_balance_minor == 4_200_000
