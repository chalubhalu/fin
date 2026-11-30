"""v2.10.3 tests: Protect live account balances from document uploads & ingest RSU/investment transactions."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Category, InstitutionConnection, PortfolioStatement, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.document_pipeline import route_uploaded_document
from app.services.statement_scanner import StatementPreviewStore, commit_statement_preview
from tests.conftest import init_and_get_csrf


def test_rsu_csv_ingest_and_plaid_balance_guard(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2103_rsu", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            conn = InstitutionConnection(
                household_id=user.household_id,
                owner_user_id=user.id,
                institution_id="schwab",
                connector_type="plaid",
                display_name="Charles Schwab",
                encrypted_credentials_blob=b"enc",
                nonce=b"nonce1234567",
            )
            db.add(conn)
            db.flush()

            inv_acc = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                institution_id="schwab",
                name="Schwab Equity Award Center",
                account_class="investment",
                account_subtype="brokerage",
                is_liability=False,
                current_balance_minor=150_000_00,
                currency="USD",
                visibility="household",
            )
            db.add(inv_acc)
            db.flush()

            ctx = ViewerContext(
                household_id=user.household_id,
                user_id=user.id,
                session_id="test-session",
            )

            csv_text = (
                "Date,Action,Symbol,Quantity,Price,Amount\n"
                "03/15/2026,Lapse,ACME,50,$180.00,$0.00\n"
                "03/16/2026,Sell,ACME,20,$182.00,$3640.00\n"
            )
            routed, clarifications, summary = route_uploaded_document(
                db,
                ctx,
                category="portfolio_statements",
                filename="schwab_eac_rsu_2026.csv",
                content_bytes=csv_text.encode("utf-8"),
                extracted_text=csv_text,
                document_date="2026-03-31",
                linked_account_id=inv_acc.id,
            )
            db.commit()

            assert "transactions" in routed
            assert summary.get("ingested_txns") == 1
            assert not clarifications

            db.refresh(inv_acc)
            assert inv_acc.current_balance_minor == 150_000_00

            stmts = list(db.scalars(select(PortfolioStatement).where(PortfolioStatement.account_id == inv_acc.id)))
            assert stmts == []

            snaps = list(db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == inv_acc.id)))
            assert snaps == []

            txs = list(db.scalars(select(Transaction).where(Transaction.account_id == inv_acc.id)))
            assert len(txs) == 1
            tx = txs[0]
            assert tx.amount_minor == 50 * 180_00  # 50 * $180.00 = $9,000.00
            assert "Lapse" in (tx.description_raw or "")
            cat = db.scalar(select(Category).where(Category.id == tx.category_id))
            assert cat is not None
            assert cat.name == "RSU / Equity Vesting"


def test_bank_statement_zero_ending_balance_preserves_plaid_balance(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2103_bank", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            conn = InstitutionConnection(
                household_id=user.household_id,
                owner_user_id=user.id,
                institution_id="chase",
                connector_type="plaid",
                display_name="Chase",
                encrypted_credentials_blob=b"enc",
                nonce=b"nonce1234567",
            )
            db.add(conn)
            db.flush()

            chk_acc = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                institution_id="chase",
                name="Chase Checking",
                account_class="depository",
                account_subtype="checking",
                is_liability=False,
                current_balance_minor=2_500_000,  # $25,000.00
                currency="USD",
                visibility="household",
            )
            db.add(chk_acc)
            db.flush()

            ctx = ViewerContext(
                household_id=user.household_id,
                user_id=user.id,
                session_id="test-session",
            )

            stmt_text = (
                "Chase Checking Statement\n"
                "Statement Date: 2026-03-31\n"
                "Ending Balance: $0.00\n"
                "2026-03-10 COFFEE SHOP -5.50\n"
            )
            routed, _clarifications, _summary = route_uploaded_document(
                db,
                ctx,
                category="bank_credit_statements",
                filename="chase_checking_march.pdf",
                content_bytes=b"",
                extracted_text=stmt_text,
                document_date="2026-03-31",
                linked_account_id=chk_acc.id,
            )
            db.commit()

            assert "transactions" in routed
            db.refresh(chk_acc)
            assert chk_acc.current_balance_minor == 2_500_000

            snaps = list(db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == chk_acc.id)))
            assert all(s.balance_minor != 0 for s in snaps)


def test_commit_statement_preview_preserves_live_balance(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2103_preview", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            conn = InstitutionConnection(
                household_id=user.household_id,
                owner_user_id=user.id,
                institution_id="chase",
                connector_type="plaid",
                display_name="Chase",
                encrypted_credentials_blob=b"enc",
                nonce=b"nonce1234567",
            )
            db.add(conn)
            db.flush()

            acc = Account(
                household_id=user.household_id,
                owner_user_id=user.id,
                connection_id=conn.id,
                institution_id="chase",
                name="Chase Sapphire",
                account_class="depository",
                account_subtype="checking",
                is_liability=False,
                current_balance_minor=1_200_000,
                currency="USD",
                visibility="household",
            )
            db.add(acc)
            db.flush()

            ctx = ViewerContext(
                household_id=user.household_id,
                user_id=user.id,
                session_id="test-session",
            )

            store = StatementPreviewStore()
            token = "tok_v2103_zero"
            store.put(
                user.id,
                {
                    "preview_token": token,
                    "filename": "stmt_zero.pdf",
                    "statement_kind": "bank",
                    "statement_date": "2026-03-31",
                    "ending_balance_minor": 0,
                    "transactions": [],
                    "holdings": [],
                },
            )
            commit_statement_preview(
                db,
                store,
                ctx,
                acc,
                token,
            )
            db.commit()

            db.refresh(acc)
            assert acc.current_balance_minor == 1_200_000
            snaps = list(db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == acc.id)))
            assert snaps == []
