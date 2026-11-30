"""Cross-surface platform invariants for v2.21.0 & v2.22.0: Realtime Net Worth crash guardrail, Age-aware Mega Backdoor & my529 parity, and Credit tradeline -> Net Worth/Accounts parity."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
import sys

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import Settings  # noqa: E402
from app.db.models import Account, BalanceSnapshot, Holding, PaystubSnapshot, Security, SecurityQuote, Transaction, User  # noqa: E402
from app.main import create_app  # noqa: E402
from tests.conftest import init_and_get_csrf  # noqa: E402

ORIGIN = "http://127.0.0.1:8420"


def test_realtime_net_worth_crash_guardrail_and_constant_untracked_parity(tmp_path: Path) -> None:
    """Realtime NW, summary, and timeseries agree on live-holdings guardrail and preserve constant_untracked accounts."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v222_nw", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="taylor@example.com", passphrase="taylor-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        # Live brokerage with 0 cached balance (must fall back to holdings sum via crash guardrail)
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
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

        # Constant-untracked 401(k) with 0 holdings
        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Vanguard Constant 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Checking account with an unexplained >25% & >$10k drop vs yesterday
        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equities")
            db.add(sec)
            db.flush()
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
            db.add(
                BalanceSnapshot(
                    account_id=chk_id,
                    snapshot_date=date.today() - timedelta(days=1),
                    balance_minor=4_000_000,
                    source="plaid",
                )
            )
            db.commit()

        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        ts = c.get("/api/v1/net-worth/timeseries?scope=household&range=1M").json()
        hist = c.get("/api/v1/net-worth/history?scope=household&range=1M").json()

        # Circuit breaker holds SFCU Checking at prior verified 4_000_000 on unexplained 75% ($30k) drop
        expected_nw = 2_500_000 + 5_000_000 + 4_000_000  # 11,500,000
        assert summ["net_worth_minor"] == expected_nw
        assert rt["net_worth_minor"] == expected_nw
        assert ts["points"][-1]["net_worth_minor"] == expected_nw
        assert hist["points"][-1]["net_worth_minor"] == expected_nw

        assert rt["live_priced_count"] == 1
        assert rt["day_change_minor"] == 100_000
        assert len(rt["untracked_accounts"]) == 1
        assert rt["untracked_accounts"][0]["account_id"] == k401_id
        assert rt["untracked_accounts"][0]["pricing_mode"] == "constant_untracked"
        assert rt["untracked_accounts"][0]["value_minor"] == 5_000_000

        assert len(summ["crash_anomalies"]) == 1
        assert len(rt["crash_anomalies"]) == 1
        assert rt["crash_anomalies"][0]["account_id"] == chk_id
        assert rt["crash_anomalies"][0]["protected_balance_minor"] == 4_000_000
        assert rt["crash_anomalies"][0]["reported_balance_minor"] == 1_000_000
        assert rt["crash_anomalies"][0]["drop_minor"] == 3_000_000


def test_per_participant_mega_backdoor_cap_and_my529_ytd_parity(tmp_path: Path) -> None:
    """Mega Backdoor never pools an empty spouse's 415(c) cap, and my529 YTD contributions match across Annual Goals and Sankey."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v222_goals", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="quinn@example.com", passphrase="quinn-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        chk_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 3_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        edu_529_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 1_500_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            quinn = db.scalar(select(User).where(User.email == "quinn@example.com"))
            assert quinn is not None
            quinn.birth_year = 1990
            hh = quinn.household_id

            # Spouse with no 401(k) paystub: must NOT expand Quinn's Mega Backdoor target
            spouse = User(
                household_id=hh,
                email="riley@example.com",
                display_name="Riley",
                role="partner",
                birth_year=1992,
                password_hash=quinn.password_hash,
            )
            db.add(spouse)
            db.flush()

            db.add(
                PaystubSnapshot(
                    household_id=hh,
                    partner_user_id=quinn.id,
                    employer_name="Synthetic Tech LLC",
                    pay_date=date(2026, 11, 20),
                    tax_year=2026,
                    ytd_gross_minor=30_000_000,
                    ytd_pretax_401k_minor=2_450_000,
                    ytd_employer_401k_match_minor=1_225_000,
                    ytd_aftertax_401k_minor=3_525_000,
                )
            )
            db.add(
                Transaction(
                    household_id=hh,
                    account_id=chk_id,
                    idempotency_fingerprint="inv222_529_nov",
                    posted_date=date(2026, 11, 10),
                    amount_minor=-600_000,
                    currency="USD",
                    status="posted",
                    merchant_raw="ACH Debit UTAH ED SAV",
                    merchant_normalized="ACH Debit UTAH ED SAV",
                    description_raw="ACH Debit UTAH ED SAV",
                )
            )
            db.commit()

        goals = c.get("/api/v1/goals/annual?year=2026&scope=household").json()
        by_key = {g["key"]: g for g in goals["goals"]}

        # Per-participant Mega Backdoor cap: 7,200,000 - 2,450,000 - 1,225,000 = 3,525,000 (100% maxed)
        assert by_key["mega_backdoor"]["target_minor"] == 3_525_000
        assert by_key["mega_backdoor"]["contributed_minor"] == 3_525_000
        assert by_key["mega_backdoor"]["progress_bps"] == 10000
        assert len(by_key["mega_backdoor"]["member_breakdown"]) == 2

        # Cross-surface my529 YTD contribution parity between Annual Goals and Cashflow Sankey
        sankey = c.get("/api/v1/cashflow/summary?scope=household&month=2026-11").json()
        sankey_nodes = {n.get("account_id"): n["amount_minor"] for n in sankey["sankey_nodes"] if n.get("account_id")}
        assert by_key["529"]["contributed_minor"] == 600_000
        assert sankey_nodes[edu_529_id] == 600_000


def test_credit_tradeline_create_account_reflects_in_net_worth_and_accounts(tmp_path: Path) -> None:
    """1-click create-account from an unlinked credit tradeline adds the liability cleanly to Accounts and Net Worth."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v222_credit", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="blair@example.com", passphrase="blair-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        )

        # Before creating liability from tradeline: Net Worth == 5,000,000, Liabilities == 0
        nw_before = c.get("/api/v1/net-worth/summary?scope=household").json()
        assert nw_before["assets_minor"] == 5_000_000
        assert nw_before["liabilities_minor"] == 0
        assert nw_before["net_worth_minor"] == 5_000_000

        tl = c.post(
            "/api/v1/credit/accounts",
            headers=h,
            json={
                "bureau": "equifax",
                "creditor_name": "SYNTHETIC AUTO FINANCE",
                "account_type": "auto_loan",
                "last4": "7788",
                "reported_balance_minor": 1_800_000,
                "credit_limit_minor": 0,
            },
        ).json()

        cr = c.post(f"/api/v1/credit/accounts/{tl['id']}/create-account", headers=h)
        assert cr.status_code == 201, cr.text
        created_acc = cr.json()["account"]
        assert created_acc["is_liability"] is True
        assert created_acc["current_balance_minor"] == 1_800_000

        # Credit summary shows 0 unlinked tradelines
        credit_summ = c.get("/api/v1/credit/summary?scope=household").json()
        assert credit_summ["unlinked_count"] == 0

        # Accounts summary lists the newly created liability account
        accs = c.get("/api/v1/accounts?scope=household").json()["accounts"]
        matched_acc = next(a for a in accs if a["id"] == created_acc["id"])
        assert matched_acc["is_liability"] is True
        assert matched_acc["current_balance_minor"] == 1_800_000

        # Net Worth summary and Realtime NW reflect the liability identically
        nw_after = c.get("/api/v1/net-worth/summary?scope=household").json()
        rt_after = c.get("/api/v1/net-worth/realtime?scope=household").json()
        assert nw_after["assets_minor"] == 5_000_000
        assert nw_after["liabilities_minor"] == 1_800_000
        assert nw_after["net_worth_minor"] == 3_200_000
        assert rt_after["net_worth_minor"] == 3_200_000


def test_circuit_breaker_holds_all_four_nw_surfaces_and_checklist_action(tmp_path: Path) -> None:
    """Unexplained >=15% (>$10k) drop holds prior verified balance across all 4 NW functions and surfaces nw-anomaly-{id} in checklist."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v2221_cb", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="sage@example.com", passphrase="sage-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 18_000_000,  # Unexplained 28% (-$70k) drop from $250k
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            # Manual account creation already wrote an unverified today snapshot at 18_000_000;
            # add yesterday's verified 25_000_000 snapshot to trigger the >=15% (>$10k) circuit breaker.
            db.add(
                BalanceSnapshot(
                    account_id=acc_id,
                    snapshot_date=date.today() - timedelta(days=1),
                    balance_minor=25_000_000,
                    source="plaid",
                )
            )
            db.commit()

        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        ts = c.get("/api/v1/net-worth/timeseries?scope=household&range=1W").json()
        hist = c.get("/api/v1/net-worth/history?scope=household&range=1W").json()

        assert summ["net_worth_minor"] == 25_000_000
        assert rt["net_worth_minor"] == 25_000_000
        assert ts["points"][-1]["net_worth_minor"] == 25_000_000
        assert hist["points"][-1]["net_worth_minor"] == 25_000_000

        assert len(summ["crash_anomalies"]) == 1
        assert len(rt["crash_anomalies"]) == 1
        assert summ["crash_anomalies"][0]["account_id"] == acc_id
        assert summ["crash_anomalies"][0]["protected_balance_minor"] == 25_000_000
        assert summ["crash_anomalies"][0]["reported_balance_minor"] == 18_000_000
        assert summ["crash_anomalies"][0]["drop_minor"] == 7_000_000

        chk = c.get("/api/v1/checklist").json()
        anom_items = [t for t in chk["tasks"] if t["task_key"] == f"nw-anomaly-{acc_id}"]
        assert len(anom_items) == 1
        assert anom_items[0]["priority"] == "high"
        assert anom_items[0]["task_type"] == "decision"

        # Resolving via restore_prior repairs balance, clears anomaly, and clears checklist action while preserving 25_000_000 across all 4 NW surfaces
        res = c.post(
            f"/api/v1/net-worth/anomalies/{acc_id}/resolve",
            headers=h,
            json={"action": "restore_prior"},
        )
        assert res.status_code == 200, res.text

        summ2 = c.get("/api/v1/net-worth/summary?scope=household").json()
        rt2 = c.get("/api/v1/net-worth/realtime?scope=household").json()
        ts2 = c.get("/api/v1/net-worth/timeseries?scope=household&range=1W").json()
        hist2 = c.get("/api/v1/net-worth/history?scope=household&range=1W").json()
        chk2 = c.get("/api/v1/checklist").json()

        assert summ2["net_worth_minor"] == 25_000_000
        assert rt2["net_worth_minor"] == 25_000_000
        assert ts2["points"][-1]["net_worth_minor"] == 25_000_000
        assert hist2["points"][-1]["net_worth_minor"] == 25_000_000
        assert summ2["crash_anomalies"] == []
        assert rt2["crash_anomalies"] == []
        assert [t for t in chk2["tasks"] if t["task_key"] == f"nw-anomaly-{acc_id}"] == []


def test_backward_cliff_strips_consecutive_partial_snapshots_across_nw_apis(tmp_path: Path) -> None:
    """Consecutive partial snapshots (<45% and >=$50k cliff within 45d of today) on retirement account are stripped across /history, /timeseries, and /breakdown."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v2231_cliff", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="drew@example.com", passphrase="drew-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        ret_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "vanguard",
                "name": "Vanguard Retirement 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 60_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "sfcu",
                "name": "SFCU Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        )

        today = date.today()
        d_60 = today - timedelta(days=60)
        d_15 = today - timedelta(days=15)
        d_7 = today - timedelta(days=7)
        d_1 = today - timedelta(days=1)

        with Session(app.state.vault_runtime.engine) as db:
            db.add_all(
                [
                    BalanceSnapshot(account_id=ret_id, snapshot_date=d_60, balance_minor=58_000_000, source="plaid"),
                    # Three consecutive partial-balance outliers within 45d of today (<45% of 60M, >=5M cliff)
                    BalanceSnapshot(account_id=ret_id, snapshot_date=d_15, balance_minor=15_000_000, source="plaid"),
                    BalanceSnapshot(account_id=ret_id, snapshot_date=d_7, balance_minor=14_000_000, source="plaid"),
                    BalanceSnapshot(account_id=ret_id, snapshot_date=d_1, balance_minor=16_000_000, source="plaid"),
                ]
            )
            db.commit()

        hist = c.get("/api/v1/net-worth/history?scope=household&range=3M").json()
        ts = c.get("/api/v1/net-worth/timeseries?scope=household&range=3M").json()
        bd = c.get(f"/api/v1/net-worth/breakdown?scope=household&date={d_1.isoformat()}").json()

        hist_pts = hist["points"]
        ts_pts = ts["points"]
        assert hist_pts and ts_pts

        # Legitimate d_60 (58M + 5M = 63M) is preserved while consecutive 15M/14M/16M outliers (19M-21M) are stripped
        for pt in hist_pts:
            assert pt["net_worth_minor"] >= 63_000_000, f"/history dipped at {pt}"
        for pt in ts_pts:
            assert pt["net_worth_minor"] >= 63_000_000, f"/timeseries dipped at {pt}"

        # /breakdown on yesterday must show >=64M total NW and >=59M on the retirement account (never 16M)
        assert bd["net_worth_minor"] >= 64_000_000
        ret_bd = next(a for a in bd["accounts"] if a["account_id"] == ret_id)
        assert ret_bd["balance_minor"] >= 59_000_000


def test_breakdown_guarded_today_parity_and_365d_partial_snapshot_filter(tmp_path: Path) -> None:
    """Breakdown uses guarded today balances (matching /summary & /realtime) and strips <20% (>=$100k) 120d partial snapshots across /history, /timeseries & /breakdown."""
    app = create_app(Settings(data_dir=tmp_path / "inv_v2232_bd", deployment_mode="local"))

    with TestClient(app, base_url=ORIGIN) as c:
        csrf = init_and_get_csrf(c, email="avery_bd@example.com", passphrase="avery-bd-passphrase-123")
        h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage Guarded",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 80_000_000,
                "visibility": "household",
            },
        ).json()["id"]
        rsu_id = c.post(
            "/api/v1/accounts/manual",
            headers=h,
            json={
                "institution_id": "morgan_stanley",
                "name": "Synthetic Equity RSU",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 100_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        d_2 = today - timedelta(days=2)
        d_120 = today - timedelta(days=120)

        with Session(app.state.vault_runtime.engine) as db:
            # Healthy snapshot at d-2 ($800k) + crashed live balance ($5) on brokerage
            db.add(BalanceSnapshot(account_id=brok_id, snapshot_date=d_2, balance_minor=80_000_000, source="plaid"))
            brok_acc = db.get(Account, brok_id)
            assert brok_acc is not None
            brok_acc.current_balance_minor = 500
            # Also crash today's unverified snapshot so both balance & snapshot reflect crash
            today_snap = db.scalar(
                select(BalanceSnapshot).where(
                    BalanceSnapshot.account_id == brok_id, BalanceSnapshot.snapshot_date == today
                )
            )
            if today_snap is not None:
                today_snap.balance_minor = 500

            # 120-day-old <20% partial-account snapshot ($40k = 4% of $1M) on RSU account
            db.add(BalanceSnapshot(account_id=rsu_id, snapshot_date=d_120, balance_minor=4_000_000, source="plaid"))
            db.commit()

        summ = c.get("/api/v1/net-worth/summary?scope=household").json()
        rt = c.get("/api/v1/net-worth/realtime?scope=household").json()
        bd_d2 = c.get(f"/api/v1/net-worth/breakdown?scope=household&date={d_2.isoformat()}").json()
        bd_d120 = c.get(f"/api/v1/net-worth/breakdown?scope=household&date={d_120.isoformat()}").json()
        hist = c.get("/api/v1/net-worth/history?scope=household&range=1Y").json()
        ts = c.get("/api/v1/net-worth/timeseries?scope=household&range=1Y").json()

        assert summ["net_worth_minor"] == 180_000_000
        assert rt["net_worth_minor"] == 180_000_000

        # /breakdown uses guarded today balance matching /summary and /realtime (delta == 0)
        assert bd_d2["net_worth_minor"] == 180_000_000
        brok_bd = next(a for a in bd_d2["accounts"] if a["account_id"] == brok_id)
        assert brok_bd["balance_minor"] == 80_000_000
        assert brok_bd["today_balance_minor"] == 80_000_000
        assert brok_bd["delta_vs_today_minor"] == 0

        # 120d <20% partial snapshot stripped across /history, /timeseries, and /breakdown
        for pt in hist["points"]:
            assert pt["net_worth_minor"] == 180_000_000, f"/history dipped at {pt}"
        for pt in ts["points"]:
            assert pt["net_worth_minor"] == 180_000_000, f"/timeseries dipped at {pt}"

        assert bd_d120["net_worth_minor"] == 180_000_000
        rsu_bd = next(a for a in bd_d120["accounts"] if a["account_id"] == rsu_id)
        assert rsu_bd["balance_minor"] == 100_000_000
        assert rsu_bd["today_balance_minor"] == 100_000_000
