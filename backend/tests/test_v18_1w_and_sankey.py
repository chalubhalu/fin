"""v1.8.0 tests: 1W Net Worth range support and Cashflow Plan vs. Actuals Sankey Funnel."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v18_1w_net_worth_and_plan_actuals_sankey(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v18_vault", deployment_mode="local")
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
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()

        # 1. 1W Net Worth range returns 200 with >= 2 points
        hist = c.get("/api/v1/net-worth/history?range=1W&scope=household")
        assert hist.status_code == 200, hist.text
        assert len(hist.json()["points"]) >= 2
        assert hist.json()["points"][-1]["net_worth_minor"] == 1_500_000

        ts = c.get("/api/v1/net-worth/timeseries?range=1W&scope=household")
        assert ts.status_code == 200
        assert len(ts.json()["points"]) >= 2

        # 2. Seed CashflowModel -> /cashflow/summary?source=auto falls back to data_source="plan" when no txns exist
        c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [
                    {
                        "name": "Alex W-2",
                        "cadence": "monthly",
                        "amount_minor": 1_200_000,
                        "gross_monthly_minor": 1_200_000,
                        "effective_tax_bps": 3000,
                        "pretax_deductions_monthly_minor": 100_000,
                    }
                ],
                "fixed_expenses": [{"name": "Rent", "category": "Housing", "monthly_amount_minor": 300_000}],
                "everyday_expenses": {"low_minor": 100_000, "typical_minor": 150_000, "high_minor": 200_000, "categories": []},
                "sporadic_buckets": [{"name": "Travel", "annual_amount_minor": 600_000}],
                "investment_allocations": [],
            },
        )

        cf_auto = c.get("/api/v1/cashflow/summary?scope=household&month=2026-06&months=1&source=auto")
        assert cf_auto.status_code == 200, cf_auto.text
        cj = cf_auto.json()
        assert cj["data_source"] == "plan"
        assert len(cj["sankey_nodes"]) >= 5
        assert len(cj["sankey_links"]) >= 4
        node_ids = {n["id"] for n in cj["sankey_nodes"]}
        for lk in cj["sankey_links"]:
            assert lk["amount_minor"] > 0
            assert lk["source"] in node_ids
            assert lk["target"] in node_ids

        # 3. Import 3 months of transactions -> source=actuals aggregates across 3 months
        csv_bytes = "\n".join(
            [
                "Date,Description,Amount",
                "2026-04-05,PAYROLL,5000.00",
                "2026-04-10,GROCERY,-400.00",
                "2026-05-05,PAYROLL,5000.00",
                "2026-06-05,PAYROLL,5000.00",
            ]
        ).encode("utf-8")
        prev = c.post(
            "/api/v1/imports/preview",
            headers={"X-CSRF-Token": csrf},
            data={"account_id": chk["id"], "preset_id": "stanford_fcu"},
            files={"file": ("3mo.csv", csv_bytes, "text/csv")},
        ).json()
        c.post("/api/v1/imports/commit", headers={"X-CSRF-Token": csrf}, json={"preview_token": prev["preview_token"]})

        cf_act = c.get("/api/v1/cashflow/summary?scope=household&month=2026-06&months=3&source=actuals").json()
        assert cf_act["data_source"] == "actuals"
        assert cf_act["income_total_minor"] == 1_500_000
        assert cf_act["expense_total_minor"] == 40_000
        assert cf_act["net_cashflow_minor"] == 1_460_000

        # source=plan still returns the modeler funnel
        cf_plan = c.get("/api/v1/cashflow/summary?scope=household&month=2026-06&source=plan").json()
        assert cf_plan["data_source"] == "plan"
