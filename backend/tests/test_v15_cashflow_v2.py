"""v1.5.0 tests: Cashflow v2 W-2 Gross/Tax/Net Waterfall & Account-Linked Investment Allocations."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v15_cashflow_waterfall_and_account_linked_allocations(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v15_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        brok = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()

        put_res = c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {
                        "name": "Alex W-2",
                        "cadence": "monthly",
                        "amount_minor": 1_500_000,
                        "gross_monthly_minor": 1_500_000,
                        "effective_tax_bps": 3000,
                        "pretax_deductions_monthly_minor": 200_000,
                        "is_pretax": False,
                    }
                ],
                "fixed_expenses": [{"name": "Rent", "category": "Housing", "monthly_amount_minor": 350_000}],
                "everyday_expenses": {"low_minor": 150_000, "typical_minor": 200_000, "high_minor": 250_000, "categories": []},
                "sporadic_buckets": [{"name": "Travel", "annual_amount_minor": 600_000}],
                "investment_allocations": [
                    {
                        "label": "Monthly Index ETF",
                        "target_account_id": brok["id"],
                        "account_name": brok["name"],
                        "monthly_amount_minor": 250_000,
                        "source": "post_tax_surplus",
                    }
                ],
            },
        )
        assert put_res.status_code == 200, put_res.text
        cf = put_res.json()
        s = cf["summary"]
        # Gross 15,000 - Pretax 2,000 = 13,000 taxable; 30% tax = 3,900; Net = 9,100 (910,000 minor)
        assert s["monthly_gross_income_minor"] == 1_500_000
        assert s["monthly_tax_minor"] == 390_000
        assert s["monthly_net_income_minor"] == 910_000
        # Surplus = 910,000 - 350,000 - 200,000 - 50,000 = 310,000
        assert s["projected_monthly_savings_typical_minor"] == 310_000
        assert s["monthly_allocated_investments_minor"] == 250_000
        assert s["monthly_unallocated_cash_minor"] == 60_000

        # Forecast routes linked investment allocation + unallocated cash cleanly
        fc = c.get("/api/v1/projections/forecast?scope=household").json()
        assert fc["status"] == "ready"
        assert fc["ending_nominal_net_worth_minor"] > 10_000_000
