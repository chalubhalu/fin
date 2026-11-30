"""v1.3.0 tests: 12-Month Annual Calendar, Quantified Annual Goals, Insurance & Estate Readiness, and Wealth Strategies Explorer."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v13_planning_calendar_goals_estate_strategies_and_isolation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v13_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Enroll Partner Sam
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-passphrase-456", "role": "partner"},
        )
        sam_id = m_res.json()["member"]["id"]

        # Seed a synthetic paystub for 2026 so annual goals & strategies auto-feed
        c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "tax_year": 2026,
                "employer_name": "Acme Corp",
                "pay_date": "2026-06-30",
                "ytd_gross_minor": 18_000_000,
                "ytd_fed_withheld_minor": 3_200_000,
                "ytd_ca_withheld_minor": 1_300_000,
                "ytd_pretax_401k_minor": 1_800_000,
                "ytd_pretax_hsa_minor": 400_000,
                "pay_periods_per_year": 24,
                "periods_elapsed": 12,
            },
        )

        # 1. Insurance & Estate Readiness
        soon_dt = (date.today() + timedelta(days=15)).isoformat()
        pol = c.post(
            "/api/v1/estate/policies",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "policy_type": "term_life",
                "label": "Term Life 20yr",
                "provider": "Synthetic Life",
                "coverage_minor": 200_000_000,
                "annual_premium_minor": 120_000,
                "renewal_date": soon_dt,
                "visibility": "household",
            },
        )
        assert pol.status_code == 201
        assert pol.json()["status"] == "renewing_soon"
        pol_id = pol.json()["id"]

        chk = c.patch(
            "/api/v1/estate/checklist/will",
            headers={"X-CSRF-Token": csrf_a},
            json={"status": "complete", "notes": "Signed & notarized"},
        )
        assert chk.status_code == 200
        assert chk.json()["status"] == "complete"

        estate = c.get("/api/v1/estate/readiness?scope=household").json()
        assert len(estate["policies"]) == 1
        assert len(estate["checklist"]) == 5
        assert next(i for i in estate["checklist"] if i["item_key"] == "will")["status"] == "complete"

        # 2. 12-Month Calendar (includes statutory, policy renewal, and custom event)
        ev = c.post(
            "/api/v1/calendar/events",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "title": "Alex Private Tax Consult",
                "event_date": "2026-06-20",
                "category": "compliance",
                "visibility": "private",
            },
        )
        assert ev.status_code == 201
        ev_id = ev.json()["id"]

        cal = c.get("/api/v1/calendar/annual?year=2026&scope=household").json()
        assert len(cal["months"]) == 12
        apr_titles = [e["title"] for e in cal["months"][3]["events"]]
        assert any("FBAR" in t for t in apr_titles)
        jun_titles = [e["title"] for e in cal["months"][5]["events"]]
        assert "Alex Private Tax Consult" in jun_titles

        # 3. Quantified Annual Goals
        goals = c.get("/api/v1/goals/annual?year=2026&scope=household").json()["goals"]
        g401 = next(g for g in goals if g["key"] == "401k_pretax")
        assert g401["contributed_minor"] == 1_800_000
        assert g401["is_auto_fed"] is True

        cg = c.post(
            "/api/v1/goals/annual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "title": "2026 Emergency Fund Top-Up",
                "year": 2026,
                "target_minor": 1_000_000,
                "contributed_minor": 200_000,
                "category": "emergency_fund",
                "visibility": "private",
            },
        )
        assert cg.status_code == 201
        cg_id = cg.json()["id"]

        patched_cg = c.patch(
            f"/api/v1/goals/annual/{cg_id}",
            headers={"X-CSRF-Token": csrf_a},
            json={"add_contribution_minor": 300_000},
        )
        assert patched_cg.status_code == 200
        assert patched_cg.json()["contributed_minor"] == 500_000
        assert patched_cg.json()["progress_bps"] == 5000

        assert c.delete(f"/api/v1/goals/annual/goal-401k-2026", headers={"X-CSRF-Token": csrf_a}).status_code == 400

        # 4. Wealth Strategies Explorer
        strats = c.get("/api/v1/strategies?scope=household").json()["strategies"]
        assert len(strats) == 7
        s_upd = c.patch(
            "/api/v1/strategies/mega_backdoor_roth",
            headers={"X-CSRF-Token": csrf_a},
            json={"status": "in_progress"},
        )
        assert s_upd.status_code == 200
        assert s_upd.json()["status"] == "in_progress"

        # 5. Couple Isolation (SEC-24..SEC-26): Sam MUST NOT see Alex's private event or private goal, and cannot delete Alex's policy
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        csrf_b = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        cal_sam = c.get("/api/v1/calendar/annual?year=2026&scope=household").json()
        assert "Alex Private Tax Consult" not in [e["title"] for e in cal_sam["months"][5]["events"]]

        goals_sam = c.get("/api/v1/goals/annual?year=2026&scope=household").json()["goals"]
        assert not any(g["id"] == cg_id for g in goals_sam)

        assert c.delete(f"/api/v1/estate/policies/{pol_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 403
        assert c.delete(f"/api/v1/calendar/events/{ev_id}", headers={"X-CSRF-Token": csrf_b}).status_code == 404
