"""v2.31.0 tests: Quant Portfolio Analytics, Household TLH/Wash-Sale Guard, Monte Carlo, Local MCP & Ollama (SEC-01)."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, PortfolioStatement, Security, Transaction, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.mcp_server import handle_mcp_request
from app.services.analytics.portfolio_quant import compute_portfolio_quant_analytics
from app.services.egress_monitor import egress_monitor
from app.services.rag_service import ask_documents, register_vault_document
from tests.conftest import init_and_get_csrf


def test_quant_analytics_twrr_xirr_benchmarks_and_cross_partner_wash_sale(tmp_path: Path) -> None:
    """TWRR/XIRR, benchmarks, dividend yield, and cross-partner 30-day IRA wash-sale detection."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # Create taxable brokerage for Alex
        taxable_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Alex Taxable Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Create Partner IRA for Jordan (wash-sale check must scan ALL household accounts including IRA!)
        ira_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Partner Traditional IRA",
                "account_class": "retirement",
                "account_subtype": "ira",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None

            # Statement period (+10% organic growth on $100k)
            db.add(
                PortfolioStatement(
                    household_id=user.household_id,
                    account_id=taxable_id,
                    period_start=today - timedelta(days=365),
                    period_end=today - timedelta(days=1),
                    beginning_value_minor=10_000_000,
                    ending_value_minor=11_000_000,
                    net_contributions_minor=0,
                    dividends_minor=150_000,
                    organic_growth_minor=1_000_000,
                    growth_bps=1000,
                    source_type="manual",
                )
            )
            sec_vti = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equity")
            sec_vxus = Security(symbol="VXUS", name="Vanguard Total Intl Stock ETF", asset_class="intl_equity")
            db.add_all([sec_vti, sec_vxus])
            db.flush()

            # VTI has $2,000 unrealized loss AND a buy in Partner Traditional IRA 5 days ago -> wash_sale_risk=True
            db.add(
                Holding(
                    account_id=taxable_id,
                    security_id=sec_vti.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="200.0000",
                    market_value_minor=2_000_000,
                    cost_basis_minor=2_200_000,
                    quote_source="manual",
                )
            )
            # VXUS has $1,500 unrealized loss and NO recent household buy -> wash_sale_risk=False
            db.add(
                Holding(
                    account_id=taxable_id,
                    security_id=sec_vxus.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="50.0000",
                    market_value_minor=500_000,
                    cost_basis_minor=650_000,
                    quote_source="manual",
                )
            )
            db.add(
                Transaction(
                    household_id=user.household_id,
                    account_id=ira_id,
                    idempotency_fingerprint="fp-wash-vti-1",
                    posted_date=today - timedelta(days=5),
                    amount_minor=-50_000,
                    merchant_raw="Fidelity",
                    merchant_normalized="Fidelity",
                    description_raw="BUY VTI REINVEST SHARES",
                    status="posted",
                )
            )
            db.add(
                Transaction(
                    household_id=user.household_id,
                    account_id=taxable_id,
                    idempotency_fingerprint="fp-div-vti-1",
                    posted_date=today - timedelta(days=30),
                    amount_minor=150_000,
                    merchant_raw="Schwab",
                    merchant_normalized="Schwab",
                    description_raw="VTI QUALIFIED DIVIDEND",
                    status="posted",
                )
            )
            db.commit()

            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-quant")

            res = compute_portfolio_quant_analytics(
                db,
                vctx,
                "household",
                benchmark_fetcher=lambda _s, _a, _b: {"SPY": 1200, "VTI": 1150},
            )
            assert res["has_sufficient_history"] is True
            assert res["twrr_bps"] == 1000
            assert res["xirr_bps"] is not None and abs(res["xirr_bps"] - 1000) <= 50
            assert res["spy_return_bps"] == 1200
            assert res["vti_return_bps"] == 1150
            assert res["projected_annual_dividend_minor"] == 150_000
            assert res["portfolio_yield_bps"] > 0

            tlh_by_sym = {t["symbol"]: t for t in res["tlh_opportunities"]}
            assert "VTI" in tlh_by_sym
            assert tlh_by_sym["VTI"]["unrealized_loss_minor"] == 200_000
            assert tlh_by_sym["VTI"]["wash_sale_risk"] is True
            assert "Partner Traditional IRA" in (tlh_by_sym["VTI"]["wash_sale_reason"] or "")

            assert "VXUS" in tlh_by_sym
            assert tlh_by_sym["VXUS"]["unrealized_loss_minor"] == 150_000
            assert tlh_by_sym["VXUS"]["wash_sale_risk"] is False

        # API endpoint check
        api_res = c.get("/api/v1/portfolio/analytics", params={"scope": "household"})
        assert api_res.status_code == 200
        assert api_res.json()["twrr_bps"] == 1000


def test_monte_carlo_forecast_monotonicity_and_endpoint(tmp_path: Path) -> None:
    """Monte Carlo forecast enforces p10 <= p25 <= p50 <= p75 <= p90 across all years."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 25_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        res = c.get("/api/v1/projections/monte-carlo", params={"scope": "household", "years": 20})
        assert res.status_code == 200
        data = res.json()
        assert data["years"] == 20
        assert data["simulations"] == 500
        assert len(data["bands"]) == 21
        assert 0 <= data["probability_of_success_bps"] <= 10_000
        for b in data["bands"]:
            assert b["p10_minor"] <= b["p25_minor"] <= b["p50_minor"] <= b["p75_minor"] <= b["p90_minor"]
        assert data["final_p10_minor"] <= data["final_p50_minor"] <= data["final_p90_minor"]

        # Verify allocation_by_asset_type (key/value_minor) calibrates higher volatility for 100% equities vs 100% bonds
        from app.services.projection_service import compute_monte_carlo_forecast

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-mc")
            eq_sec = Security(symbol="QQQ", name="Synthetic Tech ETF", asset_class="us_equity")
            bond_sec = Security(symbol="BND", name="Synthetic Bond ETF", asset_class="fixed_income")
            db.add_all([eq_sec, bond_sec])
            db.flush()
            h_mc = Holding(
                account_id=acc_id,
                security_id=eq_sec.id,
                quantity_decimal="1000",
                unit_price_decimal="250.00",
                market_value_minor=25_000_000,
                quote_source="manual",
            )
            db.add(h_mc)
            db.commit()
            mc_eq = compute_monte_carlo_forecast(db, vctx, "household", years=20)

            h_mc.security_id = bond_sec.id
            db.commit()
            mc_bond = compute_monte_carlo_forecast(db, vctx, "household", years=20)
            assert (mc_eq["final_p90_minor"] - mc_eq["final_p10_minor"]) > (
                mc_bond["final_p90_minor"] - mc_bond["final_p10_minor"]
            )


def test_mcp_server_and_ollama_synthesis(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """MCP JSON-RPC handles initialize/tools/list/tools/call locally, and ask_documents supports 127.0.0.1 Ollama."""
    # 1) MCP initialize & tools/list
    init_res = handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    assert init_res["result"]["serverInfo"]["name"] == "fin-mcp"

    list_res = handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    tool_names = [t["name"] for t in list_res["result"]["tools"]]
    assert set(tool_names) == {
        "get_net_worth",
        "get_portfolio_summary",
        "get_cashflow_summary",
        "get_tax_summary",
        "search_vault_documents",
    }

    # Reject non-localhost FIN_MCP_BASE_URL
    monkeypatch.setenv("FIN_MCP_BASE_URL", "https://remote.example.com")
    err_res = handle_mcp_request({"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "get_net_worth"}})
    assert err_res["result"]["isError"] is True
    monkeypatch.delenv("FIN_MCP_BASE_URL", raising=False)

    # Mocked 127.0.0.1 httpx.Client
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json={"net_worth_minor": 12_345_600, "scope": "household"}))
    mock_client = httpx.Client(transport=transport)
    call_res = handle_mcp_request(
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_net_worth", "arguments": {"scope": "household"}}},
        client=mock_client,
    )
    assert call_res["result"]["isError"] is False
    assert "12345600" in call_res["result"]["content"][0]["text"]

    # 2) ask_documents with mocked 127.0.0.1:11434 Ollama synthesis + fallback
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-ollama")
            register_vault_document(
                db,
                vctx,
                filename="notes.txt",
                content_bytes=b"Target emergency fund reserve is $45,000 in high-yield checking.",
                category="other",
                title="Emergency Fund Policy",
                auto_route=False,
            )

            egress_monitor.clear()
            egress_monitor.set_strict_offline_mode(False)
            monkeypatch.setenv("FIN_OLLAMA_MODEL", "llama3.2")

            class _FakeOllamaClient:
                def __init__(self, *args, **kwargs):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def post(self, url, **kwargs):
                    assert url.startswith("http://127.0.0.1:11434/")
                    return httpx.Response(200, json={"response": "Your local emergency fund target is $45,000."})

            monkeypatch.setattr(httpx, "Client", _FakeOllamaClient)
            res_ollama = ask_documents(db, vctx, query="emergency fund target")
            assert res_ollama["answer"] == "Your local emergency fund target is $45,000."
            assert any(r["provider"] == "ollama" and r["host"] == "127.0.0.1" for r in egress_monitor.get_status()["recent_requests"])
