"""Tests for v3.19.0 Track A: Milestone-Aware Real-Dollar DRIP-Aware Monte Carlo, reinvest_dividends Persistence & Tax Fixes (SEC-01)."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _setup_v3190_vault(tmp_path: Path, name: str):
    app = create_app(Settings(data_dir=tmp_path / name, secure_cookies=False))
    c = TestClient(app, base_url="http://127.0.0.1:8420")
    init_r = c.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Synthetic v3190 Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": "passphrase123456",
        },
    )
    assert init_r.status_code in (200, 201), init_r.text
    csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

    acc_r = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "vanguard",
            "name": "Synthetic Index Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 50_000_000,  # $500,000
            "visibility": "household",
        },
    )
    assert acc_r.status_code == 201, acc_r.text

    cf_r = c.put(
        "/api/v1/cashflow/model",
        headers={"X-CSRF-Token": csrf},
        json={
            "income_streams": [
                {"name": "Alex Salary", "amount_minor": 1_600_000, "cadence": "monthly", "owner": "Alex"},
            ],
            "fixed_expenses": [{"name": "Housing", "monthly_amount_minor": 300_000}],
            "everyday_expenses": {"low_minor": 200_000, "typical_minor": 300_000, "high_minor": 400_000, "categories": []},
            "sporadic_buckets": [],
        },
    )
    assert cf_r.status_code == 200, cf_r.text
    return app, c, csrf


def test_monte_carlo_live_overrides_milestone_shutoff_and_real_dollar_alignment(tmp_path: Path) -> None:
    """Monte Carlo respects live overrides, real-dollar discounting, DRIP toggle, and retirement W-2 shutoff + drawdown."""
    _app, c, csrf = _setup_v3190_vault(tmp_path, "vault_mc_v3190")
    base_yr = date.today().year

    # 1) Baseline Monte Carlo (real dollars, inflation=250 bps, return=900 bps)
    mc_base = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 250, "reinvest_dividends": "true"},
    ).json()
    assert mc_base["basis"] == "real"
    assert mc_base["effective_return_bps"] == 900
    assert mc_base["inflation_bps"] == 250
    assert mc_base["reinvest_dividends"] is True
    assert mc_base["volatility_bps"] >= 600
    assert mc_base["target_label"]
    assert mc_base["target_year"] == base_yr + 20
    assert "real" in mc_base["success_criterion"].lower()
    assert mc_base["final_p10_minor"] <= mc_base["final_p50_minor"] <= mc_base["final_p90_minor"]

    # 2) Nominal (inflation=0) produces strictly higher P50 than real (inflation=250)
    mc_nom = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 0, "reinvest_dividends": "true"},
    ).json()
    assert mc_nom["basis"] == "nominal"
    assert mc_nom["final_p50_minor"] > mc_base["final_p50_minor"]

    # 3) DRIP Off lowers effective_return_bps & P50 vs DRIP On
    mc_drip_off = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 250, "reinvest_dividends": "false"},
    ).json()
    assert mc_drip_off["reinvest_dividends"] is False
    assert mc_drip_off["effective_return_bps"] < mc_base["effective_return_bps"]
    assert mc_drip_off["final_p50_minor"] < mc_base["final_p50_minor"]

    # 4) Scenario override: low < high P50
    mc_low = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 250, "cashflow_scenario": "low"},
    ).json()
    mc_high = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 250, "cashflow_scenario": "high"},
    ).json()
    assert mc_low["final_p50_minor"] < mc_high["final_p50_minor"]

    # 5) Real-dollar P50 is in the same ballpark as deterministic real hero (within 40%)
    det = c.post(
        "/api/v1/projections/simulate",
        headers={"X-CSRF-Token": csrf},
        json={"horizon_years": 20, "unified_return_bps": 900, "inflation_bps": 250, "reinvest_dividends": True},
    ).json()
    det_real = det["ending_real_net_worth_minor"]
    assert 0.6 * det_real <= mc_base["final_p50_minor"] <= 1.25 * det_real

    # 6) Adding a household retirement milestone reduces Monte Carlo P50 and sets target_label/target_year
    ret_yr = base_yr + 8
    ms_r = c.post(
        "/api/v1/projections/milestones",
        headers={"X-CSRF-Token": csrf},
        json={
            "title": "Early Retirement",
            "category": "retirement",
            "target_year": ret_yr,
            "target_amount_minor": 200_000_000,
            "impact_minor": 0,
        },
    )
    assert ms_r.status_code in (200, 201), ms_r.text

    mc_ret = c.get(
        "/api/v1/projections/monte-carlo",
        params={"scope": "household", "years": 20, "return_bps": 900, "inflation_bps": 250, "reinvest_dividends": "true"},
    ).json()
    assert mc_ret["target_label"] == f"Early Retirement ({ret_yr})"
    assert mc_ret["target_year"] == ret_yr
    assert mc_ret["final_p50_minor"] < mc_base["final_p50_minor"]


def test_reinvest_dividends_db_persistence_across_put_and_get(tmp_path: Path) -> None:
    """PUT /projections/assumptions persists reinvest_dividends=False and GET returns it."""
    _app, c, csrf = _setup_v3190_vault(tmp_path, "vault_drip_persist")

    a0 = c.get("/api/v1/projections/assumptions", params={"scope": "household"}).json()
    assert a0["reinvest_dividends"] is True

    put_r = c.put(
        "/api/v1/projections/assumptions",
        headers={"X-CSRF-Token": csrf},
        json={
            "use_cashflow_savings": True,
            "cashflow_scenario": "typical",
            "use_unified_return": True,
            "unified_return_bps": 850,
            "reinvest_dividends": False,
            "inflation_bps": 250,
            "horizon_years": 25,
            "account_assumptions": [],
        },
    )
    assert put_r.status_code == 200, put_r.text
    assert put_r.json()["reinvest_dividends"] is False

    a1 = c.get("/api/v1/projections/assumptions", params={"scope": "household"}).json()
    assert a1["reinvest_dividends"] is False

    # GET /projections/forecast without query param respects persisted reinvest_dividends=False
    fc = c.get("/api/v1/projections/forecast", params={"scope": "household"}).json()
    assert fc["reinvest_dividends"] is False


def test_paystub_pdf_ingest_accepts_ytd_401k_and_hsa_overrides_and_effective_tax_over_agi(tmp_path: Path) -> None:
    """POST /tax/paystubs/ingest accepts ytd_401k_minor & ytd_hsa_minor overrides; effective tax rate divides by AGI."""
    _app, c, csrf = _setup_v3190_vault(tmp_path, "vault_tax_v3190")
    tax_yr = date.today().year

    import io
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    pdf_buf = io.BytesIO()
    writer.write(pdf_buf)
    minimal_pdf = pdf_buf.getvalue()
    ing_r = c.post(
        "/api/v1/tax/paystubs/ingest",
        headers={"X-CSRF-Token": csrf},
        data={
            "tax_year": str(tax_yr),
            "pay_date": f"{tax_yr}-12-26",
            "employer_name": "Acme Corp",
            "ytd_gross_minor": "25000000",
            "ytd_fed_withheld_minor": "4500000",
            "ytd_ca_withheld_minor": "1500000",
            "ytd_401k_minor": "2350000",
            "ytd_hsa_minor": "415000",
            "pay_periods_per_year": "24",
            "periods_elapsed": "24",
        },
        files={"file": ("stub.pdf", minimal_pdf, "application/pdf")},
    )
    assert ing_r.status_code == 201, ing_r.text
    stub = ing_r.json().get("paystub") or ing_r.json()
    assert stub["ytd_pretax_401k_minor"] == 2_350_000
    assert stub["ytd_pretax_hsa_minor"] == 415_000

    # Verify effective_rate_bps is computed over AGI (NOT taxable income)
    est = c.get("/api/v1/tax/estimate", params={"tax_year": tax_yr, "scope": "household"}).json()
    assert est["annualized_gross_minor"] >= est["agi_minor"] > est["fed_taxable_income_minor"] > 0
    fed_eff_over_agi = round(est["fed_liability_minor"] * 10000 / est["agi_minor"])
    fed_eff_over_taxable = round(est["fed_liability_minor"] * 10000 / est["fed_taxable_income_minor"])
    assert abs(est["federal"]["effective_rate_bps"] - fed_eff_over_agi) <= 1
    assert est["federal"]["effective_rate_bps"] < fed_eff_over_taxable
