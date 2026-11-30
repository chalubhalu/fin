"""v0.8 tests: Future Net Worth projections, visual milestones, and 4-pillar read-only advisor."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from tests.conftest import init_and_get_csrf


def test_projections_compound_growth_milestones_and_what_if_simulate(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    me = client.get("/api/v1/auth/me").json()["user"]

    client.put(
        "/api/v1/household/demographics",
        headers={"X-CSRF-Token": csrf},
        json={
            "partner_ages": [{"user_id": me["id"], "birth_year": 1990}],
            "dependents": [{"name": "Maya", "birth_year": 2022, "relationship": "child"}],
        },
    )

    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "vanguard",
            "name": "Vanguard IRA",
            "account_class": "retirement",
            "account_subtype": "roth_ira",
            "is_liability": False,
            "current_balance_minor": 10_000_000,  # $100,000
        },
    ).json()

    # Save assumptions: 7.00% return, $1,000/mo contribution, 2.50% inflation, 10-year horizon
    put_a = client.put(
        "/api/v1/projections/assumptions",
        headers={"X-CSRF-Token": csrf},
        json={
            "inflation_bps": 250,
            "horizon_years": 10,
            "account_assumptions": [
                {
                    "account_id": acc["id"],
                    "expected_annual_return_bps": 700,
                    "monthly_contribution_minor": 100_000,
                }
            ],
        },
    )
    assert put_a.status_code == 200

    base_year = date.today().year
    m_res = client.post(
        "/api/v1/projections/milestones",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Home Down Payment",
            "target_year": base_year + 5,
            "category": "home",
            "target_amount_minor": 15_000_000,
            "impact_minor": -5_000_000,
            "linked_person_name": "Alex",
        },
    )
    assert m_res.status_code == 201
    m_id = m_res.json()["milestone"]["id"]

    fc = client.get("/api/v1/projections/forecast?scope=household").json()
    assert fc["starting_net_worth_minor"] == 10_000_000
    assert fc["ending_nominal_net_worth_minor"] > fc["ending_real_net_worth_minor"]
    assert len(fc["points"]) == 11
    pt_y5 = fc["points"][5]
    assert len(pt_y5["milestones_hit"]) == 1
    assert pt_y5["milestones_hit"][0]["title"] == "Home Down Payment"
    assert pt_y5["partner_ages"][0]["age"] == (base_year + 5) - 1990
    assert pt_y5["dependent_ages"][0]["age"] == (base_year + 5) - 2022

    # Transient simulate with 10% return gives higher ending net worth without mutating saved assumptions
    sim = client.post(
        "/api/v1/projections/simulate?scope=household",
        headers={"X-CSRF-Token": csrf},
        json={
            "account_assumptions": [
                {
                    "account_id": acc["id"],
                    "expected_annual_return_bps": 1000,
                    "monthly_contribution_minor": 100_000,
                }
            ]
        },
    ).json()
    assert sim["ending_nominal_net_worth_minor"] > fc["ending_nominal_net_worth_minor"]

    assert client.delete(f"/api/v1/projections/milestones/{m_id}", headers={"X-CSRF-Token": csrf}).status_code == 200


def test_advisor_recommendations_and_dismissal(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    me = client.get("/api/v1/auth/me").json()["user"]

    # Create high-cash account to trigger portfolio-cash-drag
    client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Chase Savings",
            "account_class": "depository",
            "account_subtype": "savings",
            "is_liability": False,
            "current_balance_minor": 5_000_000,
        },
    )

    # Create paystub with $0 tax withheld to trigger tax safe-harbor gap
    client.post(
        "/api/v1/tax/paystubs/ingest",
        headers={"X-CSRF-Token": csrf},
        json={
            "partner_user_id": me["id"],
            "source_type": "manual",
            "pay_date": date.today().isoformat(),
            "ytd_gross_minor": 10_000_000,
            "ytd_fed_withheld_minor": 0,
            "ytd_ca_withheld_minor": 0,
            "ytd_pretax_hsa_minor": 200_000,
            "pay_periods_per_year": 24,
            "periods_elapsed": 12,
        },
    )

    adv = client.get("/api/v1/advisor/recommendations?scope=household").json()
    assert "Educational decision-support only" in adv["disclaimer"]
    pillars = {r["pillar"] for r in adv["recommendations"]}
    assert "portfolio" in pillars
    assert "tax" in pillars

    first_id = adv["recommendations"][0]["id"]
    dis = client.post(f"/api/v1/advisor/recommendations/{first_id}/dismiss", headers={"X-CSRF-Token": csrf})
    assert dis.status_code == 200
    assert dis.json() == {"id": first_id, "dismissed": True}

    adv2 = client.get("/api/v1/advisor/recommendations?scope=household").json()
    assert all(r["id"] != first_id for r in adv2["recommendations"])


def test_concurrent_get_or_create_projections_and_tax(client: TestClient) -> None:
    from concurrent.futures import ThreadPoolExecutor

    init_and_get_csrf(client)
    endpoints = [
        "/api/v1/projections/assumptions",
        "/api/v1/projections/forecast?scope=household",
        "/api/v1/tax/profile?tax_year=2026",
        "/api/v1/tax/estimate?tax_year=2026",
    ] * 3
    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = list(pool.map(lambda ep: client.get(ep).status_code, endpoints))
    assert all(code == 200 for code in codes), codes
