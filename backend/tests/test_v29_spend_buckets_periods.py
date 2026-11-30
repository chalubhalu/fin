"""v2.9.0 tests: Monthly, Quarterly, and Annual support for Flex Budget spend buckets."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_flex_budget_monthly_quarterly_annual_periods(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v29_flex_periods", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        chk = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
            },
        ).json()

        cats_resp = c.get("/api/v1/categories").json()
        cats = cats_resp.get("categories", cats_resp) if isinstance(cats_resp, dict) else cats_resp
        dining_cat = next((x for x in cats if "dining" in x["name"].lower() or "food" in x["name"].lower()), None)
        if dining_cat is None:
            dining_cat = c.post(
                "/api/v1/categories",
                headers={"X-CSRF-Token": csrf},
                json={"name": "Dining", "group_type": "expense"},
            ).json()

        # Configure flex budget for 2026-11: $10k/mo income, $3k fixed, $1k non_monthly, $2k flexible
        put_res = c.put(
            "/api/v1/budgets/flex?scope=household",
            headers={"X-CSRF-Token": csrf},
            json={
                "month": "2026-11",
                "expected_income_minor": 1_000_000,
                "buckets": {
                    "fixed": {"target_minor": 300_000},
                    "non_monthly": {"target_minor": 100_000},
                    "flexible": {"target_minor": 200_000},
                },
                "category_mappings": [
                    {"category_id": dining_cat["id"], "bucket": "flexible", "target_minor": 150_000}
                ],
            },
        )
        assert put_res.status_code == 200, put_res.text

        # Import spending across Q1, Q4 (Oct, Nov, Dec) in 2026
        prev = c.post(
            "/api/v1/imports/preview",
            headers={"X-CSRF-Token": csrf},
            files={
                "file": (
                    "txs.csv",
                    (
                        "Date,Description,Amount\n"
                        "2026-02-15,Winter Bistro,-400.00\n"
                        "2026-10-10,Oct Bistro,-500.00\n"
                        "2026-11-12,Nov Bistro,-600.00\n"
                        "2026-12-20,Dec Bistro,-700.00\n"
                    ).encode("utf-8"),
                    "text/csv",
                )
            },
            data={"account_id": chk["id"], "preset_id": "stanford_fcu"},
        )
        assert prev.status_code == 200, prev.text
        commit = c.post(
            "/api/v1/imports/commit",
            headers={"X-CSRF-Token": csrf},
            json={"preview_token": prev.json()["preview_token"]},
        )
        assert commit.status_code == 201, commit.text

        txs = c.get(f"/api/v1/transactions?account_id={chk['id']}").json()["items"]
        for tx in txs:
            c.patch(
                f"/api/v1/transactions/{tx['id']}",
                headers={"X-CSRF-Token": csrf},
                json={"category_id": dining_cat["id"]},
            )

        # 1. Monthly (2026-11): 1x targets, Nov actual ($600)
        m_res = c.get("/api/v1/budgets/flex?month=2026-11&scope=household&period=monthly")
        assert m_res.status_code == 200, m_res.text
        m_data = m_res.json()
        assert m_data["period"] == "monthly"
        assert m_data["period_label"] == "2026-11"
        assert m_data["expected_income_minor"] == 1_000_000
        assert m_data["flexible_target_minor"] == 200_000
        assert m_data["flexible_spent_minor"] == 60_000
        assert m_data["safe_to_spend_minor"] == 140_000
        m_flex = next(b for b in m_data["buckets"] if b["bucket"] == "flexible")
        assert m_flex["utilization_bps"] == 3000

        # 2. Quarterly (Q4 2026): 3x targets, Oct+Nov+Dec actuals ($500 + $600 + $700 = $1,800)
        q_res = c.get("/api/v1/budgets/flex?month=2026-11&scope=household&period=quarterly")
        assert q_res.status_code == 200, q_res.text
        q_data = q_res.json()
        assert q_data["period"] == "quarterly"
        assert q_data["period_label"] == "Q4 2026"
        assert q_data["expected_income_minor"] == 3_000_000
        assert q_data["total_budgeted_minor"] == 1_800_000
        assert q_data["flexible_target_minor"] == 600_000
        assert q_data["flexible_spent_minor"] == 180_000
        assert q_data["safe_to_spend_minor"] == 420_000
        q_flex = next(b for b in q_data["buckets"] if b["bucket"] == "flexible")
        assert q_flex["utilization_bps"] == 3000
        assert q_flex["remaining_minor"] == 420_000

        # 3. Annual (2026): 12x targets, full-year actuals ($400 + $500 + $600 + $700 = $2,200)
        a_res = c.get("/api/v1/budgets/flex?month=2026-11&scope=household&period=annual")
        assert a_res.status_code == 200, a_res.text
        a_data = a_res.json()
        assert a_data["period"] == "annual"
        assert a_data["period_label"] == "2026"
        assert a_data["expected_income_minor"] == 12_000_000
        assert a_data["total_budgeted_minor"] == 7_200_000
        assert a_data["flexible_target_minor"] == 2_400_000
        assert a_data["flexible_spent_minor"] == 220_000
        assert a_data["safe_to_spend_minor"] == 2_180_000
        a_flex = next(b for b in a_data["buckets"] if b["bucket"] == "flexible")
        assert a_flex["utilization_bps"] == 917
