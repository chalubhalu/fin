"""v2.4.1 tests: Portfolio allocation by account type (Taxable Brokerage, Retirement, HSA, 529 / Education, Bank Accounts)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_portfolio_allocation_by_account_type_all_five_buckets(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v241_acct_types", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Taxable Brokerage (Schwab)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Individual Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        )
        # 2. Retirement (Vanguard 401k)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
                "visibility": "household",
            },
        )
        # 3. HSA stored as depository with 0 Holding rows (HealthEquity HSA) -> must still appear in Portfolio + HSA!
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        )
        # 4. 529 / Education with subtype="brokerage" -> must classify as "education" via my529 / 529
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 College Savings",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 3_000_000,
                "visibility": "household",
            },
        )
        # 5. Bank Accounts: Robinhood Savings (depository) with a holding snapshot -> must stay "bank_accounts", NOT "taxable_brokerage"
        rh_sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_banking",
                "name": "Robinhood Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()
        c.post(
            f"/api/v1/accounts/{rh_sav['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 5_000_000,
                "holdings": [
                    {
                        "symbol": "CASH",
                        "name": "Robinhood Cash Sweep",
                        "asset_class": "cash",
                        "quantity_decimal": "50000",
                        "unit_price_decimal": "1.00",
                    }
                ],
            },
        )

        port = c.get("/api/v1/portfolio/summary").json()
        alloc = port["allocation_by_account_type"]
        assert [b["key"] for b in alloc] == ["taxable_brokerage", "retirement", "hsa", "education", "bank_accounts"]
        assert [b["label"] for b in alloc] == ["Taxable Brokerage", "Retirement", "HSA", "529 / Education", "Bank Accounts"]
        by_key = {b["key"]: b["value_minor"] for b in alloc}
        assert by_key["taxable_brokerage"] == 10_000_000
        assert by_key["retirement"] == 20_000_000
        assert by_key["hsa"] == 1_500_000
        assert by_key["education"] == 3_000_000
        assert by_key["bank_accounts"] == 5_000_000
        assert sum(b["pct_bps"] for b in alloc) == 10000


def test_portfolio_granular_allocation_by_asset_type(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v241_asset_types", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        brk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()

        c.post(
            f"/api/v1/accounts/{brk['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={
                "snapshot_date": date.today().isoformat(),
                "balance_minor": 10_000_000,
                "holdings": [
                    {"symbol": "VOO", "name": "Vanguard S&P 500", "asset_class": "us_equity", "quantity_decimal": "100", "unit_price_decimal": "500.00"},
                    {"symbol": "GOOGL", "name": "Alphabet Inc", "asset_class": "us_equity", "quantity_decimal": "100", "unit_price_decimal": "180.00"},
                    {"symbol": "SGOV", "name": "iShares 0-3 Month Treasury", "asset_class": "etf", "quantity_decimal": "100", "unit_price_decimal": "100.00"},
                    {"symbol": "VXUS", "name": "Vanguard Total Intl", "asset_class": "intl_equity", "quantity_decimal": "200", "unit_price_decimal": "60.00"},
                    {"symbol": "VMFXX", "name": "Vanguard Federal Money Market", "asset_class": "other", "quantity_decimal": "10000", "unit_price_decimal": "1.00"},
                ],
            },
        )

        port = c.get("/api/v1/portfolio/summary").json()
        alloc = port["allocation_by_asset_type"]
        by_key = {b["key"]: b for b in alloc}
        assert by_key["us_etfs"]["label"] == "US ETFs & Funds"
        assert by_key["us_etfs"]["value_minor"] == 5_000_000
        assert by_key["us_stocks"]["label"] == "US Stocks"
        assert by_key["us_stocks"]["value_minor"] == 1_800_000
        assert by_key["us_bonds"]["label"] == "US Bonds & Treasuries"
        assert by_key["us_bonds"]["value_minor"] == 1_000_000
        assert by_key["intl_equity"]["label"] == "Intl Stocks & ETFs"
        assert by_key["intl_equity"]["value_minor"] == 1_200_000
        assert by_key["cash"]["label"] == "Cash & Money Market"
        assert by_key["cash"]["value_minor"] == 1_000_000
        assert sum(b["pct_bps"] for b in alloc) == 10000


def test_my529_holdings_products_not_supported_does_not_trigger_reauth(tmp_path: Path) -> None:
    from typing import Any
    from app.errors import ApiError

    class My529PlaidTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-my529", "item_id": "item-my529"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "my529_1",
                            "name": "my529 Education",
                            "mask": "5290",
                            "type": "investment",
                            "subtype": "529",
                            "balances": {"current": 30000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/transactions/sync":
                return {"added": [], "modified": [], "removed": [], "next_cursor": "c1", "has_more": False}
            if path == "/investments/holdings/get":
                raise ApiError(
                    "CONNECTOR_ERROR",
                    "Plaid error (PRODUCTS_NOT_SUPPORTED): investments not supported for my529",
                    status_code=502,
                )
            return {}

    settings = Settings(data_dir=tmp_path / "v241_my529", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = My529PlaidTransport()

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
            json={"public_token": "pub-my529", "institution_name": "my529", "institution_id": "my529"},
        ).json()
        conn_id = ex["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "my529_1", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text
        sr = fin.json()["sync_result"]
        assert sr["investments_consent_needed"] is False

        conns = c.get("/api/v1/connections").json()["connections"]
        conn_dto = next(x for x in conns if x["id"] == conn_id)
        assert conn_dto["status"] == "healthy"
        assert conn_dto["status_message"] == "Synced via Plaid (holdings not supported by institution)"


def test_my529_empty_holdings_and_no_investment_accounts_status(tmp_path: Path) -> None:
    from typing import Any
    from app.errors import ApiError

    class EmptyOrNoInvTransport:
        def __init__(self, mode: str) -> None:
            self.mode = mode

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": f"access-{self.mode}", "item_id": f"item-{self.mode}"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "my529_acc",
                            "name": "my529 Education",
                            "mask": "5290",
                            "type": "investment",
                            "subtype": "529",
                            "balances": {"current": 30000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/transactions/sync":
                return {"added": [], "modified": [], "removed": [], "next_cursor": "c1", "has_more": False}
            if path == "/investments/holdings/get":
                if self.mode == "no_inv":
                    raise ApiError("CONNECTOR_ERROR", "Plaid error (NO_INVESTMENT_ACCOUNTS): none", status_code=502)
                return {"accounts": [], "holdings": [], "securities": []}
            return {}

    for mode, expected_msg in (
        ("empty_200", "Synced via Plaid (balance only — no holdings reported)"),
        ("no_inv", "Synced via Plaid (holdings not supported by institution)"),
    ):
        settings = Settings(data_dir=tmp_path / f"v26_{mode}", deployment_mode="local")
        app = create_app(settings)
        app.state.plaid_transport = EmptyOrNoInvTransport(mode)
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
                json={"public_token": "pub-my529", "institution_name": "my529", "institution_id": "my529"},
            ).json()
            conn_id = ex["connection"]["id"]
            fin = c.post(
                f"/api/v1/plaid/connections/{conn_id}/finalize",
                headers={"X-CSRF-Token": csrf},
                json={"mappings": [{"plaid_account_id": "my529_acc", "action": "create_new", "visibility": "household"}]},
            )
            assert fin.status_code == 200, fin.text
            assert fin.json()["sync_result"]["investments_consent_needed"] is False
            conns = c.get("/api/v1/connections").json()["connections"]
            conn_dto = next(x for x in conns if x["id"] == conn_id)
            assert conn_dto["status"] == "healthy"
            assert conn_dto["status_message"] == expected_msg


def test_net_worth_1m_does_not_double_count_investment_and_internal_transfers(tmp_path: Path) -> None:
    from datetime import timedelta

    settings = Settings(data_dir=tmp_path / "v241_nw_nodup", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,  # $10,000 today
                "visibility": "household",
            },
        ).json()
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "robinhood_brokerage",
                "name": "Robinhood Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,  # $500,000 today
                "visibility": "household",
            },
        )

        today = date.today()
        d_15d = (today - timedelta(days=15)).isoformat()
        d_20d = (today - timedelta(days=20)).isoformat()
        engine = app.state.vault_runtime.engine
        with engine.begin() as conn:
            hh_id = conn.exec_driver_sql("SELECT household_id FROM accounts WHERE id = ?", (chk["id"],)).scalar_one()
            rows = [
                ("tx-rh-xfer", chk["id"], d_15d, -40_000_000, "Transfer to ROBINHOOD SECURITIES", 0),
                ("tx-int-xfer", chk["id"], d_15d, -5_000_000, "Savings Move", 1),
                ("tx-groc", chk["id"], d_20d, -100_000, "Whole Foods Groceries", 0),
            ]
            for tid, aid, pdate, amt, desc, is_xfer in rows:
                conn.exec_driver_sql(
                    """
                    INSERT INTO transactions (
                        id, household_id, account_id, idempotency_fingerprint, posted_date, amount_minor, currency, status,
                        merchant_raw, merchant_normalized, description_raw, notes,
                        is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'USD', 'posted', ?, ?, ?, '', ?, 0, 0, 0, '2026-11-28T00:00:00Z')
                    """,
                    (tid, hh_id, aid, tid, pdate, amt, desc, desc, desc, is_xfer),
                )

        pts = c.get("/api/v1/net-worth/history?range=1M").json()["points"]
        # Start of 1M window (before -$1,000 grocery spend) should be $511,000, NOT $961,000!
        assert pts[0]["net_worth_minor"] == 51_100_000
        assert pts[-1]["net_worth_minor"] == 51_000_000


def test_my529_secondary_item_login_required_keeps_connection_healthy_when_balances_updated(tmp_path: Path) -> None:
    from typing import Any
    from app.services.plaid_service import PlaidItemLoginRequired

    class PartialMfaPlaidTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-mfa", "item_id": "item-mfa"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "my529_mfa",
                            "name": "my529 Education",
                            "mask": "5290",
                            "type": "investment",
                            "subtype": "529",
                            "balances": {"current": 34500.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path in ("/transactions/sync", "/investments/holdings/get"):
                raise PlaidItemLoginRequired("MFA required for secondary endpoint")
            return {}

    settings = Settings(data_dir=tmp_path / "v261_mfa", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = PartialMfaPlaidTransport()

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
            json={"public_token": "pub-my529", "institution_name": "my529", "institution_id": "my529"},
        ).json()
        conn_id = ex["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "my529_mfa", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text
        sr = fin.json()["sync_result"]
        assert sr["status"] == "success"
        assert sr["accounts_updated"] == 1

        conns = c.get("/api/v1/connections").json()["connections"]
        conn_dto = next(x for x in conns if x["id"] == conn_id)
        assert conn_dto["status"] == "healthy"
        assert conn_dto["status_message"] == "Synced balances via Plaid (institution requires MFA for additional data)"

        accts = c.get("/api/v1/accounts").json()["accounts"]
        assert accts[0]["current_balance_minor"] == 3_450_000


def test_update_mode_link_token_omits_additional_consented_products_when_needs_reauth(tmp_path: Path) -> None:
    from typing import Any
    from app.services.plaid_service import PlaidItemLoginRequired

    class LinkTokenCaptureTransport:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict[str, Any]]] = []
            self.fail_accounts = False

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            self.calls.append((path, dict(payload)))
            if path == "/item/public_token/exchange":
                return {"access_token": "access-my529-reauth", "item_id": "item-my529-reauth"}
            if path == "/accounts/get":
                if self.fail_accounts:
                    raise PlaidItemLoginRequired("ITEM_LOGIN_REQUIRED")
                return {
                    "accounts": [
                        {
                            "account_id": "my529_acc",
                            "name": "my529 Education",
                            "mask": "5290",
                            "type": "investment",
                            "subtype": "529",
                            "balances": {"current": 10000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/link/token/create":
                return {"link_token": "link-sandbox-pure-update"}
            return {}

    transport = LinkTokenCaptureTransport()
    settings = Settings(data_dir=tmp_path / "v271_pure_update", deployment_mode="local")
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
            json={"public_token": "pub-my529", "institution_name": "my529", "institution_id": "my529"},
        ).json()
        conn_id = ex["connection"]["id"]

        # 1. Healthy connection with no explicit products -> includes additional_consented_products=["investments"]
        transport.calls.clear()
        lt_healthy = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id},
        )
        assert lt_healthy.status_code == 200, lt_healthy.text
        create_calls = [p for path, p in transport.calls if path == "/link/token/create"]
        assert len(create_calls) == 1
        assert create_calls[0]["access_token"] == "access-my529-reauth"
        assert create_calls[0]["additional_consented_products"] == ["investments"]

        # 2. Trigger needs_reauth via sync failure on /accounts/get, then request Update Mode with NO explicit products
        transport.fail_accounts = True
        sync_fail = c.post(f"/api/v1/connections/{conn_id}/sync", headers={"X-CSRF-Token": csrf})
        assert sync_fail.status_code == 200
        assert sync_fail.json()["status"] == "needs_reauth"

        transport.calls.clear()
        lt_reauth = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id},
        )
        assert lt_reauth.status_code == 200, lt_reauth.text
        assert not any(path == "/item/get" for path, _ in transport.calls)
        reauth_calls = [p for path, p in transport.calls if path == "/link/token/create"]
        assert len(reauth_calls) == 1
        assert reauth_calls[0]["access_token"] == "access-my529-reauth"
        assert "additional_consented_products" not in reauth_calls[0]

        # 3. Even when needs_reauth, explicit products=["investments"] still sends additional_consented_products
        transport.calls.clear()
        lt_explicit = c.post(
            "/api/v1/plaid/link-token",
            headers={"X-CSRF-Token": csrf},
            json={"connection_id": conn_id, "products": ["investments"]},
        )
        assert lt_explicit.status_code == 200, lt_explicit.text
        explicit_calls = [p for path, p in transport.calls if path == "/link/token/create"]
        assert explicit_calls[0]["additional_consented_products"] == ["investments"]


def test_remap_plaid_connection_returns_409_item_login_required_instead_of_500(tmp_path: Path) -> None:
    from typing import Any
    from app.services.plaid_service import PlaidItemLoginRequired

    class RemapReauthTransport:
        def __init__(self) -> None:
            self.fail_accounts = False

        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-remap-reauth", "item_id": "item-remap-reauth"}
            if path == "/accounts/get":
                if self.fail_accounts:
                    raise PlaidItemLoginRequired("the login details of this item have changed")
                return {"accounts": []}
            return {}

    transport = RemapReauthTransport()
    settings = Settings(data_dir=tmp_path / "v281_remap_409", deployment_mode="local")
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
            json={"public_token": "pub-my529", "institution_name": "my529", "institution_id": "my529"},
        ).json()
        conn_id = ex["connection"]["id"]

        transport.fail_accounts = True
        remap_res = c.post(f"/api/v1/plaid/connections/{conn_id}/remap", headers={"X-CSRF-Token": csrf})
        assert remap_res.status_code == 409, remap_res.text
        body = remap_res.json()
        assert body["error"]["code"] == "ITEM_LOGIN_REQUIRED"
        assert "Re-auth first" in body["error"]["message"]

        conns = c.get("/api/v1/connections").json()["connections"]
        conn_dto = next(x for x in conns if x["id"] == conn_id)
        assert conn_dto["status"] == "needs_reauth"
