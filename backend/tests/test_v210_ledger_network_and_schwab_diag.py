"""v2.10.0 tests: Schwab /investments/transactions/get pagination + zero-PII diagnostics + Double-Entry Ledger Network."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_plaid_investments_transactions_pagination_and_ytd_dividends(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    today = date.today()
    page_0_txns = [
        {
            "investment_transaction_id": f"itx_buy_{i}",
            "account_id": "schwab_1",
            "security_id": "sec_voo",
            "date": today.isoformat(),
            "name": "Buy VOO",
            "type": "buy",
            "subtype": "buy",
            "amount": 100.00,
            "quantity": 0.2,
            "price": 500.00,
        }
        for i in range(99)
    ] + [
        {
            "investment_transaction_id": "itx_div_p1",
            "account_id": "schwab_1",
            "security_id": "sec_voo",
            "date": today.isoformat(),
            "name": "Qualified Dividend VOO",
            "type": "cash",
            "subtype": "dividend",
            "amount": -250.00,
        }
    ]
    page_1_txns = [
        {
            "investment_transaction_id": "itx_rsu_p2",
            "account_id": "schwab_1",
            "security_id": "sec_googl",
            "date": today.isoformat(),
            "name": "Stock Plan Activity",
            "type": "transfer",
            "subtype": "stock distribution",
            "amount": 0,
            "quantity": 40,
            "price": 180.00,
        },
        {
            "investment_transaction_id": "itx_div_p2",
            "account_id": "schwab_1",
            "security_id": "sec_voo",
            "date": today.isoformat(),
            "name": "Qualified Dividend VOO",
            "type": "cash",
            "subtype": "dividend",
            "amount": -150.00,
        },
    ]

    class PaginatedSchwabTransport:
        def __init__(self) -> None:
            self.offsets: list[int] = []

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-schwab-pag", "item_id": "item-schwab-pag"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "schwab_1",
                            "name": "Charles Schwab EAC",
                            "mask": "9876",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 15000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/investments/holdings/get":
                return {
                    "securities": [{"security_id": "sec_googl", "ticker_symbol": "GOOGL", "name": "Alphabet Inc", "close_price": 180.00}],
                    "holdings": [{"account_id": "schwab_1", "security_id": "sec_googl", "quantity": 40, "institution_value": 7200.00, "cost_basis": 7200.00}],
                }
            if path == "/investments/transactions/get":
                offset = int((payload.get("options") or {}).get("offset") or 0)
                self.offsets.append(offset)
                if offset == 0:
                    return {
                        "total_investment_transactions": 102,
                        "securities": [{"security_id": "sec_voo", "ticker_symbol": "VOO", "name": "Vanguard S&P 500"}],
                        "investment_transactions": page_0_txns,
                    }
                return {
                    "total_investment_transactions": 102,
                    "securities": [{"security_id": "sec_googl", "ticker_symbol": "GOOGL", "name": "Alphabet Inc", "close_price": 180.00}],
                    "investment_transactions": page_1_txns,
                }
            return {}

    transport = PaginatedSchwabTransport()
    settings = Settings(data_dir=tmp_path / "v210_pag", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = transport

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-schwab", "institution_name": "Charles Schwab", "institution_id": "schwab"},
        ).json()
        conn_id = ex["connection"]["id"]

        with caplog.at_level(logging.INFO, logger="app.services.plaid_service"):
            fin = c.post(
                f"/api/v1/plaid/connections/{conn_id}/finalize",
                headers={"X-CSRF-Token": csrf},
                json={"mappings": [{"plaid_account_id": "schwab_1", "action": "create_new", "visibility": "household"}]},
            )
        assert fin.status_code == 200, fin.text
        sr = fin.json()["sync_result"]
        assert transport.offsets == [0, 100]
        assert sr["inv_txns_raw"] == 102
        assert sr["inv_txns_synced"] == 1

        # Page 2 RSU vest ($7,200) ingested cleanly; page 1 Buys skipped
        txs = c.get("/api/v1/transactions").json()["items"]
        assert len(txs) == 1
        assert txs[0]["description_raw"] == "Stock Plan Activity"
        assert txs[0]["amount_minor"] == 720_000

        # YTD dividends aggregated across both pages ($250 + $150 = $400)
        from sqlalchemy import text

        assert app.state.vault_runtime.engine is not None
        with app.state.vault_runtime.engine.begin() as conn:
            div_minor = conn.execute(text("SELECT dividends_minor FROM portfolio_statements LIMIT 1")).scalar_one()
        assert div_minor == 40_000

        # Connection status message surfaces inv txns count
        conns = c.get("/api/v1/connections").json()["connections"]
        assert "1 inv txns" in conns[0]["status_message"]

        # Zero-PII structured log emitted
        assert any(
            "plaid.sync" in r.message and "inv_txns_raw=102" in r.message and "inv_txns_saved=1" in r.message and "inv_trades_skipped=99" in r.message
            for r in caplog.records
        )


def test_plaid_inv_txns_additional_consent_error_logged_and_flagged(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    class ConsentErrTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-consent-err", "item_id": "item-consent-err"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "schwab_c1",
                            "name": "Charles Schwab",
                            "mask": "1111",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 5000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/investments/transactions/get":
                raise ApiError("PLAID_ERROR", "ADDITIONAL_CONSENT_REQUIRED for investments transactions", status_code=400)
            return {}

    settings = Settings(data_dir=tmp_path / "v210_consent_err", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = ConsentErrTransport()

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-schwab", "institution_name": "Charles Schwab", "institution_id": "schwab"},
        ).json()
        conn_id = ex["connection"]["id"]

        with caplog.at_level(logging.INFO, logger="app.services.plaid_service"):
            fin = c.post(
                f"/api/v1/plaid/connections/{conn_id}/finalize",
                headers={"X-CSRF-Token": csrf},
                json={"mappings": [{"plaid_account_id": "schwab_c1", "action": "create_new", "visibility": "household"}]},
            )
        assert fin.status_code == 200, fin.text
        assert fin.json()["sync_result"]["investments_consent_needed"] is True
        assert any("plaid.sync" in r.message and "ADDITIONAL_CONSENT_REQUIRED" in r.message for r in caplog.records)


def test_ledger_network_double_entry_reconciliation_and_gaps(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v210_ledger_net", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        def _mk_acc(payload: dict[str, Any]) -> dict[str, Any]:
            r = c.post("/api/v1/accounts/manual", headers={"X-CSRF-Token": csrf}, json=payload)
            assert r.status_code == 201, r.text
            return r.json()

        chk = _mk_acc(
            {
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
            }
        )
        cc = _mk_acc(
            {
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 100_000,
            }
        )
        brk = _mk_acc(
            {
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 500_000,
            }
        )
        bal_only = _mk_acc(
            {
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
            }
        )

        # Opening snapshots on 2026-07-01 & Closing snapshots on 2026-07-31:
        # Checking: $10,000 -> +$5,000 Payroll - $1,500 Chase CC payment - $1,000 Robinhood transfer = $12,500 (delta = +$2,500)
        # Chase CC: $2,000 debt -> -$1,500 payment + $500 dining spend = $1,000 debt (liab delta = opening - closing = +$1,000 == +$1,500 - $500)
        for acc_id, dt, bal in (
            (chk["id"], "2026-07-01", 1_000_000),
            (chk["id"], "2026-07-31", 1_250_000),
            (cc["id"], "2026-07-01", 200_000),
            (cc["id"], "2026-07-31", 100_000),
        ):
            r = c.post(
                f"/api/v1/accounts/{acc_id}/snapshots",
                headers={"X-CSRF-Token": csrf},
                json={"snapshot_date": dt, "balance_minor": bal},
            )
            assert r.status_code in (200, 201), r.text

        def _post_csv(acc_id: str, csv_text: str) -> None:
            prev = c.post(
                "/api/v1/imports/preview",
                headers={"X-CSRF-Token": csrf},
                files={"file": ("txs.csv", csv_text.encode("utf-8"), "text/csv")},
                data={"account_id": acc_id, "preset_id": "stanford_fcu"},
            )
            assert prev.status_code == 200, prev.text
            commit = c.post(
                "/api/v1/imports/commit",
                headers={"X-CSRF-Token": csrf},
                json={"preview_token": prev.json()["preview_token"]},
            )
            assert commit.status_code == 201, commit.text

        _post_csv(
            chk["id"],
            "Date,Description,Amount\n"
            "2026-07-05,GUSTO PAYROLL DIRECT DEP,5000.00\n"
            "2026-07-10,CHASE CARD PAYMENT,-1500.00\n"
            "2026-07-15,ROBINHOOD SECURITIES TRANSFER,-1000.00\n",
        )
        _post_csv(
            cc["id"],
            "Date,Description,Amount\n"
            "2026-07-12,PAYMENT THANK YOU,1500.00\n"
            "2026-07-18,BISTRO DINING,-500.00\n",
        )
        # Equity BUY on Robinhood Brokerage (must be excluded and counted in equity_trades_excluded_count)
        _post_csv(
            brk["id"],
            "Date,Description,Amount\n"
            "2026-07-20,Buy GOOGL,-1000.00\n",
        )

        # Pair Checking <-> Chase CC ($1,500)
        m_res = c.post("/api/v1/transactions/match-transfers", headers={"X-CSRF-Token": csrf})
        assert m_res.status_code == 200
        assert m_res.json()["matched_pairs"] == 1

        res = c.get("/api/v1/cashflow/ledger-network?scope=household&month=2026-07&months=1")
        assert res.status_code == 200, res.text
        data = res.json()

        nodes_by_id = {n["id"]: n for n in data["nodes"]}
        chk_node = nodes_by_id[f"int:{chk['id']}"]
        cc_node = nodes_by_id[f"int:{cc['id']}"]
        bal_node = nodes_by_id[f"int:{bal_only['id']}"]

        # Exact double-entry identity: variance_minor == 0 on both Checking and Chase CC
        assert chk_node["variance_minor"] == 0
        assert chk_node["ledger_coverage"] == "full"
        assert cc_node["variance_minor"] == 0
        assert cc_node["ledger_coverage"] == "full"

        # Balance-only account flagged
        assert bal_node["ledger_coverage"] == "balance_only"
        assert bal_node["tx_count"] == 0

        # Edges include internal_paired (Checking -> CC $1,500) and internal_one_sided (Checking -> Robinhood $1,000)
        assert any(
            e["edge_kind"] == "internal_paired" and e["reconciled"] is True and e["amount_minor"] == 150_000
            for e in data["edges"]
        )
        assert any(
            e["edge_kind"] == "internal_one_sided"
            and e["reconciled"] is False
            and e["amount_minor"] == 100_000
            and e["target_id"] == f"int:{brk['id']}"
            for e in data["edges"]
        )

        rec = data["reconciliation"]
        assert rec["external_inflows_minor"] == 500_000
        assert rec["external_outflows_minor"] == 50_000
        assert rec["internal_paired_volume_minor"] == 150_000
        assert rec["unmatched_transfer_gap_minor"] == 100_000
        assert rec["total_depository_credit_variance_minor"] == 0
        assert rec["accounts_balance_only"] == 2  # Robinhood (BUY excluded -> 0 txs) + my529
        assert rec["equity_trades_excluded_count"] == 1
        assert rec["is_balanced"] is False
