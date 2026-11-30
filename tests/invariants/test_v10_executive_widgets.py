"""Independent QA tests for v1.0.0: Flagship Executive Dashboard Widgets (Events, Fed/CA Tax Cards, Twin Arc Gauges & 3-Level Sankey)."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _init_v100_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v100", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Wealth OS Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v100_executive_widgets_math_and_invariants(tmp_path: Path) -> None:
    """Verify events/upcoming, federal/state tax summary, twin arc allocation bps==10000, and 3-level Sankey."""
    client, uid, csrf = _init_v100_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Create Bank Checking ($50,000) & Brokerage ($250,000) & 401k ($150,000)
    brok_id = None
    for name, inst, cls, sub, bal in [
        ("Alex Checking", "chase", "cash", "checking", 5_000_000),
        ("Vanguard Brokerage", "vanguard", "investment", "brokerage", 25_000_000),
        ("Fidelity 401k", "schwab", "retirement", "401k", 15_000_000),
    ]:
        r = client.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": inst,
                "name": name,
                "mask_last4": "1234",
                "account_class": cls,
                "account_subtype": sub,
                "is_liability": False,
                "current_balance_minor": bal,
            },
        )
        assert r.status_code == 201, r.text
        if name == "Vanguard Brokerage":
            brok_id = r.json()["id"]

    # Seed synthetic holdings into Vanguard Brokerage via /snapshots so allocation_by_asset_type is populated
    snap_res = client.post(
        f"/api/v1/accounts/{brok_id}/snapshots",
        headers=h,
        json={
            "snapshot_date": date.today().isoformat(),
            "balance_minor": 25_000_000,
            "holdings": [
                {"symbol": "VTI", "name": "Total US Stock", "asset_class": "us_equity", "quantity_decimal": "600", "unit_price_decimal": "250.00"},
                {"symbol": "VXUS", "name": "Total Intl Stock", "asset_class": "intl_equity", "quantity_decimal": "1000", "unit_price_decimal": "60.00"},
                {"symbol": "BND", "name": "Total Bond", "asset_class": "fixed_income", "quantity_decimal": "500", "unit_price_decimal": "80.00"},
            ],
        },
    )
    assert snap_res.status_code in (200, 201), snap_res.text

    # Add paystub for Tax Federal/State cards
    assert client.post(
        "/api/v1/tax/paystubs/ingest",
        headers=h,
        json={
            "user_id": uid,
            "employer_name": "Acme Corp",
            "pay_date": "2026-11-15",
            "pay_periods_per_year": 24,
            "periods_elapsed": 21,
            "ytd_gross_minor": 21_000_000,
            "ytd_fed_withheld_minor": 3_800_000,
            "ytd_ca_withheld_minor": 1_600_000,
            "ytd_pretax_401k_minor": 2_000_000,
        },
    ).status_code == 201

    # Add a near-term milestone (<= 365 days) and a long-horizon milestone (> 1 year, must be excluded)
    assert client.post(
        "/api/v1/projections/milestones",
        headers=h,
        json={
            "title": "Near-Term Emergency Target",
            "category": "custom",
            "target_year": date.today().year,
            "target_amount_minor": 5_000_000,
            "impact_minor": 0,
        },
    ).status_code == 201
    assert client.post(
        "/api/v1/projections/milestones",
        headers=h,
        json={
            "title": "College 529 Target",
            "category": "college_529",
            "target_year": date.today().year + 5,
            "target_amount_minor": 15_000_000,
            "impact_minor": 0,
        },
    ).status_code == 201

    # 1. GET /api/v1/events/upcoming
    ev_res = client.get("/api/v1/events/upcoming?scope=household")
    assert ev_res.status_code == 200, ev_res.text
    events = ev_res.json()["events"]
    assert len(events) >= 2
    due_dates = [e["due_date"] for e in events]
    assert due_dates == sorted(due_dates), "Events must be sorted ascending by due_date"
    assert any(e["kind"] == "tax_deadline" for e in events)
    assert any(e["kind"] == "milestone" and "Near-Term" in e["title"] for e in events)
    assert all("College 529" not in e["title"] for e in events), "Milestones >365d must be excluded"

    # 2. GET /api/v1/tax/estimate (federal & state sub-objects)
    tax_res = client.get("/api/v1/tax/estimate?tax_year=2026&scope=household")
    assert tax_res.status_code == 200, tax_res.text
    tax = tax_res.json()
    for key in ("federal", "state"):
        sub = tax[key]
        assert sub["balance_due_minor"] == sub["estimated_tax_minor"] - sub["taxes_paid_minor"]
        expected_rate = round((sub["estimated_tax_minor"] / max(sub["taxable_income_minor"], 1)) * 10000)
        assert abs(sub["effective_rate_bps"] - expected_rate) <= 1
    assert tax["state"]["state_code"] == "CA"

    # 3. GET /api/v1/portfolio/summary (twin 180-deg gauge arrays sum to 10000 bps)
    port_res = client.get("/api/v1/portfolio/summary?scope=household")
    assert port_res.status_code == 200, port_res.text
    port = port_res.json()
    assert sum(b["pct_bps"] for b in port["allocation_by_asset_type"]) == 10000
    assert sum(b["pct_bps"] for b in port["allocation_by_account_type"]) == 10000

    # 4. GET /api/v1/cashflow/summary?include_transfers=false (3-level Sankey)
    cf_res = client.get("/api/v1/cashflow/summary?scope=household&include_transfers=false")
    assert cf_res.status_code == 200, cf_res.text
    cf = cf_res.json()
    assert cf["include_transfers"] is False
    assert cf["net_cashflow_minor"] == cf["income_total_minor"] - cf["expense_total_minor"]
    node_ids = {n["id"] for n in cf["sankey_nodes"]}
    for link in cf["sankey_links"]:
        assert link["amount_minor"] > 0
        assert link["source"] in node_ids and link["target"] in node_ids
