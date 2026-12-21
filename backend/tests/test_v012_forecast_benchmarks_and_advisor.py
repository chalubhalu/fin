"""v0.12.0 tests: Cashflow->Forecast pipeline, Fed SCF benchmarks, enriched milestones, and 5-pillar Financial Health Advisor."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_cashflow_fed_forecast_us_benchmark_and_milestones(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v012_forecast", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        me = c.get("/api/v1/auth/me").json()["user"]

        # Configure birth year -> age 38 -> 35-44 SCF bracket
        c.put(
            "/api/v1/household/demographics",
            headers={"X-CSRF-Token": csrf},
            json={"partner_ages": [{"user_id": me["id"], "birth_year": date.today().year - 38}], "dependents": []},
        )

        # Create investment account ($500,000) + checking ($100,000)
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Schwab Brokerage",
                "institution_id": "schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 50_000_000,
            },
        )
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "name": "Chase Checking",
                "institution_id": "chase",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
            },
        )

        # Configure Cashflow Modeler: $18,000/mo income - $4,500 fixed - $2,500 typical everyday - $1,000 sporadic = $10,000/mo savings
        c.put(
            "/api/v1/cashflow/model?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "income_streams": [{"name": "W-2", "cadence": "monthly", "amount_minor": 1_800_000, "is_pretax": False}],
                "fixed_expenses": [{"name": "Mortgage", "category": "Housing", "monthly_amount_minor": 450_000}],
                "everyday_expenses": {"low_minor": 200_000, "typical_minor": 250_000, "high_minor": 320_000, "categories": []},
                "sporadic_buckets": [{"name": "Travel", "annual_amount_minor": 1_200_000}],
            },
        )

        # Add milestone ($2M by 2036)
        c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": "Financial Independence",
                "target_year": date.today().year + 10,
                "category": "retirement",
                "target_amount_minor": 200_000_000,
                "impact_minor": 0,
            },
        )

        fc = c.get("/api/v1/projections/forecast?scope=household")
        assert fc.status_code == 200
        data = fc.json()

        # Verify Cashflow -> Forecast pipeline
        asum = data["assumptions_summary"]
        assert asum["use_cashflow_savings"] is True
        assert asum["cashflow_scenario"] == "typical"
        assert asum["effective_monthly_savings_minor"] == 1_000_000
        assert asum["cashflow_monthly_savings_low_minor"] == 930_000
        assert asum["cashflow_monthly_savings_high_minor"] == 1_050_000
        assert asum["use_unified_return"] is True
        assert asum["unified_return_bps"] == data["historical_10y_model"]["weighted_return_10y_bps"]
        assert 300 <= asum["unified_return_bps"] <= 1400
        assert data["ending_nominal_net_worth_minor"] > data["starting_net_worth_minor"]

        # Verify Federal Reserve SCF US benchmark
        bench = data["us_benchmark"]
        assert bench["age_bracket"] == "35-44"
        assert bench["source"] == "Federal Reserve SCF"
        assert 50 <= bench["current_percentile"] <= 99
        assert bench["projected_percentile"] >= bench["current_percentile"]
        assert "35-44" in bench["summary_label"]

        # Verify enriched milestones_summary
        assert len(data["milestones_summary"]) == 1
        ms = data["milestones_summary"][0]
        assert ms["progress_bps"] == 3000  # $600k / $2M = 30%
        assert ms["years_remaining"] == 10
        assert ms["projected_hit_year"] is not None

        # Verify transient simulate override
        sim = c.post(
            "/api/v1/projections/simulate?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={"cashflow_scenario": "high", "unified_return_bps": 900, "horizon_years": 20},
        )
        assert sim.status_code == 200
        sim_data = sim.json()
        assert sim_data["assumptions_summary"]["effective_monthly_savings_minor"] == 1_050_000
        assert sim_data["assumptions_summary"]["unified_return_bps"] == 900
        assert sim_data["horizon_years"] == 20


def test_five_pillar_health_score_and_actionable_advisor(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v012_advisor", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        adv = c.get("/api/v1/advisor/recommendations?scope=household")
        assert adv.status_code == 200
        body = adv.json()
        assert 0 <= body["health_score"] <= 100
        assert body["health_grade"] in ("Excellent", "Strong", "Building", "Needs Attention")
        assert len(body["health_pillars"]) == 5
        assert {p["key"] for p in body["health_pillars"]} == {
            "savings_rate",
            "emergency_fund",
            "portfolio",
            "tax_efficiency",
            "milestones",
        }
        # Always-actionable guarantee: never empty even on a fresh vault
        assert len(body["recommendations"]) >= 2
