"""Real E2E Post-Unlock Performance Benchmark Test for Wave-1 Hero Endpoints (v3.17.1, SEC-01 synthetic data)."""

from __future__ import annotations

import time
from datetime import date, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import BalanceSnapshot, Category, Holding, PaystubSnapshot, Security, SecurityQuote, Transaction, User
from app.main import create_app
from app.services.read_cache import clear_read_cache


def test_post_unlock_wave1_hero_e2e_cold_and_warm_perf(tmp_path: Path) -> None:
    """Real SQLCipher init -> seed -> lock -> unlock -> measure cold & warm Wave-1 hero latencies."""
    app = create_app(Settings(data_dir=tmp_path / "vault_e2e_perf", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_r = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic E2E Perf Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert init_r.status_code in (200, 201), init_r.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Seed 4 realistic accounts: checking, brokerage, 401k, mortgage
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Synthetic Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 4_500_000,
                "visibility": "household",
            },
        ).json()["id"]
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Synthetic Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 45_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Synthetic 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 35_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        mort_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Synthetic Mortgage",
                "account_class": "liability",
                "account_subtype": "mortgage",
                "is_liability": True,
                "current_balance_minor": 42_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            cat = Category(household_id=alex.household_id, name="Groceries", group_type="expense")
            sec_vti = Security(symbol="VTI", name="Total Stock ETF", asset_class="us_equity")
            sec_voo = Security(symbol="VOO", name="S&P 500 ETF", asset_class="us_equity")
            db.add_all([cat, sec_vti, sec_voo])
            db.flush()

            db.add_all(
                [
                    SecurityQuote(
                        security_id=sec_vti.id,
                        price_decimal="250.0000",
                        previous_close_decimal="248.0000",
                        source="yfinance",
                        is_stale=False,
                    ),
                    SecurityQuote(
                        security_id=sec_voo.id,
                        price_decimal="500.0000",
                        previous_close_decimal="497.5000",
                        source="yfinance",
                        is_stale=False,
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=sec_vti.id,
                        quantity_decimal="1800.0000",
                        unit_price_decimal="250.0000",
                        market_value_minor=45_000_000,
                        cost_basis_minor=34_000_000,
                        quote_source="yfinance",
                        price_is_stale=False,
                    ),
                ]
            )

            # 100 days of balance snapshots across all 4 accounts
            snaps: list[BalanceSnapshot] = []
            for day_offset in range(1, 101):
                snap_dt = today - timedelta(days=day_offset)
                snaps.append(BalanceSnapshot(account_id=chk_id, snapshot_date=snap_dt, balance_minor=4_500_000 - day_offset * 1_000, source="manual"))
                snaps.append(BalanceSnapshot(account_id=brok_id, snapshot_date=snap_dt, balance_minor=45_000_000 - day_offset * 15_000, source="manual"))
                snaps.append(BalanceSnapshot(account_id=k401_id, snapshot_date=snap_dt, balance_minor=35_000_000 - day_offset * 10_000, source="manual"))
                snaps.append(BalanceSnapshot(account_id=mort_id, snapshot_date=snap_dt, balance_minor=42_000_000 + day_offset * 5_000, source="manual"))
            db.add_all(snaps)

            # 60 synthetic transactions over 90 days
            txs: list[Transaction] = []
            for idx in range(60):
                txs.append(
                    Transaction(
                        household_id=alex.household_id,
                        account_id=chk_id,
                        idempotency_fingerprint=f"fp-e2e-tx-{idx}",
                        posted_date=today - timedelta(days=idx + 1),
                        amount_minor=-12_500,
                        category_id=cat.id,
                        merchant_raw="Fresh Market",
                        merchant_normalized="Fresh Market",
                        description_raw="Fresh Market",
                    )
                )
            db.add_all(txs)

            # 1 synthetic paystub
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=today.year,
                    source_type="pdf_upload",
                    employer_name="Acme Corp",
                    pay_date=date(today.year, 12, 26),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=20_000_000,
                    ytd_fed_withheld_minor=3_600_000,
                    ytd_ca_withheld_minor=1_200_000,
                    ytd_pretax_401k_minor=2_350_000,
                )
            )
            db.commit()

        # Lock vault -> GET /vault/users -> Unlock vault (real post-unlock round-trip)
        lock_r = c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
        assert lock_r.status_code == 200, lock_r.text

        users_r = c.get("/api/v1/vault/users")
        assert users_r.status_code == 200, users_r.text
        assert len(users_r.json().get("users", [])) >= 1

        t_unlock0 = time.perf_counter()
        unlock_r = c.post(
            "/api/v1/vault/unlock",
            json={"email": "alex@example.com", "passphrase": "passphrase123456"},
        )
        unlock_ms = round((time.perf_counter() - t_unlock0) * 1000.0, 2)
        assert unlock_r.status_code == 200, unlock_r.text

        clear_read_cache()

        wave1_endpoints = [
            ("nw_summary", "/api/v1/net-worth/summary?scope=household"),
            ("nw_realtime", "/api/v1/net-worth/realtime?scope=household"),
            ("nw_history_1Y", "/api/v1/net-worth/history?scope=household&range=1Y&include_projection=false"),
            ("accounts", "/api/v1/accounts?scope=household"),
        ]

        rows: list[str] = [f"unlock={unlock_ms}ms"]
        for label, url in wave1_endpoints:
            # Cold post-unlock call
            t0 = time.perf_counter()
            r_cold = c.get(url)
            cold_ms = round((time.perf_counter() - t0) * 1000.0, 2)
            assert r_cold.status_code == 200, f"{label} cold failed: {r_cold.text}"
            assert "Server-Timing" in r_cold.headers
            assert "X-Response-Time-Ms" in r_cold.headers
            cold_hdr = float(r_cold.headers["X-Response-Time-Ms"])
            assert cold_ms < 500.0, f"{label} cold {cold_ms}ms >= 500ms"

            # Warm cached call
            t1 = time.perf_counter()
            r_warm = c.get(url)
            warm_ms = round((time.perf_counter() - t1) * 1000.0, 2)
            assert r_warm.status_code == 200, f"{label} warm failed: {r_warm.text}"
            assert "Server-Timing" in r_warm.headers
            assert "X-Response-Time-Ms" in r_warm.headers
            warm_hdr = float(r_warm.headers["X-Response-Time-Ms"])
            assert warm_ms < 100.0, f"{label} warm {warm_ms}ms >= 100ms"

            rows.append(f"{label}(cold={cold_ms}ms/hdr={cold_hdr}ms, warm={warm_ms}ms/hdr={warm_hdr}ms)")

        print("E2E_POST_UNLOCK_PERF:", " | ".join(rows))
