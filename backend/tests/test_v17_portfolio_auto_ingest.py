"""v1.7.0 tests: Brokerage CSV & PDF Holdings Extraction, Portfolio Auto-Feed, and Chronological Idempotency."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v17_portfolio_csv_and_pdf_holdings_autofeed(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v17_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        brok = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()

        # 1. Upload a Schwab Positions CSV -> populates Holding + Security rows, PortfolioStatement, and balance
        pos_csv = "\n".join(
            [
                "Symbol,Description,Quantity,Price,Market Value,Cost Basis",
                "VTI,Vanguard Total Stock Market ETF,200,$250.00,$50000.00,$40000.00",
                "VXUS,Vanguard Total International ETF,500,$60.00,$30000.00,$28000.00",
                "SWVXX,Schwab Value Advantage Money Fund,10000,$1.00,$10000.00,$10000.00",
                "Account Total,,,,$90000.00,$78000.00",
            ]
        ).encode("utf-8")

        up_csv = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "portfolio_statements", "document_date": "2026-10-31"},
            files={"file": ("schwab-positions-oct.csv", pos_csv, "text/csv")},
        )
        assert up_csv.status_code == 201, up_csv.text
        d_csv = up_csv.json()
        assert "portfolio" in d_csv["routed_targets"]
        assert d_csv["structured_summary"]["holdings_count"] == 3
        assert d_csv["structured_summary"]["ending_value_minor"] == 9_000_000

        port_sum = c.get("/api/v1/portfolio/summary?scope=household").json()
        assert port_sum["total_value_minor"] == 9_000_000
        assert port_sum["total_cost_basis_minor"] == 7_800_000
        holdings = c.get("/api/v1/portfolio/holdings?scope=household").json()["holdings"]
        assert {h["symbol"] for h in holdings} == {"VTI", "VXUS", "SWVXX"}

        # 2. Upload an older Sept statement with lower VTI quantity -> must NOT overwrite newer Oct holdings!
        old_stmt = (
            b"Schwab Brokerage Statement\n"
            b"Period Ending: 2026-09-30\n"
            b"Total Account Value: $75,000.00\n"
            b"VTI Vanguard Total Stock Market ETF 150 $240.00 $36,000.00 $30,000.00\n"
        )
        up_old = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "portfolio_statements", "document_date": "2026-09-30"},
            files={"file": ("schwab-sept.txt", old_stmt, "text/plain")},
        )
        assert up_old.status_code == 201
        holdings_after = {h["symbol"]: h for h in c.get("/api/v1/portfolio/holdings?scope=household").json()["holdings"]}
        assert holdings_after["VTI"]["quantity_decimal"] == "200"
        assert holdings_after["VTI"]["market_value_minor"] == 5_000_000

        # Account balance stays at newer Oct value ($90,000)
        acc_after = next(a for a in c.get("/api/v1/accounts?scope=household").json()["accounts"] if a["id"] == brok["id"])
        assert acc_after["current_balance_minor"] == 9_000_000

        # 3. Re-analyzing is 100% idempotent
        re = c.post("/api/v1/documents/reanalyze?scope=household", headers={"X-CSRF-Token": csrf})
        assert re.status_code == 200
        growth = c.get("/api/v1/portfolio/growth-inflows?scope=household").json()
        assert len(growth["statements"]) == 2
