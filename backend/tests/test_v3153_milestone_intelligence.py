"""Tests for v3.15.3: Milestone-Aware W-2 Income Shutoff Intelligence (SEC-01 synthetic data)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User
from app.main import create_app


def _setup_synthetic_plan_vault(tmp_path: Path, name: str, *, two_members: bool = False):
    app = create_app(Settings(data_dir=tmp_path / name, secure_cookies=False))
    c = TestClient(app, base_url="http://127.0.0.1:8420")
    init_r = c.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Synthetic Milestone Plan",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": "passphrase123456",
        },
    )
    assert init_r.status_code in (200, 201), init_r.text
    csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

    if two_members:
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            db.add(
                User(
                    household_id=alex.household_id,
                    display_name="Sam",
                    email="sam@example.com",
                    password_hash=alex.password_hash,
                    role="member",
                )
            )
            db.commit()

    # Seed a synthetic investment account ($500k)
    acc_r = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "vanguard",
            "name": "Synthetic Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 50_000_000,
            "visibility": "household",
        },
    )
    assert acc_r.status_code == 201, acc_r.text

    # Seed Cashflow model with $20k/mo income & $6k/mo expenses -> positive monthly savings
    cf_r = c.put(
        "/api/v1/cashflow/model",
        headers={"X-CSRF-Token": csrf},
        json={
            "income_streams": [
                {"name": "Alex Salary", "amount_minor": 1_000_000, "cadence": "monthly", "owner": "Alex"},
                {"name": "Sam Salary", "amount_minor": 1_000_000, "cadence": "monthly", "owner": "Sam"},
            ],
            "fixed_expenses": [{"name": "Housing", "monthly_amount_minor": 300_000}],
            "everyday_expenses": {"low_minor": 200_000, "typical_minor": 300_000, "high_minor": 400_000, "categories": []},
            "sporadic_buckets": [],
        },
    )
    assert cf_r.status_code == 200, cf_r.text
    return app, c, csrf


def test_household_retirement_turns_off_w2_and_lowers_ending_nw(tmp_path: Path) -> None:
    """Household retirement milestone turns off W-2 contributions after target_year and models retirement drawdown."""
    _app, c, csrf = _setup_synthetic_plan_vault(tmp_path, "vault_ret", two_members=False)
    base_year = date.today().year
    retire_year = base_year + 5

    # Baseline forecast without retirement milestone
    base_fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    base_ending = base_fc["ending_nominal_net_worth_minor"]
    assert all(pt["w2_income_active"] is True and pt["w2_income_factor_bps"] == 10000 for pt in base_fc["points"])
    assert base_fc["milestone_effects"] == []

    # Add household retirement milestone
    ms_r = c.post(
        "/api/v1/projections/milestones",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Early Retirement",
            "category": "retirement",
            "target_year": retire_year,
            "target_amount_minor": 200_000_000,
            "impact_minor": 0,
        },
    )
    assert ms_r.status_code in (200, 201), ms_r.text

    ret_fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    pts_by_yr = {pt["year"]: pt for pt in ret_fc["points"]}

    # Working through retire_year; W-2 off strictly after retire_year
    assert pts_by_yr[retire_year]["w2_income_active"] is True
    assert pts_by_yr[retire_year]["w2_income_factor_bps"] == 10000
    assert pts_by_yr[retire_year + 1]["w2_income_active"] is False
    assert pts_by_yr[retire_year + 1]["w2_income_factor_bps"] == 0
    assert pts_by_yr[retire_year + 1]["annual_contribution_minor"] < 0  # inflation-adjusted retirement drawdown
    assert ret_fc["ending_nominal_net_worth_minor"] < base_ending

    # Verify modeling_effect and top-level milestone_effects
    assert len(ret_fc["milestone_effects"]) == 1
    eff = ret_fc["milestone_effects"][0]
    assert eff["category"] == "retirement"
    assert eff["target_year"] == retire_year
    assert eff["effect"] == f"W-2 income & contributions stop after {retire_year}"
    assert ret_fc["milestones_summary"][0]["modeling_effect"] == eff["effect"]


def test_household_sabbatical_pauses_one_year_and_resumes(tmp_path: Path) -> None:
    """Household sabbatical milestone pauses W-2 contributions in target_year only and resumes in target_year + 1."""
    _app, c, csrf = _setup_synthetic_plan_vault(tmp_path, "vault_sab", two_members=False)
    base_year = date.today().year
    sab_year = base_year + 3

    ms_r = c.post(
        "/api/v1/projections/milestones",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Year-Long Sabbatical",
            "category": "sabbatical",
            "target_year": sab_year,
            "target_amount_minor": 10_000_000,
            "impact_minor": 0,
        },
    )
    assert ms_r.status_code in (200, 201), ms_r.text

    fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    pts_by_yr = {pt["year"]: pt for pt in fc["points"]}

    assert pts_by_yr[sab_year - 1]["w2_income_factor_bps"] == 10000
    assert pts_by_yr[sab_year]["w2_income_active"] is False
    assert pts_by_yr[sab_year]["w2_income_factor_bps"] == 0
    assert pts_by_yr[sab_year]["annual_contribution_minor"] == 0
    assert pts_by_yr[sab_year + 1]["w2_income_active"] is True
    assert pts_by_yr[sab_year + 1]["w2_income_factor_bps"] == 10000
    assert pts_by_yr[sab_year + 1]["annual_contribution_minor"] > 0

    assert len(fc["milestone_effects"]) == 1
    assert fc["milestone_effects"][0]["effect"] == f"W-2 savings paused in {sab_year}"
    assert fc["milestones_summary"][0]["modeling_effect"] == f"W-2 savings paused in {sab_year}"


def test_partner_specific_retirement_scales_to_50_pct_then_zero(tmp_path: Path) -> None:
    """In a 2-member household, retiring Partner 1 scales W-2 to 5000 bps; retiring Partner 2 scales to 0 bps."""
    _app, c, csrf = _setup_synthetic_plan_vault(tmp_path, "vault_partner_ret", two_members=True)
    base_year = date.today().year
    alex_retire = base_year + 4
    sam_retire = base_year + 8

    for title, yr, person in (
        ("Alex Retirement", alex_retire, "Alex"),
        ("Sam Retirement", sam_retire, "Sam"),
    ):
        r = c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf},
            json={
                "title": title,
                "category": "retirement",
                "target_year": yr,
                "target_amount_minor": 150_000_000,
                "impact_minor": 0,
                "linked_person_name": person,
            },
        )
        assert r.status_code in (200, 201), r.text

    fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    pts_by_yr = {pt["year"]: pt for pt in fc["points"]}

    # Before Alex retires: 100%
    assert pts_by_yr[alex_retire]["w2_income_factor_bps"] == 10000
    assert pts_by_yr[alex_retire]["w2_income_active"] is True

    # After Alex retires, before Sam retires: 50%
    assert pts_by_yr[alex_retire + 1]["w2_income_factor_bps"] == 5000
    assert pts_by_yr[alex_retire + 1]["w2_income_active"] is True
    assert pts_by_yr[sam_retire]["w2_income_factor_bps"] == 5000

    # After both retire: 0%
    assert pts_by_yr[sam_retire + 1]["w2_income_factor_bps"] == 0
    assert pts_by_yr[sam_retire + 1]["w2_income_active"] is False

    effects_by_person = {e["linked_person_name"]: e["effect"] for e in fc["milestone_effects"]}
    assert effects_by_person["Alex"] == f"Alex's W-2 income stops after {alex_retire}"
    assert effects_by_person["Sam"] == f"Sam's W-2 income stops after {sam_retire}"
