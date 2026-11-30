"""v2.1.0 tests: Wealth Start Date, normalized historical Net Worth + projections overlay, and account snapshots."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_wealth_start_date_normalized_history_and_projections(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v21_nw", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "mask_last4": "7777",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 12_000_000,
                "visibility": "household",
            },
        ).json()

        # Log an earlier real account snapshot in 2024
        snap = c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": "2024-06-01", "balance_minor": 8_000_000},
        )
        assert snap.status_code == 201, snap.text

        # Restore live current balance with today's snapshot
        snap_today = c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": date.today().isoformat(), "balance_minor": 12_000_000},
        )
        assert snap_today.status_code == 201, snap_today.text

        # Set wealth_start_date = 2020-01-01, starting_net_worth_minor = $10,000 (1,000,000 minor)
        ws = c.put(
            "/api/v1/net-worth/settings",
            headers={"X-CSRF-Token": csrf},
            json={"wealth_start_date": "2020-01-01", "starting_net_worth_minor": 1_000_000},
        )
        assert ws.status_code == 200, ws.text
        assert ws.json() == {"wealth_start_date": "2020-01-01", "starting_net_worth_minor": 1_000_000}

        hist = c.get("/api/v1/net-worth/history?range=ALL&include_projection=true&projection_years=5").json()
        assert hist["wealth_start_date"] == "2020-01-01"
        assert hist["starting_net_worth_minor"] == 1_000_000
        assert hist["since_start_cagr_bps"] is not None and hist["since_start_cagr_bps"] > 0

        pts = hist["points"]
        assert len(pts) >= 6
        assert pts[0]["date"] == "2020-01-01"
        assert pts[0]["net_worth_minor"] == 1_000_000
        assert pts[0]["is_interpolated"] is True
        assert pts[0]["growth_pct_bps"] == 0
        # Real 2024-06-01 snapshot is honored exactly
        pt_2024 = next(p for p in pts if p["date"] == "2024-06-01")
        assert pt_2024["net_worth_minor"] == 8_000_000
        assert pt_2024["is_interpolated"] is False
        assert pt_2024["growth_pct_bps"] == 70000  # +700%

        proj = hist["projected_points"]
        assert len(proj) == 5
        assert all(p["is_projected"] is True and p["is_interpolated"] is False for p in proj)
        assert proj[-1]["net_worth_minor"] > pts[-1]["net_worth_minor"]


def test_account_snapshots_history_endpoint(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v21_snaps", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()

        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": "2025-01-15", "balance_minor": 4_000_000},
        )
        c.post(
            f"/api/v1/accounts/{acc['id']}/snapshots",
            headers={"X-CSRF-Token": csrf},
            json={"snapshot_date": "2026-01-15", "balance_minor": 5_000_000},
        )

        res = c.get(f"/api/v1/accounts/{acc['id']}/snapshots")
        assert res.status_code == 200, res.text
        data = res.json()
        assert data["account_id"] == acc["id"]
        assert data["account_name"] == "Vanguard 401k"
        assert [s["snapshot_date"] for s in data["snapshots"]] == [
            "2025-01-15",
            "2026-01-15",
            date.today().isoformat(),
        ]
        assert [s["balance_minor"] for s in data["snapshots"]] == [4_000_000, 5_000_000, 5_000_000]
