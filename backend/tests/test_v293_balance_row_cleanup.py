"""v2.9.3 tests: PDF statement balance-row & running-balance mis-ingestion fix + self-healing cleanup."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_text_pdf(lines: list[str]) -> bytes:
    """Build a minimal valid single-page PDF readable by pdfplumber."""
    y = 740
    ops = ["BT", "/F1 10 Tf"]
    for ln in lines:
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"1 0 0 1 50 {y} Tm ({esc}) Tj")
        y -= 16
    ops.append("ET")
    stream_bytes = "\n".join(ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(out)


def test_robinhood_pdf_statement_skips_balance_rows_and_ignores_running_balance(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v293_pdf", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        rh_sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 4_500_000,
            },
        ).json()

        pdf_bytes = _build_text_pdf(
            [
                "Robinhood Checking & Savings Statement",
                "Statement Period: 10/01/2026 - 10/31/2026",
                "10/01/2026 Beginning Balance $45,000.00",
                "10/10/2026 ACH Transfer -$5,000.00 $40,000.00",
                "10/20/2026 Direct Deposit +$8,000.00 $48,000.00",
                "10/31/2026 Ending Balance $48,000.00",
            ]
        )

        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("robinhood_oct_2026.pdf", pdf_bytes, "application/pdf")},
            data={
                "category": "bank_credit_statements",
                "title": "Robinhood Savings Oct 2026",
                "document_date": "2026-10-31",
                "account_id": rh_sav["id"],
            },
        )
        assert up.status_code == 201, up.text

        txs = c.get(f"/api/v1/transactions?account_id={rh_sav['id']}").json()["items"]
        assert len(txs) == 2, f"upload={up.json()} txs={txs}"
        tx_by_desc = {t["description_raw"]: t["amount_minor"] for t in txs}
        assert tx_by_desc == {
            "ACH Transfer": -500_000,
            "Direct Deposit": 800_000,
        }

        snaps = c.get(f"/api/v1/accounts/{rh_sav['id']}/snapshots").json()["snapshots"]
        snap_by_date = {s["snapshot_date"]: s["balance_minor"] for s in snaps}
        assert snap_by_date["2026-10-01"] == 4_500_000
        assert snap_by_date["2026-10-31"] == 4_800_000


def test_purge_balance_entry_transactions_cleans_legacy_bad_rows(tmp_path: Path) -> None:
    from sqlalchemy import text
    from app.db.migrate import purge_balance_entry_transactions

    settings = Settings(data_dir=tmp_path / "v293_purge", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 4_800_000,
            },
        ).json()

        # Insert legacy bad rows directly via SQLCipher engine:
        # 1) Beginning Balance pseudo-tx
        # 2) Daily Balance pseudo-tx
        # 3) Swallowed running-balance row ("ACH Transfer -$5,000.00" with amount_minor=4000000)
        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            hh_id = conn.execute(text("SELECT id FROM households LIMIT 1")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO transactions (id, household_id, account_id, external_tx_id, idempotency_fingerprint, "
                    "posted_date, amount_minor, currency, status, merchant_raw, merchant_normalized, description_raw, "
                    "is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, notes, created_at) "
                    "VALUES "
                    "('bad-1', :hh, :aid, NULL, 'fp-bad-1', '2026-10-01', 4500000, 'USD', 'posted', 'Beginning Balance', 'Beginning Balance', 'Beginning Balance', 0, 0, 0, 0, 'Auto-fed from stmt.pdf', '2026-10-01T00:00:00Z'),"
                    "('bad-2', :hh, :aid, NULL, 'fp-bad-2', '2026-10-15', 4000000, 'USD', 'posted', 'Daily Balance', 'Daily Balance', 'Daily Balance', 0, 0, 0, 0, 'Auto-fed from stmt.pdf', '2026-10-15T00:00:00Z'),"
                    "('bad-3', :hh, :aid, NULL, 'fp-bad-3', '2026-10-10', 4000000, 'USD', 'posted', 'ACH Transfer -$5,000.00', 'ACH Transfer -$5,000.00', 'ACH Transfer -$5,000.00', 0, 0, 0, 0, 'Auto-fed from stmt.pdf', '2026-10-10T00:00:00Z'),"
                    "('bad-buy', :hh, :aid, 'plaid_inv:buy_googl_1', 'fp-bad-buy', '2026-10-12', 900000, 'USD', 'posted', 'Buy GOOGL', 'Buy GOOGL', 'Buy GOOGL', 1, 0, 0, 0, '', '2026-10-12T00:00:00Z')"
                ),
                {"hh": hh_id, "aid": acc["id"]},
            )
            cleaned = purge_balance_entry_transactions(conn)
            assert cleaned == 4

        txs = c.get(f"/api/v1/transactions?account_id={acc['id']}").json()["items"]
        assert len(txs) == 1
        assert txs[0]["description_raw"] == "ACH Transfer"
        assert txs[0]["amount_minor"] == -500_000

        snaps = c.get(f"/api/v1/accounts/{acc['id']}/snapshots").json()["snapshots"]
        snap_by_date = {s["snapshot_date"]: s["balance_minor"] for s in snaps}
        assert snap_by_date["2026-10-01"] == 4_500_000
        assert snap_by_date["2026-10-15"] == 4_000_000


def test_robinhood_equity_buy_not_ingested_as_rsu_while_schwab_stock_distribution_still_is(tmp_path: Path) -> None:
    from datetime import date
    from typing import Any

    today = date.today()
    month_str = today.strftime("%Y-%m")

    class MixedInvPlaidTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-mixed-inv", "item_id": "item-mixed-inv"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "rh_brk_1",
                            "name": "Robinhood Brokerage",
                            "mask": "1111",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 5000.00, "iso_currency_code": "USD"},
                        },
                        {
                            "account_id": "schwab_eac_1",
                            "name": "Charles Schwab EAC",
                            "mask": "2222",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 9000.00, "iso_currency_code": "USD"},
                        },
                    ]
                }
            if path == "/investments/transactions/get":
                return {
                    "securities": [
                        {"security_id": "sec_googl", "ticker_symbol": "GOOGL", "name": "Alphabet Inc", "close_price": 180.00}
                    ],
                    "investment_transactions": [
                        {
                            "investment_transaction_id": "itx_rh_buy",
                            "account_id": "rh_brk_1",
                            "security_id": "sec_googl",
                            "date": today.isoformat(),
                            "name": "Buy GOOGL",
                            "type": "buy",
                            "subtype": "buy",
                            "amount": 5000.00,
                            "quantity": 27.77,
                            "price": 180.00,
                        },
                        {
                            "investment_transaction_id": "itx_schwab_rsu",
                            "account_id": "schwab_eac_1",
                            "security_id": "sec_googl",
                            "date": today.isoformat(),
                            "name": "Stock Plan Activity",
                            "type": "transfer",
                            "subtype": "stock distribution",
                            "amount": 0,
                            "quantity": 50,
                            "price": 180.00,
                        },
                    ],
                }
            return {}

    settings = Settings(data_dir=tmp_path / "v293_buy_vs_rsu", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = MixedInvPlaidTransport()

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
            json={"public_token": "pub-mixed", "institution_name": "Charles Schwab", "institution_id": "schwab"},
        ).json()
        conn_id = ex["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={
                "mappings": [
                    {"plaid_account_id": "rh_brk_1", "action": "create_new", "visibility": "household"},
                    {"plaid_account_id": "schwab_eac_1", "action": "create_new", "visibility": "household"},
                ]
            },
        )
        assert fin.status_code == 200, fin.text

        txs = c.get("/api/v1/transactions").json()["items"]
        assert not any(t["description_raw"] == "Buy GOOGL" for t in txs)
        assert any(t["description_raw"] == "Stock Plan Activity" and t["amount_minor"] == 900_000 for t in txs)

        summary = c.get(f"/api/v1/cashflow/summary?scope=household&month={month_str}").json()
        assert summary["income_minor"] == 900_000
        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}
        assert nodes_by_label["RSU / Equity Vesting"]["amount_minor"] == 900_000
        assert nodes_by_label["Charles Schwab EAC"]["amount_minor"] == 900_000
