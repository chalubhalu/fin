"""v2.9.2 tests: Share-based Schwab RSU vest ingestion, Paystub RSU fallback, and own-account inflow transfer exclusion."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_plaid_share_based_rsu_vest_ingests_qty_times_price_and_surfaces_in_sankey(tmp_path: Path) -> None:
    today = date.today()
    month_str = today.strftime("%Y-%m")

    class ShareRsuPlaidTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-schwab-rsu", "item_id": "item-schwab-rsu"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "schwab_eac_1",
                            "name": "Charles Schwab EAC",
                            "mask": "4321",
                            "type": "investment",
                            "subtype": "brokerage",
                            "balances": {"current": 9000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/investments/transactions/get":
                return {
                    "securities": [
                        {
                            "security_id": "sec_googl",
                            "ticker_symbol": "GOOGL",
                            "name": "Alphabet Inc Class A",
                            "close_price": 180.00,
                        }
                    ],
                    "investment_transactions": [
                        {
                            "investment_transaction_id": "itx_rsu_1",
                            "account_id": "schwab_eac_1",
                            "security_id": "sec_googl",
                            "date": today.isoformat(),
                            "name": "Stock Plan Activity",
                            "type": "transfer",
                            "subtype": "stock distribution",
                            "amount": 0,
                            "quantity": 50,
                            "price": 180.00,
                        }
                    ],
                }
            return {}

    settings = Settings(data_dir=tmp_path / "v292_share_rsu", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = ShareRsuPlaidTransport()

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

        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "schwab_eac_1", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text

        txs = c.get("/api/v1/transactions").json()["items"]
        rsu_tx = next(t for t in txs if t["description_raw"] == "Stock Plan Activity")
        assert rsu_tx["amount_minor"] == 900_000
        cats_resp = c.get("/api/v1/categories").json()
        cats = cats_resp.get("categories", cats_resp) if isinstance(cats_resp, dict) else cats_resp
        cat_by_id = {x["id"]: x["name"] for x in cats}
        assert cat_by_id[rsu_tx["category_id"]] == "RSU / Equity Vesting"

        summary = c.get(f"/api/v1/cashflow/summary?scope=household&month={month_str}").json()
        assert summary["income_minor"] == 900_000
        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}
        assert nodes_by_label["RSU / Equity Vesting"]["amount_minor"] == 900_000
        assert nodes_by_label["Charles Schwab EAC"]["amount_minor"] == 900_000


def test_paystub_rsu_fallback_and_unpaired_own_account_inflow_excluded(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v292_fallback_own_xfer", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
            },
        ).json()
        sav = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "SFCU Savings",
                "account_class": "depository",
                "account_subtype": "savings",
                "is_liability": False,
                "current_balance_minor": 500_000,
            },
        ).json()
        schwab = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Charles Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
            },
        ).json()

        # Import a synthetic paystub with $48,000/yr RSU vesting ($4,000/mo)
        ps = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf},
            json={
                "pay_date": "2026-06-15",
                "employer": "Alphabet Inc",
                "ytd_gross_minor": 12_000_000,
                "ytd_rsu_minor": 4_800_000,
                "is_full_year_summary": True,
            },
        )
        assert ps.status_code == 201, ps.text

        # Import Payroll (+$10k) on Checking and unpaired own-account inflow (+$5k "Online Transfer from SFCU Checking") on Savings
        for acc_id, csv_text in (
            (chk["id"], "Date,Description,Amount\n2026-06-01,GUSTO PAYROLL DIRECT DEP,10000.00\n"),
            (sav["id"], "Date,Description,Amount\n2026-06-05,Online Transfer from SFCU Checking,5000.00\n"),
        ):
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

        summary = c.get("/api/v1/cashflow/summary?scope=household&month=2026-06").json()
        nodes_by_label = {n["label"]: n for n in summary["sankey_nodes"]}

        # Unpaired own-account inflow ($5,000) must NOT appear in Other Income or income_minor
        assert "Other Income" not in nodes_by_label
        # Payroll ($10k) + Paystub RSU fallback ($4k/mo) = $14k
        assert summary["income_minor"] == 1_400_000
        assert nodes_by_label["Salary & Payroll"]["amount_minor"] == 1_000_000
        assert nodes_by_label["RSU / Equity Vesting"]["amount_minor"] == 400_000
        assert nodes_by_label["Charles Schwab"]["amount_minor"] == 400_000
