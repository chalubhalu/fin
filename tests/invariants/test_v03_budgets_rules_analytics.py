"""Independent QA invariants for v0.3 Flex Budgeting, Categorization Rules, and Analytics."""

from __future__ import annotations

from pathlib import Path
import sys
import pytest
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _init_v03_client(tmp_path: Path) -> tuple[TestClient, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v03", deployment_mode="local"))
    client = TestClient(app, base_url="http://127.0.0.1:8420")
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "QA v0.3 Household",
            "display_name": "Alice",
            "email": "alice@example.com",
            "passphrase": "qa-correct-horse-battery-staple",
        },
    )
    assert res.status_code == 201, res.text
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, csrf


def test_v03_flex_budget_safe_to_spend_and_transfer_exclusion(tmp_path: Path) -> None:
    """Verify exact integer-cent Safe-to-Spend math and exclusion of internal transfers."""
    client, csrf = _init_v03_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # Seed checking + credit card via existing golden fixtures for 2026-01
    chk = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "stanford_fcu",
            "name": "Stanford FCU Checking",
            "mask_last4": "4321",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 1_262_457,
        },
    ).json()["id"]
    cc = client.post(
        "/api/v1/accounts/manual",
        headers=headers,
        json={
            "institution_id": "chase",
            "name": "Chase Credit Card",
            "mask_last4": "8888",
            "account_class": "credit",
            "account_subtype": "credit_card",
            "is_liability": True,
            "current_balance_minor": 150_000,
        },
    ).json()["id"]

    parsers_dir = REPO_ROOT / "tests" / "fixtures" / "parsers"
    for acct_id, preset, fname in [(chk, "ofx_qfx", "stanford_fcu.ofx"), (cc, "chase", "chase_credit.csv")]:
        prev = client.post(
            "/api/v1/imports/preview",
            headers=headers,
            data={"account_id": acct_id, "preset_id": preset},
            files={"file": (fname, (parsers_dir / fname).read_bytes(), "application/octet-stream")},
        ).json()
        client.post("/api/v1/imports/commit", headers=headers, json={"preview_token": prev["preview_token"]})

    client.post("/api/v1/transactions/match-transfers", headers=headers)

    # Configure Flex Budget for 2026-01
    put_res = client.put(
        "/api/v1/budgets/flex",
        headers=headers,
        json={
            "month": "2026-01",
            "expected_income_minor": 500_000,
            "buckets": {
                "fixed": {"target_minor": 200_000},
                "non_monthly": {"target_minor": 50_000},
                "flexible": {"target_minor": 100_000},
            },
            "category_mappings": [],
        },
    )
    assert put_res.status_code == 200, put_res.text

    flex = client.get("/api/v1/budgets/flex?month=2026-01&scope=household").json()
    assert flex["total_budgeted_minor"] == 350_000
    assert flex["safe_to_spend_minor"] == flex["flexible_target_minor"] - flex["flexible_spent_minor"]
    # $1,500.00 internal transfer MUST NOT appear in total_spent_minor (actual spend is $328.30 = 32830 minor)
    assert flex["total_spent_minor"] == 32_830
    assert flex["actual_income_minor"] == 425_000


@pytest.mark.parametrize(
    "unsafe_pattern",
    [
        "(a+)+$",
        "(a|aa)+$",
        "([a-zA-Z]+)*b",
        "a" * 257,
    ],
)
def test_v03_redos_rules_rejected(tmp_path: Path, unsafe_pattern: str) -> None:
    """SEC #31: Unsafe / catastrophic-backtracking or >256 char regex patterns MUST return 422."""
    client, csrf = _init_v03_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}
    res = client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "name": "Evil ReDoS Rule",
            "match_field": "merchant",
            "match_operator": "regex",
            "match_value": unsafe_pattern,
            "mark_as_transfer": False,
        },
    )
    assert res.status_code == 422, f"Unsafe regex {unsafe_pattern!r} was not rejected: {res.status_code} {res.text}"


def test_v03_rules_apply_and_analytics_endpoints(tmp_path: Path) -> None:
    """Verify categorization rule dry_run/apply and net-worth/history + portfolio/performance invariants."""
    client, csrf = _init_v03_client(tmp_path)
    headers = {"X-CSRF-Token": csrf, "Origin": "http://127.0.0.1:8420"}

    # Create rule
    rule_res = client.post(
        "/api/v1/rules",
        headers=headers,
        json={
            "name": "Grocery Normalize",
            "priority": 10,
            "match_field": "description",
            "match_operator": "contains",
            "match_value": "WHOLE FOODS",
            "assign_merchant_name": "Whole Foods Market",
        },
    )
    assert rule_res.status_code == 201, rule_res.text
    rule_id = rule_res.json()["id"]

    rules = client.get("/api/v1/rules").json()["rules"]
    assert any(r["id"] == rule_id for r in rules)

    apply_dry = client.post("/api/v1/rules/apply", headers=headers, json={"dry_run": True})
    assert apply_dry.status_code == 200
    assert apply_dry.json()["dry_run"] is True

    # Delete rule
    del_res = client.delete(f"/api/v1/rules/{rule_id}", headers=headers)
    assert del_res.status_code == 200 and del_res.json()["deleted"] is True

    # Analytics endpoints
    hist = client.get("/api/v1/net-worth/history?scope=household&range=1Y")
    assert hist.status_code == 200, hist.text
    hdata = hist.json()
    assert hdata["period_change_minor"] == hdata["current_net_worth_minor"] - hdata["period_start_net_worth_minor"]

    perf = client.get("/api/v1/portfolio/performance?scope=household")
    assert perf.status_code == 200, perf.text
    pdata = perf.json()
    assert isinstance(pdata["total_market_value_minor"], int)
    assert pdata["unrealized_gain_minor"] is None or isinstance(pdata["unrealized_gain_minor"], int)
