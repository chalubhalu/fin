"""Independent QA tests for v0.12.0: Cashflow-Fed Slider Forecast, Fed SCF Benchmarks, Enriched Milestones & 5-Pillar Financial Health Advisor."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _init_v012_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v012", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Forecast & Health Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v012_cashflow_fed_forecast_benchmark_and_milestones(tmp_path: Path) -> None:
    """Verify Forecast pulls savings from Cashflow Model, computes Fed SCF benchmark, and enriches milestones."""
    client, uid, csrf = _init_v012_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Set demographics (age ~36 -> 35-44 bracket)
    assert client.put(
        "/api/v1/household/demographics",
        headers=h,
        json={"partner_ages": [{"user_id": uid, "birth_year": date.today().year - 36}], "dependents": []},
    ).status_code == 200

    # Create Brokerage ($250,000) & Checking ($50,000)
    assert client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "vanguard",
            "name": "Vanguard Brokerage",
            "mask_last4": "0001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 25_000_000,
        },
    ).status_code == 201

    assert client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "chase",
            "name": "Chase Checking",
            "mask_last4": "0002",
            "account_class": "cash",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 5_000_000,
        },
    ).status_code == 201

    # Configure Cashflow Model ($18,000/mo income, $4,500 fixed, $2,200/$2,800/$3,500 everyday, $1,100 sporadic -> $9,600/mo typical savings)
    assert client.put(
        "/api/v1/cashflow/model",
        headers=h,
        json={
            "scope": "household",
            "income_streams": [
                {"name": "Alex W-2", "owner_user_id": uid, "cadence": "monthly", "amount_minor": 1_800_000, "is_pretax": False}
            ],
            "fixed_expenses": [
                {"name": "Mortgage", "category": "Housing", "monthly_amount_minor": 450_000}
            ],
            "everyday_expenses": {
                "low_minor": 220_000,
                "typical_minor": 280_000,
                "high_minor": 350_000,
                "categories": [],
            },
            "sporadic_buckets": [
                {"name": "Travel", "annual_amount_minor": 960_000},
                {"name": "Home Maintenance", "annual_amount_minor": 360_000},
            ],
        },
    ).status_code == 200

    # Add a milestone
    assert client.post(
        "/api/v1/projections/milestones",
        headers=h,
        json={
            "title": "Early Retirement",
            "category": "retirement",
            "target_year": date.today().year + 15,
            "target_amount_minor": 200_000_000,
            "impact_minor": 0,
        },
    ).status_code == 201

    # GET forecast: must pull $9,600/mo (960,000 minor) from Cashflow Model
    fc = client.get("/api/v1/projections/forecast?scope=household").json()
    summary = fc["assumptions_summary"]
    assert summary["use_cashflow_savings"] is True
    assert summary["cashflow_scenario"] == "typical"
    assert summary["effective_monthly_savings_minor"] == 960_000
    assert summary["cashflow_monthly_savings_low_minor"] == 890_000
    assert summary["cashflow_monthly_savings_high_minor"] == 1_020_000

    # US Benchmark (Federal Reserve SCF)
    bench = fc["us_benchmark"]
    assert bench["source"] == "Federal Reserve SCF"
    assert bench["age_bracket"] == "35-44"
    assert bench["p50_minor"] < bench["p75_minor"] < bench["p90_minor"] < bench["p95_minor"] < bench["p99_minor"]
    assert 0 <= bench["current_percentile"] <= 99
    assert 0 <= bench["projected_percentile"] <= 99
    assert bench["summary_label"]

    # Enriched Milestone
    ms = fc["milestones_summary"]
    assert len(ms) == 1
    m0 = ms[0]
    for key in ("progress_bps", "years_remaining", "projected_hit_year", "years_ahead_or_behind", "extra_monthly_needed_minor"):
        assert key in m0

    # Simulate higher return & high cashflow scenario -> strictly higher final net worth
    sim_low = client.post(
        "/api/v1/projections/simulate?scope=household",
        headers=h,
        json={"use_cashflow_savings": True, "cashflow_scenario": "low", "use_unified_return": True, "unified_return_bps": 500},
    ).json()
    sim_high = client.post(
        "/api/v1/projections/simulate?scope=household",
        headers=h,
        json={"use_cashflow_savings": True, "cashflow_scenario": "high", "use_unified_return": True, "unified_return_bps": 900},
    ).json()
    assert sim_high["points"][-1]["nominal_net_worth_minor"] > sim_low["points"][-1]["nominal_net_worth_minor"]


def test_v012_advisor_health_score_and_5_pillars(tmp_path: Path) -> None:
    """Verify Advisor returns 0-100 health_score, 5 health_pillars, and non-empty recommendations."""
    client, uid, csrf = _init_v012_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    assert client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "chase",
            "name": "Chase Checking",
            "mask_last4": "0002",
            "account_class": "cash",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 6_000_000,
        },
    ).status_code == 201

    adv = client.get("/api/v1/advisor/recommendations?scope=household")
    assert adv.status_code == 200, adv.text
    body = adv.json()
    assert 0 <= body["health_score"] <= 100
    assert body["health_grade"] in {"Excellent", "Strong", "Building", "Needs Attention"}
    pillars = body["health_pillars"]
    assert len(pillars) == 5
    assert {p["key"] for p in pillars} == {"savings_rate", "emergency_fund", "portfolio", "tax_efficiency", "milestones"}
    assert len(body["recommendations"]) >= 1
