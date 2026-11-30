"""v0.3 tests: Flex Budgeting, ReDoS-safe Categorization Rules, Net Worth History, and Portfolio Performance."""

from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from app.security.logging import _scrub
from tests.conftest import init_and_get_csrf


def test_basic_auth_url_log_redaction() -> None:
    scrubbed = _scrub("Fetching https://user123:supersecret@bridge.simplefin.org/simplefin/accounts")
    assert "supersecret" not in scrubbed
    assert "user123" not in scrubbed
    assert "https://[REDACTED]@bridge.simplefin.org/simplefin/accounts" in scrubbed


def test_flex_budgeting_safe_to_spend_and_scope(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 500000,
        },
    ).json()

    cats = client.get("/api/v1/categories").json()["categories"]
    groceries = next(c for c in cats if c["name"] == "Groceries")
    housing = next(c for c in cats if c["name"] == "Housing & Utilities")

    # Import November 2026 transactions: +$10,000 salary, -$3,000 rent, -$600 groceries
    csv_bytes = (
        b"Date,Description,Amount\n"
        b"2026-11-01,Payroll,10000.00\n"
        b"2026-11-02,Apartment Rent,-3000.00\n"
        b"2026-11-05,Whole Foods,-600.00\n"
    )
    prev = client.post(
        "/api/v1/imports/preview",
        headers={"X-CSRF-Token": csrf},
        files={"file": ("nov.csv", csv_bytes, "text/csv")},
        data={"account_id": acc["id"], "preset_id": "stanford_fcu"},
    ).json()
    client.post("/api/v1/imports/commit", headers={"X-CSRF-Token": csrf}, json={"preview_token": prev["preview_token"]})

    # Categorize via rules
    r1 = client.post(
        "/api/v1/rules",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "Rent Rule",
            "match_field": "description",
            "match_operator": "contains",
            "match_value": "Apartment Rent",
            "assign_category_id": housing["id"],
        },
    )
    assert r1.status_code == 201
    r2 = client.post(
        "/api/v1/rules",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "Groceries Rule",
            "match_field": "description",
            "match_operator": "regex",
            "match_value": r"^Whole\s+Foods$",
            "assign_category_id": groceries["id"],
        },
    )
    assert r2.status_code == 201

    apply_res = client.post("/api/v1/rules/apply", headers={"X-CSRF-Token": csrf}, json={"dry_run": False}).json()
    assert apply_res["updated_count"] == 2

    # Set Flex Budget targets
    put_res = client.put(
        "/api/v1/budgets/flex?scope=household",
        headers={"X-CSRF-Token": csrf},
        json={
            "month": "2026-11",
            "expected_income_minor": 1000000,
            "buckets": {
                "fixed": {"target_minor": 350000},
                "non_monthly": {"target_minor": 50000},
                "flexible": {"target_minor": 200000},
            },
            "category_mappings": [
                {"category_id": housing["id"], "bucket": "fixed", "target_minor": 300000},
                {"category_id": groceries["id"], "bucket": "flexible", "target_minor": 80000},
            ],
        },
    )
    assert put_res.status_code == 200, put_res.text
    flex = put_res.json()
    assert flex["actual_income_minor"] == 1000000
    assert flex["flexible_target_minor"] == 200000
    assert flex["flexible_spent_minor"] == 60000
    assert flex["safe_to_spend_minor"] == 140000


def test_redos_unsafe_regex_rejected(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    bad = client.post(
        "/api/v1/rules",
        headers={"X-CSRF-Token": csrf},
        json={
            "name": "Evil ReDoS",
            "match_field": "description",
            "match_operator": "regex",
            "match_value": "(a+)+$",
        },
    )
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "VALIDATION_ERROR"


def test_net_worth_history_and_portfolio_performance(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)
    acc = client.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Schwab",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 300000,
        },
    ).json()
    client.post(
        f"/api/v1/accounts/{acc['id']}/snapshots",
        headers={"X-CSRF-Token": csrf},
        json={
            "snapshot_date": date.today().isoformat(),
            "balance_minor": 300000,
            "holdings": [
                {
                    "symbol": "VTI",
                    "name": "Vanguard Total Stock",
                    "asset_class": "us_equity",
                    "quantity_decimal": "10",
                    "unit_price_decimal": "250.00",
                    "cost_basis_minor": 200000,
                },
                {
                    "symbol": "VXUS",
                    "name": "Vanguard Total Intl",
                    "asset_class": "intl_equity",
                    "quantity_decimal": "10",
                    "unit_price_decimal": "50.00",
                    "cost_basis_minor": 60000,
                },
            ],
        },
    )

    hist = client.get("/api/v1/net-worth/history?scope=household&range=1Y").json()
    assert hist["current_net_worth_minor"] == 300000
    assert len(hist["points"]) >= 1

    perf = client.get("/api/v1/portfolio/performance?scope=household").json()
    assert perf["total_market_value_minor"] == 300000
    assert perf["unrealized_gain_minor"] == 40000
    assert len(perf["top_gainers"]) == 1
    assert perf["top_gainers"][0]["symbol"] == "VTI"
    assert len(perf["top_losers"]) == 1
    assert perf["top_losers"][0]["symbol"] == "VXUS"
