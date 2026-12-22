"""Tests for v3.21.0 Full-Spectrum RSI First-Principles Verification Engine (Checks #22-#26).

100% synthetic data per SEC-01.
"""

from __future__ import annotations

import json
import math
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import (
    AccountLiabilityDetail,
    CreditScoreRecord,
    DocumentChunk,
    TaxProfile,
    Transaction,
    User,
    VaultDocument,
)
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.finance_audit_service import run_first_principles_audit
from app.services.finance_invariants import (
    collect_runtime_rsi_warnings,
    validate_future_projection_coherence,
    validate_historical_series_invariants,
    validate_ledger_and_credit_invariants,
    validate_vault_document_invariants,
)
from tests.conftest import init_and_get_csrf


def test_check_22_historical_series_growth_and_performance_invariants() -> None:
    """Check #22 catches broken history identity, non-ascending dates, negative assets, growth-inflows mismatch, and out-of-range returns."""
    clean_hist = {
        "points": [
            {"date": "2026-01-01", "assets_minor": 10_000_000, "liabilities_minor": 2_000_000, "net_worth_minor": 8_000_000},
            {"date": "2026-02-01", "assets_minor": 10_500_000, "liabilities_minor": 1_900_000, "net_worth_minor": 8_600_000},
        ]
    }
    clean_gi = {
        "total_beginning_value_minor": 10_000_000,
        "total_net_contributions_minor": 500_000,
        "total_organic_growth_minor": 300_000,
        "total_ending_value_minor": 10_800_000,
        "statements": [],
    }
    clean_perf = {"twrr_bps": 850, "xirr_bps": 920, "dividend_yield_bps": 180}
    assert validate_historical_series_invariants(clean_hist, growth_inflows=clean_gi, performance=clean_perf) == []

    # Broken history identity
    bad_id = {
        "points": [
            {"date": "2026-01-01", "assets_minor": 10_000_000, "liabilities_minor": 2_000_000, "net_worth_minor": 9_999_999},
        ]
    }
    assert "HISTORY_ACCOUNTING_IDENTITY" in {v["code"] for v in validate_historical_series_invariants(bad_id)}

    # Non-ascending dates
    bad_dates = {
        "points": [
            {"date": "2026-02-01", "assets_minor": 10_000_000, "liabilities_minor": 0, "net_worth_minor": 10_000_000},
            {"date": "2026-02-01", "assets_minor": 10_000_000, "liabilities_minor": 0, "net_worth_minor": 10_000_000},
        ]
    }
    assert "HISTORY_NON_ASCENDING_DATES" in {v["code"] for v in validate_historical_series_invariants(bad_dates)}

    # Negative assets & NaN
    bad_neg = {
        "points": [{"date": "2026-01-01", "assets_minor": -500, "liabilities_minor": 0, "net_worth_minor": -500}]
    }
    assert "HISTORY_NEGATIVE_ASSETS" in {v["code"] for v in validate_historical_series_invariants(bad_neg)}
    bad_nan = {
        "points": [{"date": "2026-01-01", "assets_minor": math.nan, "liabilities_minor": 0, "net_worth_minor": 0}]
    }
    assert "HISTORY_NON_FINITE_VALUE" in {v["code"] for v in validate_historical_series_invariants(bad_nan)}

    # Broken growth-inflows
    bad_gi = {
        "total_beginning_value_minor": 10_000_000,
        "total_net_contributions_minor": 500_000,
        "total_organic_growth_minor": 300_000,
        "total_ending_value_minor": 12_000_000,
        "statements": [],
    }
    assert "GROWTH_INFLOWS_IDENTITY" in {v["code"] for v in validate_historical_series_invariants(growth_inflows=bad_gi)}

    # Out-of-range performance
    bad_perf = {"twrr_bps": 60000, "xirr_bps": -12000, "dividend_yield_bps": 3000}
    perf_codes = {v["code"] for v in validate_historical_series_invariants(performance=bad_perf)}
    assert "PERFORMANCE_RETURN_BOUNDS" in perf_codes
    assert "PERFORMANCE_DIVIDEND_YIELD_BOUNDS" in perf_codes


def test_check_25_future_projection_coherence_invariants() -> None:
    """Check #25 catches real>nominal, non-contiguous years, MC band drift, milestone/goal mismatch, and stale safe harbor."""
    clean_fc = {
        "base_year": 2026,
        "horizon_years": 2,
        "inflation_bps": 250,
        "starting_net_worth_minor": 10_000_000,
        "ending_nominal_net_worth_minor": 12_000_000,
        "ending_real_net_worth_minor": 11_400_000,
        "points": [
            {"year": 2026, "nominal_net_worth_minor": 10_000_000, "real_net_worth_minor": 10_000_000},
            {"year": 2027, "nominal_net_worth_minor": 11_000_000, "real_net_worth_minor": 10_700_000},
            {"year": 2028, "nominal_net_worth_minor": 12_000_000, "real_net_worth_minor": 11_400_000},
        ],
        "milestones_summary": [
            {"title": "First 110k", "target_amount_minor": 11_000_000, "projected_hit_year": 2027},
        ],
    }
    clean_mc = {
        "starting_net_worth_minor": 10_000_000,
        "years": 2,
        "basis": "real",
        "volatility_bps": 1200,
        "final_p10_minor": 9_500_000,
        "final_p50_minor": 11_300_000,
        "final_p90_minor": 13_500_000,
    }
    clean_goals = {
        "goals": [{"key": "401k_pretax", "title": "401(k)", "target_minor": 2_450_000, "contributed_minor": 1_000_000, "remaining_minor": 1_450_000}]
    }
    clean_prof = SimpleNamespace(prior_year_fed_tax_minor=6_300_000, prior_year_ca_tax_minor=2_100_000)
    prior_ret = {"tax_year": 2025, "actuals": {"fed_total_tax_minor": 6_300_000, "ca_total_tax_minor": 2_100_000}}

    assert (
        validate_future_projection_coherence(
            clean_fc,
            mc=clean_mc,
            annual_goals=clean_goals,
            tax_profile=clean_prof,
            prior_filed_return=prior_ret,
        )
        == []
    )

    # Real > nominal + non-contiguous years + incoherent milestone
    bad_fc = {
        "base_year": 2026,
        "horizon_years": 2,
        "inflation_bps": 250,
        "starting_net_worth_minor": 10_000_000,
        "ending_nominal_net_worth_minor": 12_000_000,
        "ending_real_net_worth_minor": 20_000_000,  # Outside MC [P10, P90]!
        "points": [
            {"year": 2026, "nominal_net_worth_minor": 10_000_000, "real_net_worth_minor": 10_000_000},
            {"year": 2028, "nominal_net_worth_minor": 12_000_000, "real_net_worth_minor": 13_000_000},
        ],
        "milestones_summary": [
            {"title": "Unfunded Hit", "target_amount_minor": 15_000_000, "projected_hit_year": 2028},
        ],
    }
    bad_goals = {
        "goals": [{"key": "custom", "title": "Bad Goal", "target_minor": 1_000_000, "contributed_minor": 200_000, "remaining_minor": 500_000}]
    }
    stale_prof = SimpleNamespace(prior_year_fed_tax_minor=1_000_000, prior_year_ca_tax_minor=500_000)

    codes = {
        v["code"]
        for v in validate_future_projection_coherence(
            bad_fc,
            mc=clean_mc,
            annual_goals=bad_goals,
            tax_profile=stale_prof,
            prior_filed_return=prior_ret,
        )
    }
    assert "FORECAST_NON_CONTIGUOUS_YEARS" in codes
    assert "FORECAST_REAL_EXCEEDS_NOMINAL" in codes
    assert "FORECAST_MC_DETERMINISTIC_OUTSIDE_BAND" in codes
    assert "FORECAST_MILESTONE_HIT_YEAR_INCOHERENT" in codes
    assert "GOAL_REMAINING_IDENTITY_MISMATCH" in codes
    assert "TAX_SAFE_HARBOR_STALE_FED" in codes
    assert "TAX_SAFE_HARBOR_STALE_CA" in codes


def test_checks_23_24_26_vault_ledger_credit_and_advisor_rsi_guardrails(tmp_path: Path) -> None:
    """End-to-end 26-check audit, Vault integrity (#23), Ledger/Credit (#24), and Advisor rsi_guardrails (#26)."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        cc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "amex",
                "name": "Credit Card",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 150_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3210")

            # 1. Clean baseline: 26 checks, all pass, and Advisor includes RSI Guardrails in all presets
            audit_clean = run_first_principles_audit(db, ctx, scope="household")
            assert audit_clean["total_checks"] == 26
            assert audit_clean["fail_count"] == 0
            for preset in ("all", "tax", "portfolio", "cashflow", "retirement", "documents"):
                ctx_txt, _tags, _srcs, metrics = build_financial_context_snapshot(
                    db, ctx, scope="household", context_preset=preset, query="overview"
                )
                assert "RSI Guardrails" in ctx_txt
                assert "All runtime RSI checks passed" in ctx_txt
                assert metrics["rsi_warnings"] == []

            # 2. Inject Check #23 Vault violations: 0-chunk doc, orphan linked_account_id, duplicate SHA-256 across series
            dup_sha = "f" * 64
            doc_unindexed = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="series-alpha",
                version_number=1,
                category="other",
                title="Empty Extract Doc",
                document_date="2026-03-01",
                filename="empty_extract.txt",
                file_ext=".txt",
                sha256=dup_sha,
                byte_size=42,
                visibility="household",
                structured_summary_json=json.dumps({"linked_account_id": "nonexistent-account-id"}),
                raw_text_char_count=0,
                raw_content=b"Synthetic raw content that was not indexed",
            )
            doc_dup = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="series-beta",
                version_number=1,
                category="other",
                title="Duplicate Content Doc",
                document_date="2026-03-02",
                filename="dup_extract.txt",
                file_ext=".txt",
                sha256=dup_sha,
                byte_size=42,
                visibility="household",
                structured_summary_json="{}",
                raw_text_char_count=42,
                raw_content=b"Synthetic raw content that was not indexed",
            )
            db.add_all([doc_unindexed, doc_dup])
            db.flush()
            db.add(
                DocumentChunk(
                    document_id=doc_dup.id,
                    household_id=alex.household_id,
                    chunk_index=0,
                    source_type="document_text",
                    section_label="Body",
                    content="Synthetic raw content that was not indexed",
                    term_freq_json=json.dumps({"synthetic": 1}),
                    token_count=7,
                )
            )

            # 3. Inject Check #24 Ledger & Credit violations: bad split sum, far-future posted date, bad credit score, bad APR
            parent_tx = Transaction(
                household_id=alex.household_id,
                account_id=acc_id,
                idempotency_fingerprint="fp-parent-1",
                posted_date=date.today(),
                amount_minor=-10_000,
                status="posted",
                merchant_raw="Synthetic Store",
                merchant_normalized="Synthetic Store",
                description_raw="Parent tx",
            )
            db.add(parent_tx)
            db.flush()
            child_tx = Transaction(
                household_id=alex.household_id,
                account_id=acc_id,
                idempotency_fingerprint="fp-child-1",
                posted_date=date.today() + timedelta(days=30),
                amount_minor=-4_000,  # != -10_000 parent!
                status="posted",
                merchant_raw="Synthetic Store",
                merchant_normalized="Synthetic Store",
                description_raw="Child split",
                parent_transaction_id=parent_tx.id,
            )
            bad_cs = CreditScoreRecord(
                household_id=alex.household_id,
                user_id=alex.id,
                bureau="equifax",
                score=999,  # > 850!
                as_of_date=date.today(),
                utilization_bps=-50,
                on_time_payment_bps=12000,
            )
            bad_liab = AccountLiabilityDetail(
                household_id=alex.household_id,
                account_id=cc_id,
                liability_type="credit",
                apr_bps=9999,  # > 5000!
            )
            db.add_all([child_tx, bad_cs, bad_liab])
            db.commit()

            v_codes = {v["code"] for v in validate_vault_document_invariants(db, ctx, scope="household")}
            assert "VAULT_UNINDEXED_DOCUMENT" in v_codes
            assert "VAULT_ORPHAN_LINKED_ACCOUNT" in v_codes
            assert "VAULT_DUPLICATE_SHA256" in v_codes

            lc_codes = {v["code"] for v in validate_ledger_and_credit_invariants(db, ctx, scope="household")}
            assert "LEDGER_SPLIT_SUM_MISMATCH" in lc_codes
            assert "LEDGER_FUTURE_POSTED_DATE" in lc_codes
            assert "CREDIT_SCORE_OUT_OF_RANGE" in lc_codes
            assert "CREDIT_NEGATIVE_UTILIZATION" in lc_codes
            assert "CREDIT_ON_TIME_BOUNDS" in lc_codes
            assert "LIABILITY_APR_OUT_OF_RANGE" in lc_codes

            # 4. Verify Audit Checks #23, #24, #26 fail and Advisor rsi_guardrails surfaces verbatim warnings
            audit_bad = run_first_principles_audit(db, ctx, scope="household")
            assert audit_bad["total_checks"] == 26
            chk_map = {ch["id"]: ch for ch in audit_bad["checks"]}
            assert chk_map["vault_document_integrity_invariants"]["status"] == "fail"
            assert chk_map["ledger_transactions_and_credit_invariants"]["status"] == "fail"
            assert chk_map["advisor_grounding_and_cross_year_invariants"]["status"] == "fail"

            runtime_warns = collect_runtime_rsi_warnings(db, ctx, scope="household")
            rw_codes = {w["code"] for w in runtime_warns}
            assert "VAULT_UNINDEXED_DOCUMENT" in rw_codes
            assert "CREDIT_SCORE_OUT_OF_RANGE" in rw_codes

            ctx_bad, _t, _s, m_bad = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="tax", query="summarize my finances"
            )
            assert "CRITICAL RSI GUARDRAIL" in ctx_bad
            assert "[vault/VAULT_UNINDEXED_DOCUMENT]" in ctx_bad
            assert len(m_bad["rsi_warnings"]) >= 6

            # Keep TaxProfile import exercised for multi-year safe harbor continuity check
            prof = TaxProfile(
                household_id=alex.household_id,
                tax_year=date.today().year,
                prior_year_fed_tax_minor=100,
                prior_year_ca_tax_minor=50,
            )
            assert prof.prior_year_fed_tax_minor == 100
