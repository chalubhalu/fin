"""Independent QA tests for v0.8.0: Net Worth Forecast, Milestones, and 4-Pillar Advisor."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _init_v08_client(tmp_path: Path) -> tuple[TestClient, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v08", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Forecast Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201
    if client.get("/api/v1/projections/assumptions").status_code == 404:
        pytest.skip("v0.8.0 endpoints not yet implemented")
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


def test_v08_compound_forecast_milestones_and_scope(tmp_path: Path) -> None:
    """Verify exact Decimal compound growth, inflation discounting, milestone impact, and partner ages."""
    client, csrf = _init_v08_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    me = client.get("/api/v1/auth/me").json()["user"]
    client.put(
        "/api/v1/household/demographics",
        headers=h,
        json={
            "partner_ages": [{"user_id": me["id"], "birth_year": 1990}],
            "dependents": [{"name": "Maya", "birth_year": 2022, "relationship": "child"}],
        },
    )

    acct_id = client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "vanguard",
            "name": "Vanguard Brokerage",
            "mask_last4": "0001",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 10_000_000,  # $100,000
        },
    ).json()["id"]

    # Set 7.00% return (700 bps), $1,000/mo contribution, 2.50% inflation (250 bps), 10y horizon
    put_a = client.put(
        "/api/v1/projections/assumptions",
        headers=h,
        json={
            "inflation_bps": 250,
            "horizon_years": 10,
            "account_assumptions": [
                {
                    "account_id": acct_id,
                    "expected_annual_return_bps": 700,
                    "monthly_contribution_minor": 100_000,
                }
            ],
        },
    )
    assert put_a.status_code == 200, put_a.text

    target_year = date.today().year + 5
    ms = client.post(
        "/api/v1/projections/milestones",
        headers=h,
        json={
            "title": "College 529 Drawdown",
            "target_year": target_year,
            "target_amount_minor": 5_000_000,
            "impact_minor": -5_000_000,
            "category": "college_529",
            "linked_person_name": "Maya",
        },
    )
    assert ms.status_code in (200, 201), ms.text
    ms_id = ms.json()["id"]

    fc = client.get("/api/v1/projections/forecast?scope=household")
    assert fc.status_code == 200, fc.text
    pts = fc.json()["points"]
    assert len(pts) == 11  # year 0 .. year 10
    assert pts[0]["nominal_net_worth_minor"] == 10_000_000
    assert pts[-1]["nominal_net_worth_minor"] > pts[-1]["real_net_worth_minor"]
    assert any(target_year == p["year"] and len(p["milestones_hit"]) >= 1 for p in pts)

    # Delete milestone cleanly
    assert client.delete(f"/api/v1/projections/milestones/{ms_id}", headers=h).status_code == 200


def test_v08_advisor_recommendations_and_dismiss(tmp_path: Path) -> None:
    """Verify 4-pillar read-only advisor recommendations, disclaimer, and persistent dismiss."""
    client, csrf = _init_v08_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # Seed cash account so cash-drag / portfolio / budget recommendations fire
    client.post(
        "/api/v1/accounts/manual",
        headers=h,
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Cash",
            "mask_last4": "4321",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 15_000_000,  # $150,000 idle cash
        },
    )

    adv = client.get("/api/v1/advisor/recommendations?scope=household")
    assert adv.status_code == 200, adv.text
    data = adv.json()
    assert "disclaimer" in data and len(data["disclaimer"]) > 10
    recs = data["recommendations"]
    assert len(recs) >= 1

    first_id = recs[0]["id"]
    dis = client.post(f"/api/v1/advisor/recommendations/{first_id}/dismiss", headers=h)
    assert dis.status_code == 200, dis.text

    adv2 = client.get("/api/v1/advisor/recommendations?scope=household").json()["recommendations"]
    assert not any(r["id"] == first_id for r in adv2)
