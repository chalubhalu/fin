"""Automated CUJ SLO benchmark, write-invalidation, DRIP, and 10Y auto-alignment tests (v3.13.0, SEC-01)."""

from __future__ import annotations

import statistics
import time
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, ProjectionSettings, Security, Transaction, User
from app.main import create_app
from app.services.projection_service import _normalize_10y_asset_bucket
from app.services.read_cache import clear_read_cache, get_read_cache_generation


def _measure_p50_p95(fn, runs: int = 12) -> tuple[float, float]:
    samples: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        samples.append((time.perf_counter() - t0) * 1000.0)
    samples.sort()
    p50 = statistics.median(samples)
    p95 = samples[min(len(samples) - 1, max(0, int(round(0.95 * (len(samples) - 1)))))]
    return round(p50, 2), round(p95, 2)


@pytest.fixture()
def seeded_slo_vault(tmp_path: Path):
    clear_read_cache()
    app = create_app(Settings(data_dir=tmp_path / "vault_slo", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic SLO Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Synthetic Equity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 60_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            sec1 = Security(symbol="VTI", name="Synthetic US Index", asset_class="index_fund")
            sec2 = Security(symbol="VXUS", name="Synthetic Intl ETF", asset_class="intl_equity")
            db.add_all([sec1, sec2])
            db.flush()
            db.add_all(
                [
                    Holding(
                        account_id=brok_id,
                        security_id=sec1.id,
                        quantity_decimal="1600",
                        unit_price_decimal="300.00",
                        market_value_minor=48_000_000,
                        cost_basis_minor=35_000_000,
                        quote_source="manual",
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=sec2.id,
                        quantity_decimal="2000",
                        unit_price_decimal="60.00",
                        market_value_minor=12_000_000,
                        cost_basis_minor=10_000_000,
                        quote_source="manual",
                    ),
                ]
            )
            for i in range(60):
                db.add(
                    Transaction(
                        household_id=user.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-slo-{i}",
                        posted_date=today - timedelta(days=i % 30),
                        amount_minor=-((i % 10 + 1) * 1_500),
                        merchant_raw=f"SYNTHETIC STORE {i % 8}",
                        merchant_normalized=f"Synthetic Store {i % 8}",
                        description_raw=f"SYNTHETIC PURCHASE {i}",
                        status="posted",
                    )
                )
            db.commit()

        yield app, c, csrf, chk_id


def test_cuj_slos_telemetry_headers_and_write_invalidation(seeded_slo_vault) -> None:
    _app, c, csrf, chk_id = seeded_slo_vault
    month_str = date.today().strftime("%Y-%m")
    tax_yr = date.today().year

    # 1) Verify Server-Timing & X-Response-Time-Ms headers on responses
    h_res = c.get("/api/v1/health")
    assert h_res.status_code == 200
    assert "app;dur=" in h_res.headers.get("Server-Timing", "")
    assert float(h_res.headers.get("X-Response-Time-Ms", "-1")) >= 0.0

    # 2) Cold Monte Carlo SLO (< 150ms)
    clear_read_cache()
    t0 = time.perf_counter()
    mc_cold = c.get("/api/v1/projections/monte-carlo", params={"scope": "household", "years": 20})
    mc_cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    assert mc_cold.status_code == 200
    assert mc_cold_ms < 150.0, f"Monte Carlo cold {mc_cold_ms}ms >= 150ms"

    # Prime warm caches with 1 warm-up call per endpoint
    for path, params in (
        ("/api/v1/net-worth/realtime", {"scope": "household"}),
        ("/api/v1/portfolio/summary", {"scope": "household"}),
        ("/api/v1/cashflow/summary", {"month": month_str, "scope": "household"}),
        ("/api/v1/tax/estimate", {"tax_year": tax_yr, "scope": "household"}),
        ("/api/v1/projections/forecast", {"scope": "household"}),
    ):
        assert c.get(path, params=params).status_code == 200

    # Measure p50/p95 across CUJs
    cujs = [
        ("health", lambda: c.get("/api/v1/health"), 15.0),
        ("auth_me", lambda: c.get("/api/v1/auth/me"), 15.0),
        ("overview_realtime_warm", lambda: c.get("/api/v1/net-worth/realtime", params={"scope": "household"}), 40.0),
        ("overview_history_warm", lambda: c.get("/api/v1/net-worth/history", params={"range": "1Y", "scope": "household"}), 50.0),
        ("portfolio_warm", lambda: c.get("/api/v1/portfolio/summary", params={"scope": "household"}), 40.0),
        ("cashflow_warm", lambda: c.get("/api/v1/cashflow/summary", params={"month": month_str, "scope": "household"}), 50.0),
        ("tax_warm", lambda: c.get("/api/v1/tax/estimate", params={"tax_year": tax_yr, "scope": "household"}), 50.0),
        ("forecast_warm", lambda: c.get("/api/v1/projections/forecast", params={"scope": "household"}), 50.0),
        ("monte_carlo_warm", lambda: c.get("/api/v1/projections/monte-carlo", params={"scope": "household", "years": 20}), 60.0),
        (
            "plan_simulate",
            lambda: c.post(
                "/api/v1/projections/simulate",
                headers={"X-CSRF-Token": csrf},
                json={"unified_return_bps": 850, "inflation_bps": 250, "horizon_years": 20, "reinvest_dividends": True},
            ),
            100.0,
        ),
    ]

    metrics_report: list[str] = [f"mc_cold={mc_cold_ms}ms"]
    for name, call_fn, p95_limit in cujs:
        p50, p95 = _measure_p50_p95(call_fn, runs=10)
        metrics_report.append(f"{name}(p50={p50}ms,p95={p95}ms)")
        assert p95 < p95_limit, f"{name} p95 {p95}ms >= {p95_limit}ms"

    # 3) Read-only POST /projections/simulate must NOT bump read cache generation
    gen_before_sim = get_read_cache_generation()
    sim_r = c.post(
        "/api/v1/projections/simulate",
        headers={"X-CSRF-Token": csrf},
        json={"unified_return_bps": 800},
    )
    assert sim_r.status_code == 200
    assert get_read_cache_generation() == gen_before_sim

    # 4) Mutating request immediately invalidates read cache and reflects updated balance
    nw_before = c.get("/api/v1/net-worth/realtime", params={"scope": "household"}).json()["net_worth_minor"]
    gen_before_write = get_read_cache_generation()
    patch_r = c.patch(
        f"/api/v1/accounts/{chk_id}",
        headers={"X-CSRF-Token": csrf},
        json={"current_balance_minor": 15_000_000},
    )
    assert patch_r.status_code == 200, patch_r.text
    assert get_read_cache_generation() > gen_before_write
    nw_after = c.get("/api/v1/net-worth/realtime", params={"scope": "household"}).json()["net_worth_minor"]
    assert nw_after == nw_before + 5_000_000
    print("SLO_METRICS:", " | ".join(metrics_report))


def test_drip_compounding_asset_classification_and_legacy_700_auto_align(seeded_slo_vault) -> None:
    app, c, csrf, _chk_id = seeded_slo_vault

    # 1) Expanded asset classification maps fund/retirement/equity tokens to us_equity (not other/AOR)
    for cls_name in ("mutual_fund", "index_fund", "rsu", "espp", "401k", "ira", "roth", "brokerage", "target_date", "large_cap", "growth", "equity_etf", "tech"):
        assert _normalize_10y_asset_bucket(cls_name) == "us_equity", f"Misclassified {cls_name}"

    # 2) Force legacy untouched ProjectionSettings(unified_return_bps=700) and verify auto-alignment to 10Y Mix
    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == user.household_id))
        if ps is None:
            ps = ProjectionSettings(household_id=user.household_id, unified_return_bps=700)
            db.add(ps)
        else:
            ps.unified_return_bps = 700
        db.commit()

    assump = c.get("/api/v1/projections/assumptions", params={"scope": "household"}).json()
    h10 = assump["historical_10y_model"]
    assert h10["weighted_price_return_bps"] + h10["weighted_dividend_yield_bps"] == h10["weighted_return_10y_bps"]
    assert assump["using_10y_mix_default"] is True
    assert assump["effective_unified_return_bps"] == max(300, min(1400, h10["weighted_return_10y_bps"]))
    assert assump["effective_unified_return_bps"] != 700

    # Explicit override is still 100% respected
    ov = c.post(
        "/api/v1/projections/simulate",
        headers={"X-CSRF-Token": csrf},
        json={"unified_return_bps": 625, "horizon_years": 20},
    ).json()
    assert ov["effective_unified_return_bps"] == 625
    assert ov["using_10y_mix_default"] is False

    # 3) DRIP compounding delta: reinvest_dividends=True > reinvest_dividends=False
    fc_drip_on = c.post(
        "/api/v1/projections/simulate",
        headers={"X-CSRF-Token": csrf},
        json={"horizon_years": 20, "reinvest_dividends": True},
    ).json()
    fc_drip_off = c.post(
        "/api/v1/projections/simulate",
        headers={"X-CSRF-Token": csrf},
        json={"horizon_years": 20, "reinvest_dividends": False},
    ).json()
    assert fc_drip_on["reinvest_dividends"] is True
    assert fc_drip_off["reinvest_dividends"] is False
    assert fc_drip_on["projected_reinvested_dividends_minor"] > 0
    assert fc_drip_off["projected_reinvested_dividends_minor"] == 0
    assert fc_drip_on["annual_dividend_income_minor"] > 0
    assert fc_drip_on["ending_nominal_net_worth_minor"] > fc_drip_off["ending_nominal_net_worth_minor"]


def test_v3140_700_align_with_saved_assumptions_and_voo_proxy_default(seeded_slo_vault) -> None:
    app, c, csrf, chk_id = seeded_slo_vault
    from app.db.models import AccountProjectionAssumption, Security, SecurityQuote

    # 1) Create an unknown retirement account (no holdings) — should default to VOO proxy_benchmark
    unk_r = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "fidelity",
            "name": "Synthetic Unheld 401k",
            "account_class": "retirement",
            "account_subtype": "401k",
            "is_liability": False,
            "current_balance_minor": 10_000_000,  # $100,000
            "visibility": "household",
        },
    )
    assert unk_r.status_code == 201, unk_r.text
    unk_id = unk_r.json()["id"]

    # Seed cached VOO quote (+2.00% today: 500 -> 510) + an AccountProjectionAssumption row
    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "alex@example.com"))
        assert user is not None
        voo = db.scalar(select(Security).where(Security.symbol == "VOO"))
        if voo is None:
            voo = Security(symbol="VOO", name="Vanguard S&P 500 ETF", asset_class="us_equities")
            db.add(voo)
            db.flush()
        db.add(
            SecurityQuote(
                security_id=voo.id,
                price_decimal="510.0000",
                previous_close_decimal="500.0000",
                source="yfinance",
                is_stale=False,
            )
        )
        # Insert legacy saved AccountProjectionAssumption row AND unified_return_bps=700
        db.add(
            AccountProjectionAssumption(
                household_id=user.household_id,
                account_id=chk_id,
                expected_annual_return_bps=400,
                monthly_contribution_minor=0,
            )
        )
        ps = db.scalar(select(ProjectionSettings).where(ProjectionSettings.household_id == user.household_id))
        if ps is None:
            db.add(ProjectionSettings(household_id=user.household_id, unified_return_bps=700))
        else:
            ps.unified_return_bps = 700
            ps.use_unified_return = True
        db.commit()

    from app.services.read_cache import clear_read_cache
    clear_read_cache()

    # 2) Even with AccountProjectionAssumption rows present, unified_return_bps=700 auto-aligns to 10Y Mix
    assump = c.get("/api/v1/projections/assumptions", params={"scope": "household"}).json()
    h10 = assump["historical_10y_model"]
    expected_10y = max(300, min(1400, h10["weighted_return_10y_bps"]))
    assert assump["using_10y_mix_default"] is True
    assert assump["effective_unified_return_bps"] == expected_10y
    assert assump["effective_unified_return_bps"] != 700

    fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    assert fc["using_10y_mix_default"] is True
    assert fc["effective_unified_return_bps"] == expected_10y

    # 3) Realtime NW models unknown 401k via VOO proxy (+2% = +$2,000), NOT in untracked_accounts
    rt = c.get("/api/v1/net-worth/realtime", params={"scope": "household"}).json()
    unk_dto = next(a for a in rt["accounts"] if a["account_id"] == unk_id)
    assert unk_dto["pricing_mode"] == "proxy_benchmark"
    assert unk_dto["proxy_symbol"] == "VOO"
    assert unk_dto["day_change_minor"] == 200_000  # +2.00% of $100,000
    assert all(u["account_id"] != unk_id for u in rt["untracked_accounts"])

    # 4) PATCH proxy_symbol to "CONSTANT" switches to constant_untracked and moves into untracked_accounts
    p_const = c.patch(
        f"/api/v1/accounts/{unk_id}",
        headers={"X-CSRF-Token": csrf},
        json={"proxy_symbol": "constant"},
    )
    assert p_const.status_code == 200, p_const.text
    assert p_const.json()["proxy_symbol"] == "CONSTANT"

    rt_const = c.get("/api/v1/net-worth/realtime", params={"scope": "household"}).json()
    unk_dto2 = next(a for a in rt_const["accounts"] if a["account_id"] == unk_id)
    assert unk_dto2["pricing_mode"] == "constant_untracked"
    assert unk_dto2["proxy_symbol"] == "CONSTANT"
    assert unk_dto2["day_change_minor"] == 0
    assert any(u["account_id"] == unk_id for u in rt_const["untracked_accounts"])

    # 5) Invalid proxy_symbol rejected with 422
    p_bad = c.patch(
        f"/api/v1/accounts/{unk_id}",
        headers={"X-CSRF-Token": csrf},
        json={"proxy_symbol": "BAD SYMBOL!"},
    )
    assert p_bad.status_code == 422
