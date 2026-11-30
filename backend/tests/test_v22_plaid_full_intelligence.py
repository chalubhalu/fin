"""v2.2.0 tests: Plaid /liabilities/get, /transactions/recurring/get, dividends, Upcoming Events & Advisor."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


class FullIntelligencePlaidTransport:
    def __init__(self, due_dt: str, next_bill_dt: str) -> None:
        self.due_dt = due_dt
        self.next_bill_dt = next_bill_dt

    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if path == "/item/public_token/exchange":
            return {"access_token": "access-full-intel", "item_id": "item-full-001"}
        if path == "/accounts/get":
            return {
                "accounts": [
                    {
                        "account_id": "cc_1",
                        "name": "Chase Sapphire",
                        "mask": "4242",
                        "type": "credit",
                        "subtype": "credit card",
                        "balances": {"current": 3200.00, "iso_currency_code": "USD"},
                    },
                    {
                        "account_id": "mtg_1",
                        "name": "Home Mortgage",
                        "mask": "9999",
                        "type": "loan",
                        "subtype": "mortgage",
                        "balances": {"current": 450000.00, "iso_currency_code": "USD"},
                    },
                    {
                        "account_id": "chk_1",
                        "name": "Chase Checking",
                        "mask": "1111",
                        "type": "depository",
                        "subtype": "checking",
                        "balances": {"current": 15000.00, "iso_currency_code": "USD"},
                    },
                ]
            }
        if path == "/transactions/sync":
            return {"added": [], "modified": [], "removed": [], "next_cursor": "c1", "has_more": False}
        if path == "/liabilities/get":
            return {
                "liabilities": {
                    "credit": [
                        {
                            "account_id": "cc_1",
                            "aprs": [{"apr_type": "purchase_apr", "apr_percentage": 24.99}],
                            "minimum_payment_amount": 85.00,
                            "last_statement_balance": 3100.00,
                            "next_payment_due_date": self.due_dt,
                            "last_payment_amount": 2500.00,
                            "is_overdue": False,
                        }
                    ],
                    "mortgage": [
                        {
                            "account_id": "mtg_1",
                            "interest_rate": {"percentage": 6.125},
                            "next_monthly_payment": 2850.00,
                            "next_payment_due_date": self.due_dt,
                            "origination_principal_amount": 500000.00,
                            "ytd_interest_paid": 18500.00,
                            "ytd_principal_paid": 6200.00,
                            "maturity_date": "2052-06-01",
                            "is_past_due": False,
                        }
                    ],
                    "student": [],
                }
            }
        if path == "/transactions/recurring/get":
            return {
                "inflow_streams": [
                    {
                        "stream_id": "str_pay_1",
                        "account_id": "chk_1",
                        "merchant_name": "Acme Payroll",
                        "description": "ACME CORP PAYROLL",
                        "personal_finance_category": {"primary": "INCOME"},
                        "frequency": "BIWEEKLY",
                        "average_amount": {"amount": -7500.00},
                        "last_amount": {"amount": -7500.00},
                        "predicted_next_date": self.next_bill_dt,
                        "is_active": True,
                        "status": "MATURE",
                    }
                ],
                "outflow_streams": [
                    {
                        "stream_id": "str_rent_1",
                        "account_id": "chk_1",
                        "merchant_name": "Bay Apartments",
                        "description": "RENT PAYMENT",
                        "personal_finance_category": {"primary": "RENT_AND_UTILITIES"},
                        "frequency": "MONTHLY",
                        "average_amount": {"amount": 3800.00},
                        "last_amount": {"amount": 3800.00},
                        "predicted_next_date": self.next_bill_dt,
                        "is_active": True,
                        "status": "MATURE",
                    },
                    {
                        "stream_id": "str_nflx_1",
                        "account_id": "cc_1",
                        "merchant_name": "Netflix",
                        "description": "NETFLIX.COM",
                        "personal_finance_category": {"primary": "ENTERTAINMENT"},
                        "frequency": "MONTHLY",
                        "average_amount": {"amount": 22.99},
                        "last_amount": {"amount": 22.99},
                        "predicted_next_date": self.next_bill_dt,
                        "is_active": True,
                        "status": "MATURE",
                    },
                ],
            }
        return {}


def test_plaid_liabilities_recurring_events_advisor_and_idempotency(tmp_path: Path) -> None:
    due_dt = (date.today() + timedelta(days=10)).isoformat()
    next_bill_dt = (date.today() + timedelta(days=5)).isoformat()

    settings = Settings(data_dir=tmp_path / "v22_intel", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = FullIntelligencePlaidTransport(due_dt, next_bill_dt)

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
            json={"public_token": "pub-full", "institution_name": "Chase", "institution_id": "ins_56"},
        )
        assert ex.status_code == 201, ex.text
        conn_id = ex.json()["connection"]["id"]

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={
                "mappings": [
                    {"plaid_account_id": "cc_1", "action": "create_new", "visibility": "household"},
                    {"plaid_account_id": "mtg_1", "action": "create_new", "visibility": "household"},
                    {"plaid_account_id": "chk_1", "action": "create_new", "visibility": "household"},
                ]
            },
        )
        assert fin.status_code == 200, fin.text
        sr = fin.json()["sync_result"]
        assert sr["liabilities_updated"] == 2
        assert sr["recurring_streams_synced"] == 3

        # Accounts expose liability_detail
        accts = {a["name"]: a for a in c.get("/api/v1/accounts").json()["accounts"]}
        assert accts["Chase Sapphire"]["liability_detail"]["apr_bps"] == 2499
        assert accts["Chase Sapphire"]["liability_detail"]["minimum_payment_minor"] == 8500
        assert accts["Home Mortgage"]["liability_detail"]["ytd_interest_paid_minor"] == 1_850_000

        # Cashflow recurring endpoint
        rec = c.get("/api/v1/cashflow/recurring").json()
        assert len(rec["inflows"]) == 1
        assert len(rec["outflows"]) == 2
        assert rec["monthly_recurring_outflow_minor"] == 380_000 + 2_299
        # Biweekly $7,500 -> 750000 * 26 / 12 = 1,625,000
        assert rec["monthly_recurring_inflow_minor"] == 1_625_000

        # Upcoming Events includes liability due dates + >= $50 recurring bill
        events = c.get("/api/v1/events/upcoming").json()["events"]
        titles = [e["title"] for e in events]
        assert any("Payment Due: Chase Sapphire" in t for t in titles)
        assert any("Upcoming Bill: Bay Apartments" in t for t in titles)
        assert not any("Netflix" in t for t in titles)

        # Advisor surfaces high APR & mortgage YTD interest
        adv = c.get("/api/v1/advisor/recommendations").json()
        rec_ids = [r["id"] for r in adv["recommendations"]]
        assert any(rid.startswith("liab-high-apr-") for rid in rec_ids)
        assert any(rid.startswith("tax-mortgage-interest-") for rid in rec_ids)

        # Idempotent re-sync produces 0 duplicates
        resync = c.post(f"/api/v1/connections/{conn_id}/sync", headers={"X-CSRF-Token": csrf})
        assert resync.status_code == 200
        rec2 = c.get("/api/v1/cashflow/recurring").json()
        assert len(rec2["inflows"]) == 1
        assert len(rec2["outflows"]) == 2
