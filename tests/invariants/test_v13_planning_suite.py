"""Independent QA tests for v1.3.0: 12-Month Calendar, Quantified Annual Goals, Insurance & Estate Readiness, and Wealth Strategies."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _init_v130_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v130", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Planning Suite Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v130_calendar_annual_goals_estate_and_strategies(tmp_path: Path) -> None:
    """Verify 12-month calendar CRUD, auto-fed & custom annual goals, insurance/estate readiness, and strategies."""
    client, uid, csrf = _init_v130_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Seed paystub so statutory 401(k)/HSA goals auto-feed
    assert client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        json={
            "user_id": uid,
            "employer_name": "Synthetic Corp",
            "pay_date": "2026-11-15",
            "pay_periods_per_year": 24,
            "periods_elapsed": 21,
            "ytd_gross_minor": 21_000_000,
            "ytd_fed_withheld_minor": 3_800_000,
            "ytd_ca_withheld_minor": 1_600_000,
            "ytd_pretax_401k_minor": 1_800_000,
            "ytd_pretax_hsa_minor": 500_000,
        },
    ).status_code == 201

    # 1. 12-Month Calendar
    cal = client.get("/api/v1/calendar/annual?year=2026&scope=household")
    assert cal.status_code == 200, cal.text
    months = cal.json()["months"]
    assert len(months) == 12
    assert [m["month"] for m in months] == list(range(1, 13))

    ev = client.post(
        "/api/v1/calendar/events",
        headers=h,
        json={
            "title": "Review Umbrella Policy",
            "event_date": "2026-06-15",
            "category": "compliance",
            "visibility": "household",
        },
    )
    assert ev.status_code == 201, ev.text
    ev_id = ev.json()["id"]
    assert ev.json()["source"] == "custom"
    assert client.delete(f"/api/v1/calendar/events/{ev_id}", headers=h).status_code == 200

    # 2. Quantified Annual Goals
    goals_res = client.get("/api/v1/goals/annual?year=2026&scope=household")
    assert goals_res.status_code == 200, goals_res.text
    goals = goals_res.json()["goals"]
    k401 = next(g for g in goals if g["key"] == "401k_pretax")
    assert k401["contributed_minor"] == 1_800_000
    assert k401["is_auto_fed"] is True
    assert client.delete(f"/api/v1/goals/annual/{k401['id']}", headers=h).status_code in (400, 403)

    cg = client.post(
        "/api/v1/goals/annual",
        headers=h,
        json={
            "title": "Emergency Fund Top-Up",
            "year": 2026,
            "category": "emergency_fund",
            "target_minor": 1_000_000,
            "contributed_minor": 250_000,
            "visibility": "household",
        },
    )
    assert cg.status_code == 201, cg.text
    cg_id = cg.json()["id"]
    upd_g = client.patch(
        f"/api/v1/goals/annual/{cg_id}",
        headers=h,
        json={"add_contribution_minor": 250_000},
    )
    assert upd_g.status_code == 200, upd_g.text
    assert upd_g.json()["contributed_minor"] == 500_000
    assert upd_g.json()["progress_bps"] == 5000
    assert client.delete(f"/api/v1/goals/annual/{cg_id}", headers=h).status_code == 200

    # 3. Insurance & Estate Readiness
    soon_date = (date.today() + timedelta(days=20)).isoformat()
    pol = client.post(
        "/api/v1/estate/policies",
        headers=h,
        json={
            "policy_type": "term_life",
            "label": "Term Life Insurance",
            "provider": "Synthetic Life",
            "coverage_minor": 200_000_000,
            "annual_premium_minor": 120_000,
            "renewal_date": soon_date,
        },
    )
    assert pol.status_code == 201, pol.text
    assert pol.json()["status"] == "renewing_soon"

    chk = client.patch(
        "/api/v1/estate/checklist/will",
        headers=h,
        json={"status": "complete", "notes": "Signed & stored"},
    )
    assert chk.status_code == 200, chk.text
    assert chk.json()["status"] == "complete"

    est = client.get("/api/v1/estate/readiness?scope=household").json()
    assert len(est["policies"]) == 1
    assert any(c["item_key"] == "will" and c["status"] == "complete" for c in est["checklist"])

    # 4. Wealth Strategies Explorer
    strat_res = client.get("/api/v1/strategies?scope=household")
    assert strat_res.status_code == 200, strat_res.text
    strategies = strat_res.json()["strategies"]
    assert len(strategies) >= 7
    upd_s = client.patch(
        "/api/v1/strategies/mega_backdoor_roth",
        headers=h,
        json={"status": "in_progress"},
    )
    assert upd_s.status_code == 200, upd_s.text
    assert upd_s.json()["status"] == "in_progress"
