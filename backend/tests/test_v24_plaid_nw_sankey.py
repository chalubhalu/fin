"""v2.4.0 tests: Plaid Update Mode capability/INVALID_FIELD fallback, 1D/5Y Net Worth accuracy, <10% Sankey, and multi-hop savings flows."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_plaid_update_mode_preflight_and_invalid_field_fallback(tmp_path: Path) -> None:
    class VanguardUpdateTransport:
        def __init__(self, fail_once_with_invalid_field: bool = False) -> None:
            self.fail_once = fail_once_with_invalid_field
            self.link_payloads: list[dict[str, Any]] = []

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-vanguard", "item_id": "item-van-1"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "van_1",
                            "name": "Vanguard Brokerage",
                            "mask": "5555",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 50000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/item/get":
                if self.fail_once:
                    raise ApiError("CONNECTOR_ERROR", "item/get skipped in fallback test", status_code=502)
                return {
                    "item": {
                        "institution_id": "ins_115",
                        "available_products": ["investments"],
                        "billed_products": ["transactions"],
                        "consented_products": [],
                    }
                }
            if path == "/institutions/get_by_id":
                return {"institution": {"institution_id": "ins_115", "name": "Vanguard", "products": ["investments", "transactions"]}}
            if path == "/link/token/create":
                self.link_payloads.append(dict(payload))
                if self.fail_once and "liabilities" in (payload.get("additional_consented_products") or []):
                    self.fail_once = False
                    raise ApiError("CONNECTOR_ERROR", "Plaid error (INVALID_FIELD): Update mode: liabilities not supported by Vanguard", status_code=502)
                return {"link_token": "link-van-update-ok", "expiration": "2026-12-31T00:00:00Z"}
            return {}

    # 1. Pre-flight capability intersection keeps only ["investments"]
    settings = Settings(data_dir=tmp_path / "v24_upd_1", deployment_mode="local")
    app = create_app(settings)
    t1 = VanguardUpdateTransport(fail_once_with_invalid_field=False)
    app.state.plaid_transport = t1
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
            json={"public_token": "pub-van", "institution_name": "Vanguard", "institution_id": "ins_115"},
        ).json()
        conn_id = ex["connection"]["id"]
        c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "van_1", "action": "create_new", "visibility": "household"}]},
        )

        lt = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id, "products": ["investments", "liabilities"]},
        )
        assert lt.status_code == 200, lt.text
        assert lt.json()["link_token"] == "link-van-update-ok"
        assert t1.link_payloads[-1]["additional_consented_products"] == ["investments"]

    # 2. INVALID_FIELD retry fallback strips offending "liabilities" and retries cleanly
    settings2 = Settings(data_dir=tmp_path / "v24_upd_2", deployment_mode="local")
    app2 = create_app(settings2)
    t2 = VanguardUpdateTransport(fail_once_with_invalid_field=True)
    app2.state.plaid_transport = t2
    with TestClient(app2, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-van", "institution_name": "Vanguard", "institution_id": "ins_115"},
        ).json()
        conn_id = ex["connection"]["id"]
        lt = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id, "products": ["investments", "liabilities"]},
        )
        assert lt.status_code == 200, lt.text
        assert lt.json()["link_token"] == "link-van-update-ok"
        assert len(t2.link_payloads) == 2
        assert t2.link_payloads[-1]["additional_consented_products"] == ["investments"]


def test_1d_with_wealth_start_date_and_5y_investment_not_zero_or_tx_corrupted(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v24_nw", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        inv = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,  # $100,000
                "visibility": "household",
            },
        ).json()

        # Insert a plaid_inv:* transaction directly to verify it does NOT corrupt investment balance
        engine = app.state.vault_runtime.engine
        today = date.today()
        with engine.begin() as conn:
            hh_id = conn.exec_driver_sql("SELECT household_id FROM accounts WHERE id = ?", (inv["id"],)).scalar_one()
            conn.exec_driver_sql(
                """
                INSERT INTO transactions (
                    id, household_id, account_id, external_tx_id, idempotency_fingerprint,
                    posted_date, amount_minor, currency, status, merchant_raw, merchant_normalized,
                    description_raw, notes, is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, created_at
                ) VALUES (
                    'tx-inv-1', ?, ?, 'plaid_inv:itx_99', 'plaid_inv:itx_99',
                    ?, 5000000, 'USD', 'posted', 'RSU Vest', 'RSU Vest', 'RSU Vest', '',
                    1, 0, 0, 0, '2026-11-28T00:00:00Z'
                )
                """,
                (hh_id, inv["id"], (today - timedelta(days=5)).isoformat()),
            )

        # 5Y without wealth_start_date must NOT drop snapshot-less investment account to 0
        h5y = c.get("/api/v1/net-worth/history?range=5Y").json()["points"]
        assert len(h5y) >= 2
        assert all(p["net_worth_minor"] == 10_000_000 for p in h5y)

        # Set wealth_start_date and verify 1D returns >= 2 points
        c.put(
            "/api/v1/net-worth/settings",
            headers={"X-CSRF-Token": csrf},
            json={"wealth_start_date": "2022-01-01", "starting_net_worth_minor": 2_000_000},
        )
        h1d = c.get("/api/v1/net-worth/history?range=1D").json()["points"]
        assert len(h1d) >= 2
        assert h1d[-1]["date"][:10] == today.isoformat()
        assert h1d[-1]["net_worth_minor"] == 10_000_000


def test_sankey_dynamic_elevation_and_multi_hop_final_destination_savings(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v24_sankey_multihop", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        sfcu_chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "stanford_fcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()
        sfcu_sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "stanford_fcu",
                "name": "SFCU Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()
        rh_sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_banking",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()
        rh_brk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()

        today = date.today()
        month_str = today.strftime("%Y-%m")
        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            hh_id = conn.exec_driver_sql("SELECT household_id FROM accounts WHERE id = ?", (sfcu_chk["id"],)).scalar_one()
            # Create categories: Salary, Groceries, Rent, Charity (unmapped large -> elevated), Postage (tiny <10% -> Other Expenses)
            for cid, cname, cgrp in [
                ("c-sal", "Salary", "income"),
                ("c-rent", "Rent", "expense"),
                ("c-groc", "Groceries", "expense"),
                ("c-char", "Charity", "expense"),
                ("c-post", "Postage", "expense"),
                ("c-xfer", "Transfer", "expense"),
            ]:
                conn.exec_driver_sql(
                    "INSERT INTO categories (id, household_id, name, group_type, color, is_system) VALUES (?, ?, ?, ?, '#64748B', 0)",
                    (cid, hh_id, cname, cgrp),
                )

            d1 = f"{month_str}-02"
            d2 = f"{month_str}-03"
            d3 = f"{month_str}-04"
            tx_rows = [
                # Income $15,000 + expenses ($3,000 Rent, $1,000 Groceries, $1,500 Charity, $100 Postage) -> net savings = $9,400
                ("tx-sal", sfcu_chk["id"], d1, 1_500_000, "c-sal", "ACME PAYROLL", 0),
                ("tx-rent", sfcu_chk["id"], d1, -300_000, "c-rent", "RENT", 0),
                ("tx-groc", sfcu_chk["id"], d1, -100_000, "c-groc", "WHOLE FOODS", 0),
                ("tx-char", sfcu_chk["id"], d1, -150_000, "c-char", "CHARITY DONATION", 0),
                ("tx-post", sfcu_chk["id"], d1, -10_000, "c-post", "USPS POSTAGE", 0),
                # Multi-hop transfer chain: SFCU Checking -$5k -> SFCU Savings +$5k/-$5k -> Robinhood Savings +$5k/-$5k -> Robinhood Brokerage
                ("tx-h1-out", sfcu_chk["id"], d1, -500_000, "c-xfer", "XFER TO SFCU SAVINGS", 1),
                ("tx-h1-in", sfcu_sav["id"], d1, 500_000, "c-xfer", "XFER FROM SFCU CHECKING", 1),
                ("tx-h2-out", sfcu_sav["id"], d2, -500_000, "c-xfer", "XFER TO ROBINHOOD SAVINGS", 1),
                ("tx-h2-in", rh_sav["id"], d2, 500_000, "c-xfer", "XFER FROM SFCU SAVINGS", 1),
                ("tx-h3-out", rh_sav["id"], d3, -500_000, "c-xfer", "ROBINHOOD BROKERAGE INVEST", 1),
            ]
            for tid, aid, pdate, amt, cid, desc, xfer in tx_rows:
                conn.exec_driver_sql(
                    """
                    INSERT INTO transactions (
                        id, household_id, account_id, idempotency_fingerprint, posted_date, amount_minor, currency, status,
                        merchant_raw, merchant_normalized, description_raw, notes, category_id,
                        is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'USD', 'posted', ?, ?, ?, '', ?, ?, 0, 0, 0, '2026-11-28T00:00:00Z')
                    """,
                    (tid, hh_id, aid, tid, pdate, amt, desc, desc, desc, cid, xfer),
                )

        # Run match-transfers so SFCU Checking <-> SFCU Savings <-> Robinhood Savings get paired!
        mt = c.post("/api/v1/transactions/match-transfers", headers={"X-CSRF-Token": csrf})
        assert mt.status_code == 200

        sankey = c.get(f"/api/v1/cashflow/summary?month={month_str}").json()
        nodes = sankey["sankey_nodes"]
        links = sankey["sankey_links"]

        # 1. Other Expenses < 10% of total spend ($100 / $5,600 = 1.8%) and has ZERO Level 3 children
        other_node = next((n for n in nodes if n["label"] == "Other Expenses"), None)
        assert other_node is not None
        assert other_node["amount_minor"] * 10 < sankey["expense_minor"]
        assert not any(l["source"] == other_node["id"] for l in links)

        # 2. Multi-hop transfer attributes $5,000 to Robinhood Brokerage, $0 to pass-through SFCU Savings / Robinhood Savings
        sav_labels = {n["label"]: n["amount_minor"] for n in nodes if n["level"] == 3 and any(l["source"] == "out-savings" and l["target"] == n["id"] for l in links)}
        assert sav_labels.get("Robinhood Brokerage") == 500_000
        assert "SFCU Savings" not in sav_labels
        assert "Robinhood Savings" not in sav_labels
