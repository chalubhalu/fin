"""v3.8.0 hardening tests: PolicyEngine-synced 2025–2027 IRS tax JSON, Finnhub/Tiingo/yfinance/Stooq fallback, and modular imports."""

from __future__ import annotations

import importlib.util
from datetime import date
from decimal import Decimal
from pathlib import Path
import sys
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.services import market_data
from app.services.egress_monitor import egress_monitor, is_host_allowlisted
from app.services.tax_tables import (
    FED_BRACKETS,
    FED_STD_DEDUCTION_MINOR,
    compute_progressive_tax,
    get_federal_tax_table,
    list_available_tax_years,
)
from tests.conftest import init_and_get_csrf


def test_year_versioned_json_tax_tables_2025_2026_2027_and_fallback(client: TestClient) -> None:
    get_federal_tax_table.cache_clear()
    years = list_available_tax_years()
    assert {2025, 2026, 2027}.issubset(set(years))

    t2025 = get_federal_tax_table(2025)
    assert t2025.tax_year == 2025
    assert "PolicyEngine" in t2025.source_citation
    assert t2025.is_fallback is False
    # 2025 updated under OBBBA Pub. L. 119-21 ($15,750 Single / $31,500 MFJ) + Rev. Proc. 2024-40 brackets
    assert t2025.standard_deduction_minor["single"] == 1_575_000
    assert t2025.standard_deduction_minor["mfj"] == 3_150_000
    assert t2025.brackets["single"][0][0] == 1_192_500
    assert t2025.brackets["mfj"][0][0] == 2_385_000

    t2026 = get_federal_tax_table(2026)
    assert t2026.tax_year == 2026
    assert "2026" in t2026.source_citation
    assert t2026.is_fallback is False
    assert t2026.standard_deduction_minor["single"] == 1_610_000
    assert t2026.standard_deduction_minor["mfj"] == 3_220_000
    assert t2026.standard_deduction_minor["hoh"] == 2_415_000
    assert t2026.brackets["single"][0][0] == 1_240_000
    assert t2026.brackets["mfj"][0][0] == 2_480_000
    assert FED_STD_DEDUCTION_MINOR["mfj"] == 3_220_000
    assert FED_BRACKETS["mfj"][0][0] == 2_480_000

    t2027 = get_federal_tax_table(2027)
    assert t2027.tax_year == 2027
    assert "2027" in t2027.source_citation
    assert t2027.is_fallback is False
    # Exact IRS Rev. Proc. 2026-35 deductions & brackets + Rev. Proc. 2026-24 HSA caps
    assert t2027.standard_deduction_minor["single"] == 1_660_000
    assert t2027.standard_deduction_minor["mfj"] == 3_320_000
    assert t2027.standard_deduction_minor["hoh"] == 2_492_500
    assert t2027.brackets["single"][0][0] == 1_280_000
    assert t2027.brackets["mfj"][0][0] == 2_560_000
    assert t2027.hsa_individual_limit_minor == 450_000
    assert t2027.hsa_family_limit_minor == 900_000

    # Unsupported future year falls back cleanly to latest bundled table (2027)
    t_future = get_federal_tax_table(2030)
    assert t_future.is_fallback is True
    assert t_future.tax_year == max(years)

    # Verify API tax estimate switches dynamically across 2025, 2026, and 2027
    csrf = init_and_get_csrf(client)
    for yr in (2025, 2026, 2027):
        res_prof = client.put(
            "/api/v1/tax/profile",
            headers={"X-CSRF-Token": csrf},
            json={"tax_year": yr, "filing_status": "single", "state": "TX", "other_income_minor": 10_000_000},
        )
        assert res_prof.status_code == 200

    est_2025 = client.get("/api/v1/tax/estimate?tax_year=2025").json()
    est_2026 = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    est_2027 = client.get("/api/v1/tax/estimate?tax_year=2027").json()
    assert est_2025["tax_table_year"] == 2025
    assert est_2025["fed_taxable_income_minor"] == 10_000_000 - 1_575_000
    assert est_2025["fed_liability_minor"] == compute_progressive_tax(8_425_000, t2025.brackets["single"])

    assert est_2026["tax_table_year"] == 2026
    assert est_2026["fed_taxable_income_minor"] == 10_000_000 - 1_610_000
    assert est_2026["fed_liability_minor"] == compute_progressive_tax(8_390_000, t2026.brackets["single"])

    assert est_2027["tax_table_year"] == 2027
    assert est_2027["fed_taxable_income_minor"] == 10_000_000 - 1_660_000
    assert est_2027["fed_liability_minor"] == compute_progressive_tax(8_340_000, t2027.brackets["single"])
    assert est_2027["fed_liability_minor"] < est_2026["fed_liability_minor"] < est_2025["fed_liability_minor"]


def test_sync_tax_tables_script_parses_policyengine_yaml_offline(tmp_path: Path) -> None:
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "sync_tax_tables.py"
    spec = importlib.util.spec_from_file_location("sync_tax_tables", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    bracket_yaml = tmp_path / "bracket.yaml"
    std_yaml = tmp_path / "amount.yaml"
    out_dir = tmp_path / "out_tables"

    bracket_yaml.write_text(
        """
rates:
  1: {2018-01-01: 0.1}
  2: {2018-01-01: 0.12}
  3: {2018-01-01: 0.22}
  4: {2018-01-01: 0.24}
  5: {2018-01-01: 0.32}
  6: {2018-01-01: 0.35}
  7: {2018-01-01: 0.37}
thresholds:
  metadata:
    reference:
      - title: "2027 IRS data release #page 4-6"
        href: https://www.irs.gov/pub/irs-drop/rp-26-35.pdf#page=4
  1:
    SINGLE: {values: {2027-01-01: 12_800}}
    JOINT: {values: {2027-01-01: 25_600}}
    SEPARATE: {values: {2027-01-01: 12_800}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 18_250}}
  2:
    SINGLE: {values: {2027-01-01: 52_025}}
    JOINT: {values: {2027-01-01: 104_050}}
    SEPARATE: {values: {2027-01-01: 52_025}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 69_650}}
  3:
    SINGLE: {values: {2027-01-01: 109_125}}
    JOINT: {values: {2027-01-01: 218_250}}
    SEPARATE: {values: {2027-01-01: 109_125}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 109_100}}
  4:
    SINGLE: {values: {2027-01-01: 208_325}}
    JOINT: {values: {2027-01-01: 416_650}}
    SEPARATE: {values: {2027-01-01: 208_325}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 208_300}}
  5:
    SINGLE: {values: {2027-01-01: 264_550}}
    JOINT: {values: {2027-01-01: 529_100}}
    SEPARATE: {values: {2027-01-01: 264_550}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 264_550}}
  6:
    SINGLE: {values: {2027-01-01: 661_375}}
    JOINT: {values: {2027-01-01: 793_650}}
    SEPARATE: {values: {2027-01-01: 396_825}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 661_350}}
  7:
    SINGLE: {values: {2027-01-01: .inf}}
    JOINT: {values: {2027-01-01: .inf}}
    SEPARATE: {values: {2027-01-01: .inf}}
    HEAD_OF_HOUSEHOLD: {values: {2027-01-01: .inf}}
""",
        encoding="utf-8",
    )
    std_yaml.write_text(
        """
SINGLE: {values: {2027-01-01: 16_600}}
JOINT: {values: {2027-01-01: 33_200}}
SEPARATE: {values: {2027-01-01: 16_600}}
HEAD_OF_HOUSEHOLD: {values: {2027-01-01: 24_925}}
""",
        encoding="utf-8",
    )

    changed = mod.sync_tax_tables(
        years=[2027],
        output_dir=out_dir,
        bracket_yaml_file=bracket_yaml,
        std_deduction_yaml_file=std_yaml,
    )
    assert len(changed) == 1 and changed[0].name == "2027.json"
    # Second run --check confirms idempotency (no diff)
    diff = mod.sync_tax_tables(
        years=[2027],
        output_dir=out_dir,
        bracket_yaml_file=bracket_yaml,
        std_deduction_yaml_file=std_yaml,
        check_only=True,
    )
    assert diff == []


def test_official_finnhub_tiingo_and_yfinance_circuit_breaker(monkeypatch) -> None:
    market_data._YFINANCE_BREAKER.reset()
    egress_monitor.set_strict_offline_mode(False)
    try:
        assert is_host_allowlisted("finnhub.io") is True
        assert is_host_allowlisted("api.tiingo.com") is True

        # 1) Direct unit tests for _fetch_finnhub_quotes (token only in X-Finnhub-Token header)
        def fake_fh_get(url: str, headers: dict[str, str]) -> httpx.Response:
            assert url == "https://finnhub.io/api/v1/quote?symbol=VTI"
            assert headers.get("X-Finnhub-Token") == "fh-synthetic-key"
            return httpx.Response(200, json={"c": 295.42, "pc": 293.10})

        fh_res = market_data._fetch_finnhub_quotes(["VTI", "BTC"], "fh-synthetic-key", http_get=fake_fh_get)
        assert fh_res["VTI"] == ("295.4200", "finnhub", "293.1000")
        assert "BTC" not in fh_res

        # 2) Direct unit tests for _fetch_tiingo_quotes & _fetch_tiingo_history (token in Authorization header)
        def fake_ti_quote_get(url: str, headers: dict[str, str]) -> httpx.Response:
            assert url == "https://api.tiingo.com/iex/?tickers=MSFT,VTI"
            assert headers.get("Authorization") == "Token ti-synthetic-key"
            return httpx.Response(
                200,
                json=[
                    {"ticker": "VTI", "tngoLast": 296.0, "prevClose": 294.0},
                    {"ticker": "MSFT", "last": 435.5, "prevClose": 430.0},
                ],
            )

        ti_res = market_data._fetch_tiingo_quotes(["VTI", "MSFT"], "ti-synthetic-key", http_get=fake_ti_quote_get)
        assert ti_res["VTI"] == ("296.0000", "tiingo", "294.0000")
        assert ti_res["MSFT"] == ("435.5000", "tiingo", "430.0000")

        def fake_ti_hist_get(url: str, headers: dict[str, str]) -> httpx.Response:
            assert "api.tiingo.com/tiingo/daily/VTI/prices" in url
            assert headers.get("Authorization") == "Token ti-synthetic-key"
            return httpx.Response(
                200,
                json=[
                    {"date": "2026-01-02T00:00:00.000Z", "adjClose": 278.5, "close": 279.0},
                    {"date": "2026-01-09T00:00:00.000Z", "adjClose": 283.25, "close": 284.0},
                ],
            )

        ti_hist = market_data._fetch_tiingo_history(
            ["VTI"], date(2026, 1, 1), date(2026, 1, 15), "ti-synthetic-key", http_get=fake_ti_hist_get
        )
        assert ti_hist["VTI"][date(2026, 1, 2)] == Decimal("278.5000")
        assert ti_hist["VTI"][date(2026, 1, 9)] == Decimal("283.2500")

        # 3) Strict offline blocks real Finnhub & Tiingo via egress_monitor
        monkeypatch.delenv("FIN_QUOTE_PROVIDER", raising=False)
        egress_monitor.set_strict_offline_mode(True)
        assert market_data._fetch_finnhub_quotes(["VTI"], "fh-synthetic-key") == {}
        assert market_data._fetch_tiingo_quotes(["VTI"], "ti-synthetic-key") == {}
        assert market_data._fetch_tiingo_history(["VTI"], date(2026, 1, 1), date(2026, 1, 15), "ti-synthetic-key") == {}
        egress_monitor.set_strict_offline_mode(False)

        # 4) Offline mode skips all quote/history fetches immediately
        monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
        assert market_data.get_configured_quote_provider() == "offline"
        assert market_data.default_quote_fetcher(["VTI", "MSFT"]) == {}
        assert market_data.default_history_fetcher(["VTI"], date(2026, 1, 1), date(2026, 2, 1)) == {}

        # 5) auto mode prefers Finnhub -> Tiingo before falling back to yfinance/Stooq
        monkeypatch.setenv("FIN_QUOTE_PROVIDER", "auto")
        monkeypatch.setenv("FIN_FINNHUB_API_KEY", "fh-synthetic")
        monkeypatch.setenv("FIN_TIINGO_API_KEY", "ti-synthetic")
        monkeypatch.setattr(
            market_data,
            "_fetch_finnhub_quotes",
            lambda syms, key: {"VTI": ("295.4200", "finnhub", "293.1000")} if "VTI" in syms else {},
        )
        monkeypatch.setattr(
            market_data,
            "_fetch_tiingo_quotes",
            lambda syms, key: {s: ("435.5000", "tiingo", "430.0000") for s in syms},
        )
        chain_res = market_data.default_quote_fetcher(["VTI", "MSFT"])
        assert chain_res["VTI"][1] == "finnhub"
        assert chain_res["MSFT"][1] == "tiingo"

        # 6) _fetch_stooq_history parses weekly CSV deterministically (no live network)
        def fake_stooq_get(url: str) -> httpx.Response:
            assert "stooq.com/q/d/l/" in url
            csv_body = (
                "Date,Open,High,Low,Close,Volume\n"
                "2026-01-02,275.00,280.00,274.00,278.50,100000\n"
                "2026-01-09,278.50,285.00,277.00,283.25,120000\n"
            )
            return httpx.Response(200, text=csv_body)

        hist = market_data._fetch_stooq_history(["VTI"], date(2026, 1, 1), date(2026, 1, 15), http_get=fake_stooq_get)
        assert hist["VTI"][date(2026, 1, 2)] == Decimal("278.5000")

        # 7) Auto mode without API keys trips circuit breaker after 3 yfinance failures and routes to Stooq
        monkeypatch.delenv("FIN_FINNHUB_API_KEY", raising=False)
        monkeypatch.delenv("FIN_TIINGO_API_KEY", raising=False)
        monkeypatch.setattr(
            market_data,
            "_fetch_stooq_quotes",
            lambda syms: {s: ("285.1200", "stooq", "280.0000") for s in syms},
        )
        monkeypatch.setattr(market_data, "_fetch_coingecko_quotes", lambda _syms: {})
        yf_calls = {"count": 0}

        def failing_tickers(_arg: str):  # type: ignore[no-untyped-def]
            yf_calls["count"] += 1
            raise RuntimeError("Yahoo 429 rate limited")

        monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Tickers=failing_tickers))
        for _ in range(3):
            market_data.default_quote_fetcher(["VTI"])
        assert yf_calls["count"] == 3
        assert market_data._YFINANCE_BREAKER.is_open is True

        q_fallback = market_data.default_quote_fetcher(["VTI"])
        assert yf_calls["count"] == 3
        assert q_fallback["VTI"][1] == "stooq"
    finally:
        egress_monitor.set_strict_offline_mode(False)
        market_data._YFINANCE_BREAKER.reset()


def test_modular_packages_preserve_backward_compatible_imports() -> None:
    from app.db.migrate import (
        consolidate_similar_categories,
        deduplicate_existing_transactions,
        ensure_schema,
        purge_anomalous_historical_snapshots,
        purge_balance_entry_transactions,
        purge_pdf_txns_covered_by_plaid,
        reclassify_credit_card_autopays,
        unexclude_explicit_rent_and_housing_txns,
    )
    from app.db.models import (
        Account,
        BalanceSnapshot,
        Base,
        Household,
        InstitutionConnection,
        PlaidConfigRecord,
        TaxProfile,
        Transaction,
        VaultDocument,
        new_uuid,
    )
    from app.services.plaid_service import (
        create_link_token,
        exchange_public_token,
        finalize_plaid_connection,
        normalize_institution_id,
        sync_plaid_connection,
    )

    assert len(Base.metadata.tables) >= 35
    for obj in (
        Account,
        BalanceSnapshot,
        Household,
        InstitutionConnection,
        PlaidConfigRecord,
        TaxProfile,
        Transaction,
        VaultDocument,
        new_uuid,
        ensure_schema,
        consolidate_similar_categories,
        deduplicate_existing_transactions,
        purge_anomalous_historical_snapshots,
        purge_balance_entry_transactions,
        purge_pdf_txns_covered_by_plaid,
        reclassify_credit_card_autopays,
        unexclude_explicit_rent_and_housing_txns,
        create_link_token,
        exchange_public_token,
        finalize_plaid_connection,
        normalize_institution_id,
        sync_plaid_connection,
    ):
        assert obj is not None
