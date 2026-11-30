"""v1.0.0 tests: Upcoming events, Federal/State tax card, normalized portfolio arc allocations, and 3-level Cashflow Sankey."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v10_executive_widget_apis_and_couple_isolation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v10_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Enroll Partner Sam
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "display_name": "Sam",
                "email": "sam@example.com",
                "passphrase": "sam-passphrase-456",
                "role": "partner",
            },
        )
        assert m_res.status_code == 201
        sam_id = m_res.json()["member"]["id"]

        # 1. Create accounts across Retirement, Education, Bank, and Investments + a Private stale account
        ret_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "fidelity",
                "name": "Alex 401(k)",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 35000000,
                "visibility": "household",
            },
        ).json()
        edu_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "vanguard",
                "name": "College 529",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 4500000,
                "visibility": "household",
            },
        ).json()
        chk_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Household Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 8500000,
                "visibility": "household",
            },
        ).json()
        priv_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "schwab",
                "name": "Alex Secret Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 22000000,
                "visibility": "private",
            },
        ).json()

        # Add holdings via /snapshots
        for acc_id, bal, holdings in [
            (
                ret_acc["id"],
                35000000,
                [
                    {"symbol": "VTI", "name": "Total US Stock", "asset_class": "us_equity", "quantity_decimal": "1000", "unit_price_decimal": "250.00"},
                    {"symbol": "VXUS", "name": "Total Intl Stock", "asset_class": "intl_equity", "quantity_decimal": "1000", "unit_price_decimal": "100.00"},
                ],
            ),
            (
                edu_acc["id"],
                4500000,
                [{"symbol": "BND", "name": "Total Bond", "asset_class": "fixed_income", "quantity_decimal": "500", "unit_price_decimal": "90.00"}],
            ),
            (
                chk_acc["id"],
                8500000,
                [{"symbol": "VMFXX", "name": "Cash Reserves", "asset_class": "cash", "quantity_decimal": "85000", "unit_price_decimal": "1.00"}],
            ),
        ]:
            s_res = c.post(
                f"/api/v1/accounts/{acc_id}/snapshots",
                headers={"X-CSRF-Token": csrf_a},
                json={"snapshot_date": date.today().isoformat(), "balance_minor": bal, "holdings": holdings},
            )
            assert s_res.status_code in (200, 201), s_res.text

        # Mark Alex Secret Brokerage stale in DB so it triggers a sync_alert ONLY for Alex
        engine = app.state.vault_runtime.engine
        old_ts = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "UPDATE accounts SET sync_health = 'stale', last_synced_at = ? WHERE id = ?",
                (old_ts, priv_acc["id"]),
            )

        port = c.get("/api/v1/portfolio/summary?scope=household").json()
        assert len(port["allocation_by_asset_type"]) == 5
        assert sum(b["pct_bps"] for b in port["allocation_by_asset_type"]) == 10000
        assert len(port["allocation_by_account_type"]) == 4
        assert sum(b["pct_bps"] for b in port["allocation_by_account_type"]) == 10000

        # 2. Tax estimate Federal | State sub-objects
        pay_res = c.post(
            "/api/v1/tax/paystubs/ingest",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "tax_year": 2026,
                "employer_name": "Acme Corp",
                "pay_date": "2026-06-30",
                "ytd_gross_minor": 15000000,
                "ytd_fed_withheld_minor": 2600000,
                "ytd_ca_withheld_minor": 1100000,
                "ytd_pretax_401k_minor": 1200000,
                "pay_periods_per_year": 24,
                "periods_elapsed": 12,
            },
        )
        assert pay_res.status_code == 201
        tax = c.get("/api/v1/tax/estimate?tax_year=2026&scope=household").json()
        assert tax["federal"]["label"] == "Federal"
        assert tax["federal"]["balance_due_minor"] == tax["federal"]["estimated_tax_minor"] - tax["federal"]["taxes_paid_minor"]
        assert tax["state"]["label"] == "State"
        assert tax["state"]["state_code"] == "CA"
        assert tax["state"]["balance_due_minor"] == tax["state"]["estimated_tax_minor"] - tax["state"]["taxes_paid_minor"]

        # 3. Forecast milestone (within 1 year) + Upcoming events (long-horizon >1yr filtered out)
        ms_near = c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "title": "Emergency Fund Top-Up",
                "target_year": date.today().year,
                "category": "custom",
                "target_amount_minor": 5000000,
                "impact_minor": 5000000,
            },
        )
        assert ms_near.status_code == 201
        ms_far = c.post(
            "/api/v1/projections/milestones",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "title": "Retirement Target 2045",
                "target_year": date.today().year + 5,
                "category": "retirement",
                "target_amount_minor": 200000000,
                "impact_minor": 200000000,
            },
        )
        assert ms_far.status_code == 201

        ev_alex = c.get("/api/v1/events/upcoming?scope=household").json()
        kinds = {e["kind"] for e in ev_alex["events"]}
        titles = {e["title"] for e in ev_alex["events"]}
        assert "tax_deadline" in kinds
        assert "milestone" in kinds
        assert "sync_alert" in kinds
        assert "Emergency Fund Top-Up" in titles
        assert "Retirement Target 2045" not in titles
        due_dates = [e["due_date"] for e in ev_alex["events"]]
        assert due_dates == sorted(due_dates)

        # 4. Cashflow 3-level Sankey + include_transfers toggle
        csv_data = "\n".join(
            [
                "Date,Description,Amount",
                "2026-01-05,ACME PAYROLL DIRECT DEPOSIT,9000.00",
                "2026-01-10,RIVERDALE APARTMENTS RENT,-3500.00",
                "2026-01-15,WHOLE FOODS MARKET,-600.00",
                "2026-01-20,INTERNAL TRANSFER TO SAVINGS,-1500.00",
            ]
        )
        prev = c.post(
            "/api/v1/imports/preview",
            headers={"X-CSRF-Token": csrf_a},
            data={"account_id": chk_acc["id"], "preset_id": "stanford_fcu"},
            files={"file": ("jan.csv", csv_data.encode("utf-8"), "text/csv")},
        )
        assert prev.status_code == 200, prev.text
        c.post(
            "/api/v1/imports/commit",
            headers={"X-CSRF-Token": csrf_a},
            json={"preview_token": prev.json()["preview_token"]},
        )
        # Mark the internal transfer row
        with engine.begin() as conn:
            conn.exec_driver_sql(
                "UPDATE transactions SET is_internal_transfer = 1 WHERE description_raw LIKE '%INTERNAL TRANSFER%'"
            )

        cf_clean = c.get("/api/v1/cashflow/summary?scope=household&month=2026-01&months=1&include_transfers=false").json()
        assert cf_clean["include_transfers"] is False
        assert cf_clean["income_total_minor"] == 900000
        assert cf_clean["expense_total_minor"] == 410000
        assert cf_clean["net_cashflow_minor"] == 490000

        node_ids = {n["id"] for n in cf_clean["sankey_nodes"]}
        levels = {n["level"] for n in cf_clean["sankey_nodes"]}
        assert levels == {0, 1, 2, 3}
        assert len(cf_clean["sankey_links"]) >= 4
        for lk in cf_clean["sankey_links"]:
            assert lk["amount_minor"] > 0
            assert lk["source"] in node_ids
            assert lk["target"] in node_ids

        cf_with_xfers = c.get("/api/v1/cashflow/summary?scope=household&month=2026-01&include_transfers=true").json()
        assert cf_with_xfers["include_transfers"] is True
        assert cf_with_xfers["expense_total_minor"] == 560000

        # 5. Couple isolation: Sam MUST NOT see Alex's private stale account in /events/upcoming
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        sam_unlock = c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        assert sam_unlock.status_code == 200
        ev_sam = c.get("/api/v1/events/upcoming?scope=household").json()
        assert not any(e["kind"] == "sync_alert" and "Secret Brokerage" in e["title"] for e in ev_sam["events"])
