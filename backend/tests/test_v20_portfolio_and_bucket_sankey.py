"""v2.0.0 tests: Plaid investment-only sync resilience, portfolio balance fallback, bucket Sankey, and inferred investment flows."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.errors import ApiError
from app.main import create_app
from tests.conftest import init_and_get_csrf


class InvestmentOnlyPlaidTransport:
    """Fake Plaid transport where /transactions/sync fails with PRODUCTS_NOT_SUPPORTED (400)."""

    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if path == "/link/token/create":
            return {"link_token": "link-sandbox-inv-123", "expiration": "2026-12-31T00:00:00Z"}
        if path == "/item/public_token/exchange":
            return {"access_token": "access-sandbox-inv-tok", "item_id": "item-inv-001"}
        if path == "/accounts/get":
            return {
                "accounts": [
                    {
                        "account_id": "schwab_brk_1",
                        "name": "Schwab Brokerage",
                        "mask": "7777",
                        "type": "investment",
                        "subtype": "brokerage",
                        "balances": {"current": 50000.00, "iso_currency_code": "USD"},
                    }
                ]
            }
        if path == "/transactions/sync":
            raise ApiError("CONNECTOR_ERROR", "Plaid error (PRODUCTS_NOT_SUPPORTED): not supported", status_code=502)
        if path == "/investments/holdings/get":
            return {
                "securities": [
                    {"security_id": "sec_vti", "ticker_symbol": "VTI", "name": "Vanguard Total Stock ETF", "type": "etf"},
                ],
                "holdings": [
                    {
                        "account_id": "schwab_brk_1",
                        "security_id": "sec_vti",
                        "quantity": 200,
                        "institution_price": 250.00,
                        "institution_value": 50000.00,
                        "cost_basis": 40000.00,
                    }
                ],
            }
        if path == "/investments/transactions/get":
            return {
                "investment_transactions": [
                    {
                        "investment_transaction_id": "itx_1",
                        "account_id": "schwab_brk_1",
                        "amount": -2500.00,
                        "date": date.today().isoformat(),
                        "name": "Contribution Deposit",
                        "type": "cash",
                        "subtype": "contribution",
                    }
                ]
            }
        return {}


def test_plaid_investment_only_sync_populates_portfolio_even_when_transactions_sync_unsupported(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path / "v20_plaid_inv", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = InvestmentOnlyPlaidTransport()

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
            json={"public_token": "pub-schwab", "institution_name": "Charles Schwab", "institution_id": "ins_116530"},
        )
        assert ex.status_code == 201, ex.text
        conn_id = ex.json()["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "schwab_brk_1", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text
        assert fin.json()["sync_result"]["status"] == "success"

        port = c.get("/api/v1/portfolio/summary").json()
        assert port["total_value_minor"] == 5_000_000
        holdings = c.get("/api/v1/portfolio/holdings").json()["holdings"]
        assert len(holdings) == 1
        assert holdings[0]["symbol"] == "VTI"
        assert holdings[0]["market_value_minor"] == 5_000_000


def test_portfolio_balance_fallback_when_zero_holding_rows(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v20_bal_fallback", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "mask_last4": "9012",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 12_500_000,
                "visibility": "household",
            },
        )
        assert acc.status_code == 201, acc.text

        port = c.get("/api/v1/portfolio/summary").json()
        assert port["total_value_minor"] == 12_500_000
        holdings = c.get("/api/v1/portfolio/holdings").json()["holdings"]
        assert len(holdings) == 1
        assert holdings[0]["symbol"] == "CASH/FUND"
        assert holdings[0]["quote_source"] == "account_balance"
        assert holdings[0]["market_value_minor"] == 12_500_000


def test_bucket_sankey_excludes_raw_merchants_and_actuals_infers_investment_flows(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v20_sankey_flows", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "mask_last4": "1111",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()
        schwab = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "mask_last4": "2222",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()
        vanguard = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "mask_last4": "3333",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()
        my529 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 Education",
                "mask_last4": "4444",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()

        # Upload paystub with RSU + 401k
        today = date.today()
        month_str = today.strftime("%Y-%m")
        stub = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            json={
                "tax_year": today.year,
                "pay_date": today.isoformat(),
                "employer_name": "Acme Corp",
                "pay_periods_per_year": 24,
                "periods_elapsed": 12,
                "ytd_gross_minor": 12_000_000,
                "ytd_rsu_minor": 2_400_000,
                "ytd_pretax_401k_minor": 1_200_000,
                "ytd_employer_401k_match_minor": 600_000,
            },
        )
        assert stub.status_code == 201, stub.text

        # Import transactions with raw merchant noise ("AMZN MKTP US*1234") + income + my529 transfer
        csv_body = "\n".join(
            [
                "Transaction Date,Description,Category,Amount",
                f"{month_str}-01,ACME PAYROLL DIRECT DEP,Salary,15000.00",
                f"{month_str}-05,AMZN MKTP US*1234,Shopping,-240.00",
                f"{month_str}-10,MY529 PLAN CONTRIBUTION,Transfer,-500.00",
            ]
        ).encode("utf-8")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Checking CSV"},
            files={"file": ("chase-checking-1111.csv", csv_body, "text/csv")},
        )
        assert up.status_code == 201, up.text

        sankey = c.get(f"/api/v1/cashflow/summary?month={month_str}").json()
        labels = [n["label"] for n in sankey["sankey_nodes"]]
        assert not any("AMZN MKTP" in lbl for lbl in labels), f"Raw merchant leaked into Sankey: {labels}"
        assert "Shopping & Lifestyle" in labels
        assert "Investments & Savings" in labels

        actuals = c.get("/api/v1/cashflow/actuals-suggestion").json()
        flows = {f["target_account_id"]: f for f in actuals["inferred_investment_flows"]}
        assert schwab["id"] in flows
        assert flows[schwab["id"]]["source"] == "payroll_rsu"
        assert vanguard["id"] in flows
        assert flows[vanguard["id"]]["source"] == "payroll_pretax"
        assert my529["id"] in flows


def test_cross_source_transaction_deduplication_and_plaid_adoption(tmp_path: Path) -> None:
    class FeePlaidTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-fee-tok", "item_id": "item-fee-001"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "cc_fee_1",
                            "name": "Chase Sapphire",
                            "mask": "4242",
                            "type": "credit",
                            "subtype": "credit card",
                            "balances": {"current": 550.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/transactions/sync":
                return {
                    "added": [
                        {
                            "transaction_id": "plaid_fee_tx_1",
                            "account_id": "cc_fee_1",
                            "amount": 550.00,  # Plaid positive outflow -> -55000
                            "date": "2026-11-12",
                            "name": "Annual Membership Fee",
                            "merchant_name": "Annual Membership Fee",
                            "pending": False,
                        }
                    ],
                    "modified": [],
                    "removed": [],
                    "next_cursor": "c-fee-1",
                    "has_more": False,
                }
            return {}

    settings = Settings(data_dir=tmp_path / "v20_dedupe", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = FeePlaidTransport()

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        cc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "mask_last4": "4242",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 55_000,
                "visibility": "household",
            },
        ).json()

        # Upload statement CSV containing "ANNUAL MEMBERSHIP FEE" on 2026-11-10 (-55000)
        csv_body = "Transaction Date,Description,Category,Amount\n2026-11-10,ANNUAL MEMBERSHIP FEE,Fees,550.00\n"
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Sapphire CSV"},
            files={"file": ("chase-sapphire-4242.csv", csv_body.encode(), "text/csv")},
        )
        assert up.status_code == 201, up.text
        assert len(c.get(f"/api/v1/transactions?account_id={cc['id']}").json()["items"]) == 1

        # Link Plaid to existing Chase Sapphire -> syncs "Annual Membership Fee" on 2026-11-12 (+550.00 -> -55000)
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-cc", "institution_name": "Chase", "institution_id": "ins_56"},
        )
        assert ex.status_code == 201, ex.text
        conn_id = ex.json()["connection"]["id"]
        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={
                "mappings": [
                    {"plaid_account_id": "cc_fee_1", "action": "link_existing", "existing_account_id": cc["id"]}
                ]
            },
        )
        assert fin.status_code == 200, fin.text

        # Adopted in-place -> still exactly 1 transaction!
        txs = c.get(f"/api/v1/transactions?account_id={cc['id']}").json()["items"]
        assert len(txs) == 1

        # Retroactive deduplication cleans up pre-existing non-Plaid duplicate (different file bytes, pre-Plaid date within +/-3d)
        csv_body_2 = "Transaction Date,Description,Category,Amount\n2026-11-11,ANNUAL MEMBERSHIP FEE,Fees,550.00\n"
        up2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "title": "Sapphire CSV 2"},
            files={"file": ("chase-sapphire-4242-dup.csv", csv_body_2.encode(), "text/csv")},
        )
        assert up2.status_code == 201, up2.text
        assert len(c.get(f"/api/v1/transactions?account_id={cc['id']}").json()["items"]) == 2

        ded = c.post("/api/v1/transactions/deduplicate", headers={"X-CSRF-Token": csrf})
        assert ded.status_code == 200, ded.text
        assert ded.json()["removed_duplicates"] >= 1
        assert len(c.get(f"/api/v1/transactions?account_id={cc['id']}").json()["items"]) == 1
