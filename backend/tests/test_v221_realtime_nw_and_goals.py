"""v2.21.0 tests: Realtime Portfolio Net Worth, Crash Guardrail, my529 YTD Goals, and Age-Aware Per-Partner Mega Backdoor Roth."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Holding, PaystubSnapshot, Security, SecurityQuote, Transaction, User
from app.main import create_app
from app.services.analytics.shared import is_account_stale
from app.services.market_data import refresh_portfolio_quotes
from tests.conftest import init_and_get_csrf


def test_realtime_net_worth_live_holdings_constant_untracked_and_crash_guardrail(tmp_path: Path) -> None:
    """Realtime NW computes intraday day_change_minor/bps, flags constant_untracked portfolios, guards 0-balance crashes, and detects crash_anomalies."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # 1. Live-priced brokerage account (with a bad 0 current_balance_minor to test crash guardrail!)
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Live Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        # 2. Constant-untracked 401(k) account (0 holdings, explicit CONSTANT proxy)
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard Unknown 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
                "proxy_symbol": "CONSTANT",
            },
        ).json()["id"]

        # 3. Checking account that had an unexplained >25% and >$10k drop vs yesterday
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,  # $10k today
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equities")
            db.add(sec)
            db.flush()

            # 100 shares @ $250 = $25,000; previous close $240 = $24,000 -> +$1,000 today
            db.add(
                SecurityQuote(
                    security_id=sec.id,
                    price_decimal="250.0000",
                    previous_close_decimal="240.0000",
                    source="yfinance",
                    is_stale=False,
                )
            )
            db.add(
                Holding(
                    account_id=brok_id,
                    security_id=sec.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=2_500_000,
                    cost_basis_minor=2_000_000,
                    quote_source="yfinance",
                    price_is_stale=False,
                )
            )
            # Yesterday snapshot for checking = $40,000 (dropped $30,000 without outflow tx!)
            db.add(
                BalanceSnapshot(
                    account_id=chk_id,
                    snapshot_date=date.today() - timedelta(days=1),
                    balance_minor=4_000_000,
                    source="plaid",
                )
            )
            db.commit()

        # Summary & timeseries hold chk_id at $40k (circuit breaker) and use holdings_sum ($25k) for brok_id
        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        assert summ["net_worth_minor"] == 2_500_000 + 5_000_000 + 4_000_000
        assert len(summ["crash_anomalies"]) == 1
        assert summ["crash_anomalies"][0]["account_id"] == chk_id
        assert summ["crash_anomalies"][0]["drop_minor"] == 3_000_000

        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        assert rt["net_worth_minor"] == 11_500_000
        assert rt["day_change_minor"] == 100_000  # +$1,000 today
        # prev_nw = 11,400,000 -> 100,000 / 11,400,000 * 10000 = 88 bps
        assert rt["day_change_bps"] == 88
        assert rt["live_priced_count"] == 1
        assert len(rt["untracked_accounts"]) == 1
        assert rt["untracked_accounts"][0]["account_id"] == k401_id
        assert rt["untracked_accounts"][0]["pricing_mode"] == "constant_untracked"
        assert "Holdings unknown" in (rt["untracked_accounts"][0]["reason"] or "")
        assert len(rt["crash_anomalies"]) == 1

        # Test refresh_portfolio_quotes with 3-tuple fetcher updates previous_close_decimal & applies delta
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            from app.db.repository import ViewerContext

            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")
            res = refresh_portfolio_quotes(
                db,
                vctx,
                quote_fetcher=lambda syms: {"VTI": ("260.0000", "yfinance", "250.0000")},
            )
            assert res["updated_count"] == 1

        rt2 = c.get("/api/v1/net-worth/realtime?scope=household").json()
        assert rt2["net_worth_minor"] == 2_600_000 + 5_000_000 + 4_000_000
        assert rt2["day_change_minor"] == 100_000

        # Forecast starting_net_worth_minor must match realtime net_worth_minor to the exact cent
        fc = c.get("/api/v1/projections/forecast?scope=household").json()
        assert fc["starting_net_worth_minor"] == rt2["net_worth_minor"]
        assump = c.get("/api/v1/projections/assumptions?scope=household").json()
        bal_by_id = {a["account_id"]: a["current_balance_minor"] for a in assump["account_assumptions"]}
        assert bal_by_id[brok_id] == 2_600_000
        assert bal_by_id[chk_id] == 4_000_000


def test_annual_goals_my529_ytd_and_age_aware_per_partner_mega_backdoor(tmp_path: Path) -> None:
    """get_annual_goals aggregates my529 bank transfers and computes age-aware per-partner Mega Backdoor without pooling an empty spouse's $72k."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 2_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        )

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            alex.birth_year = 1990  # age 36 in 2026 (< 50)
            hh = alex.household_id

            # Spouse 2 with NO 401(k) paystub
            jordan = User(
                household_id=hh,
                email="jordan@example.com",
                display_name="Jordan",
                role="partner",
                birth_year=1992,
                password_hash=alex.password_hash,
            )
            db.add(jordan)
            db.flush()

            # Alex maxed 401(k): 2,450,000 + 1,225,000 match + 3,525,000 after-tax = 7,200,000
            db.add(
                PaystubSnapshot(
                    household_id=hh,
                    partner_user_id=alex.id,
                    employer_name="Acme Corp",
                    pay_date=date(2026, 11, 28),
                    tax_year=2026,
                    ytd_gross_minor=30_000_000,
                    ytd_pretax_401k_minor=2_450_000,
                    ytd_employer_401k_match_minor=1_225_000,
                    ytd_aftertax_401k_minor=3_525_000,
                )
            )
            # Bank transfer to my529 in 2026
            db.add(
                Transaction(
                    household_id=hh,
                    account_id=chk_id,
                    idempotency_fingerprint="fp_529_goal_1",
                    posted_date=date(2026, 6, 15),
                    amount_minor=-600_000,
                    currency="USD",
                    status="posted",
                    merchant_raw="ACH Debit UTAH ED SAV",
                    merchant_normalized="ACH Debit UTAH ED SAV",
                    description_raw="ACH Debit UTAH ED SAV",
                )
            )
            db.commit()

            goals_res = c.get("/api/v1/goals/annual?year=2026&scope=household").json()
            by_key = {g["key"]: g for g in goals_res["goals"]}

            assert by_key["529"]["contributed_minor"] == 600_000
            # Mega backdoor target must be 3,525,000 (100% maxed), NOT $107k!
            assert by_key["mega_backdoor"]["target_minor"] == 3_525_000
            assert by_key["mega_backdoor"]["contributed_minor"] == 3_525_000
            assert by_key["mega_backdoor"]["progress_bps"] == 10000
            assert len(by_key["mega_backdoor"]["member_breakdown"]) == 2

            # Age 50 catch-up & age 61 SECURE 2.0 super catch-up
            alex.birth_year = 1976  # age 50 in 2026 -> 402(g) $32.5k, 415(c) $80k
            jordan.birth_year = 1965  # age 61 in 2026 -> 402(g) $35.75k, 415(c) $83.25k
            db.commit()

        goals_catchup = c.get("/api/v1/goals/annual?year=2026&scope=household").json()
        by_key_c = {g["key"]: g for g in goals_catchup["goals"]}
        assert by_key_c["401k_pretax"]["target_minor"] == 3_250_000 + 3_575_000
        assert by_key_c["mega_backdoor"]["target_minor"] == 8_000_000 - 2_450_000 - 1_225_000
        assert by_key_c["ira"]["target_minor"] == 800_000 + 800_000


def test_is_account_stale_semantics() -> None:
    """Inactive accounts never stale; manual accounts use 35d window; connected accounts use 7d window."""
    now = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    ts_10d = (now - timedelta(days=10)).isoformat()
    ts_40d = (now - timedelta(days=40)).isoformat()

    assert not is_account_stale(
        Account(name="Closed", sync_health="stale", is_active=False, last_synced_at=ts_40d),
        now=now,
    )
    assert not is_account_stale(
        Account(name="Manual 10d", sync_health="manual", is_active=True, last_synced_at=ts_10d),
        now=now,
    )
    assert is_account_stale(
        Account(name="Manual 40d", sync_health="manual", is_active=True, last_synced_at=ts_40d),
        now=now,
    )
    assert is_account_stale(
        Account(name="Plaid 10d", sync_health="fresh", is_active=True, last_synced_at=ts_10d),
        now=now,
    )
