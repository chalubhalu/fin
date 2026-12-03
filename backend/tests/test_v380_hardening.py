"""v3.8.0 hardening tests: year-versioned JSON tax tables, yfinance circuit breaker & Stooq history, and modular imports."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import httpx
from fastapi.testclient import TestClient

from app.services import market_data
from app.services.tax_tables import (
    FED_BRACKETS,
    FED_STD_DEDUCTION_MINOR,
    compute_progressive_tax,
    get_federal_tax_table,
    list_available_tax_years,
)
from tests.conftest import init_and_get_csrf


def test_year_versioned_json_tax_tables_2025_vs_2026_and_fallback(client: TestClient) -> None:
    years = list_available_tax_years()
    assert 2025 in years
    assert 2026 in years

    t2025 = get_federal_tax_table(2025)
    assert t2025.tax_year == 2025
    assert "2024-40" in t2025.source_citation
    assert t2025.is_fallback is False
    assert t2025.standard_deduction_minor["single"] == 1_500_000
    assert t2025.standard_deduction_minor["mfj"] == 3_000_000
    assert t2025.brackets["single"][0][0] == 1_192_500
    assert t2025.brackets["mfj"][0][0] == 2_385_000

    t2026 = get_federal_tax_table(2026)
    assert t2026.tax_year == 2026
    assert "2025-32" in t2026.source_citation
    assert t2026.is_fallback is False
    assert t2026.standard_deduction_minor["single"] == 1_610_000
    assert t2026.standard_deduction_minor["mfj"] == 3_220_000
    assert t2026.standard_deduction_minor["hoh"] == 2_415_000
    assert t2026.brackets["single"][0][0] == 1_240_000
    assert t2026.brackets["mfj"][0][0] == 2_480_000
    assert FED_STD_DEDUCTION_MINOR["mfj"] == 3_220_000
    assert FED_BRACKETS["mfj"][0][0] == 2_480_000

    # Unsupported future year falls back cleanly to latest bundled table (2026)
    t_future = get_federal_tax_table(2029)
    assert t_future.is_fallback is True
    assert t_future.tax_year == max(years)

    # Verify API tax estimate switches dynamically between 2025 (Rev. Proc. 2024-40) and 2026 (Rev. Proc. 2025-32)
    csrf = init_and_get_csrf(client)
    for yr in (2025, 2026):
        res_prof = client.put(
            "/api/v1/tax/profile",
            headers={"X-CSRF-Token": csrf},
            json={"tax_year": yr, "filing_status": "single", "state": "TX", "other_income_minor": 10_000_000},
        )
        assert res_prof.status_code == 200

    est_2025 = client.get("/api/v1/tax/estimate?tax_year=2025").json()
    est_2026 = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_2025["tax_table_year"] == 2025
    assert "2024-40" in est_2025["tax_table_citation"]
    assert est_2025["fed_taxable_income_minor"] == 10_000_000 - 1_500_000
    assert est_2025["fed_liability_minor"] == compute_progressive_tax(8_500_000, t2025.brackets["single"])

    assert est_2026["tax_table_year"] == 2026
    assert "2025-32" in est_2026["tax_table_citation"]
    assert est_2026["fed_taxable_income_minor"] == 10_000_000 - 1_610_000
    assert est_2026["fed_liability_minor"] == compute_progressive_tax(8_390_000, t2026.brackets["single"])
    assert est_2026["fed_liability_minor"] < est_2025["fed_liability_minor"]


def test_yfinance_circuit_breaker_stooq_history_and_provider_modes(monkeypatch) -> None:
    market_data._YFINANCE_BREAKER.reset()
    try:
        # 1) Offline mode skips all quote/history fetches immediately
        monkeypatch.setenv("FIN_QUOTE_PROVIDER", "offline")
        assert market_data.get_configured_quote_provider() == "offline"
        assert market_data.default_quote_fetcher(["VTI", "MSFT"]) == {}
        assert market_data.default_history_fetcher(["VTI"], date(2026, 1, 1), date(2026, 2, 1)) == {}

        # 2) Stooq mode skips yfinance and calls Stooq directly
        monkeypatch.setenv("FIN_QUOTE_PROVIDER", "stooq")
        assert market_data.get_configured_quote_provider() == "stooq"
        monkeypatch.setattr(
            market_data,
            "_fetch_stooq_quotes",
            lambda syms: {s: ("285.1200", "stooq", "280.0000") for s in syms},
        )
        monkeypatch.setattr(market_data, "_fetch_coingecko_quotes", lambda _syms: {})
        q_stooq = market_data.default_quote_fetcher(["VTI"])
        assert q_stooq["VTI"] == ("285.1200", "stooq", "280.0000")

        # 3) _fetch_stooq_history parses weekly CSV deterministically (no live network)
        def fake_http_get(url: str) -> httpx.Response:
            assert "stooq.com/q/d/l/" in url
            csv_body = (
                "Date,Open,High,Low,Close,Volume\n"
                "2026-01-02,275.00,280.00,274.00,278.50,100000\n"
                "2026-01-09,278.50,285.00,277.00,283.25,120000\n"
            )
            return httpx.Response(200, text=csv_body)

        hist = market_data._fetch_stooq_history(["VTI"], date(2026, 1, 1), date(2026, 1, 15), http_get=fake_http_get)
        assert hist["VTI"][date(2026, 1, 2)] == Decimal("278.5000")
        assert hist["VTI"][date(2026, 1, 9)] == Decimal("283.2500")

        # 4) Auto mode trips circuit breaker after 3 consecutive yfinance failures and skips it on 4th
        monkeypatch.setenv("FIN_QUOTE_PROVIDER", "auto")
        yf_calls = {"count": 0}

        def failing_tickers(_arg: str):  # type: ignore[no-untyped-def]
            yf_calls["count"] += 1
            raise RuntimeError("Yahoo 429 rate limited")

        import sys

        monkeypatch.setitem(sys.modules, "yfinance", SimpleNamespace(Tickers=failing_tickers))
        for _ in range(3):
            market_data.default_quote_fetcher(["VTI"])
        assert yf_calls["count"] == 3
        assert market_data._YFINANCE_BREAKER.is_open is True

        # 4th call bypasses yfinance completely while breaker is open and still returns Stooq quote
        q_fallback = market_data.default_quote_fetcher(["VTI"])
        assert yf_calls["count"] == 3
        assert q_fallback["VTI"][1] == "stooq"
    finally:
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
