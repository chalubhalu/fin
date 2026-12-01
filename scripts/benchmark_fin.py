#!/usr/bin/env python3
"""100% Synthetic End-to-End Backend Performance Benchmark Harness (SEC-01, v3.3.0)."""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.config import Settings  # noqa: E402
from app.db.models import (  # noqa: E402
    Account,
    BalanceSnapshot,
    Category,
    Holding,
    Security,
    Transaction,
    User,
)
from app.main import create_app  # noqa: E402


def _seed_synthetic_household(app, csrf: str, c: TestClient) -> None:
    specs = [
        ("chase", "Synthetic Checking", "depository", "checking", False, 4_500_000),
        ("chase", "Synthetic Savings", "depository", "savings", False, 8_000_000),
        ("schwab", "Synthetic Taxable Brokerage", "investment", "brokerage", False, 35_000_000),
        ("fidelity", "Synthetic 401(k)", "retirement", "401k", False, 42_000_000),
        ("fidelity", "Synthetic Roth IRA", "retirement", "ira", False, 12_000_000),
        ("vanguard", "Synthetic Joint Brokerage", "investment", "brokerage", False, 18_000_000),
        ("fidelity", "Synthetic HSA", "investment", "hsa", False, 2_400_000),
        ("my529", "Synthetic 529 Plan", "investment", "529", False, 3_600_000),
        ("chase", "Synthetic Sapphire Card", "credit", "credit_card", True, 350_000),
        ("amex", "Synthetic Gold Card", "credit", "credit_card", True, 180_000),
        ("chase", "Synthetic Home Mortgage", "loan", "mortgage", True, 45_000_000),
        ("chase", "Synthetic Auto Loan", "loan", "auto", True, 1_800_000),
    ]
    acc_ids: list[str] = []
    for inst, name, cls, sub, is_liab, bal in specs:
        res = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": inst,
                "name": name,
                "account_class": cls,
                "account_subtype": sub,
                "is_liability": is_liab,
                "current_balance_minor": bal,
                "visibility": "household",
            },
        )
        acc_ids.append(res.json()["id"])

    today = date.today()
    with Session(app.state.vault_runtime.engine) as db:
        user = db.scalar(select(User).where(User.email == "bench@example.com"))
        assert user is not None
        cat = db.scalar(select(Category).where(Category.household_id == user.household_id, Category.group_type == "expense"))
        cat_id = cat.id if cat else None

        # 365 days of snapshots across 12 accounts (4,380 snapshot rows)
        snaps: list[BalanceSnapshot] = []
        for idx, aid in enumerate(acc_ids):
            base_bal = specs[idx][5]
            for d_off in range(1, 366):
                snaps.append(
                    BalanceSnapshot(
                        account_id=aid,
                        snapshot_date=today - timedelta(days=d_off),
                        balance_minor=base_bal,
                        source="manual",
                    )
                )
        db.add_all(snaps)

        # 500 transactions
        txs: list[Transaction] = []
        for i in range(500):
            aid = acc_ids[i % 2]
            txs.append(
                Transaction(
                    household_id=user.household_id,
                    account_id=aid,
                    idempotency_fingerprint=f"fp-bench-{i}",
                    posted_date=today - timedelta(days=i % 90),
                    amount_minor=-((i % 25 + 1) * 1_250),
                    merchant_raw=f"SYNTHETIC MERCHANT {i % 20}",
                    merchant_normalized=f"Synthetic Merchant {i % 20}",
                    description_raw=f"SYNTHETIC PURCHASE #{i}",
                    category_id=cat_id,
                    status="posted",
                )
            )
        db.add_all(txs)

        # 15 equity holdings across investment accounts
        tickers = ["VTI", "VXUS", "BND", "QQQ", "SCHD", "VEA", "VWO", "VOO", "AGG", "TIP", "VNQ", "VB", "VO", "VTV", "VUG"]
        secs: list[Security] = []
        for sym in tickers:
            s = Security(symbol=sym, name=f"Synthetic ETF {sym}", asset_class="us_equity")
            db.add(s)
            secs.append(s)
        db.flush()
        for idx, s in enumerate(secs):
            aid = acc_ids[2 + (idx % 4)]
            db.add(
                Holding(
                    account_id=aid,
                    security_id=s.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=2_500_000,
                    cost_basis_minor=2_100_000,
                    quote_source="manual",
                )
            )
        db.commit()

    # Upload synthetic 2025 tax packet
    tax_txt = (
        "Form 1040 U.S. Individual Income Tax Return 2025\n"
        "1z Wages, salaries, tips .... 320,000\n"
        "11 Adjusted gross income .... 335,000\n"
        "15 Taxable income .... 305,000\n"
        "24 Total tax .... 62,400\n"
        "25d Federal income tax withheld .... 65,000\n"
        "\f"
        "2025 Form 540 California Resident Income Tax Return\n"
        "17 CA adjusted gross income .... 335,000\n"
        "19 Taxable income .... 324,000\n"
        "64 Total tax .... 24,500\n"
        "71 CA income tax withheld .... 25,200\n"
    ).encode("utf-8")
    c.post(
        "/api/v1/documents/upload",
        headers={"X-CSRF-Token": csrf},
        data={"category": "tax_returns", "title": "2025 Synthetic Tax Return", "document_date": "2026-04-10"},
        files={"file": ("2025_tax_return.txt", tax_txt, "text/plain")},
    )


def run_benchmark() -> dict:
    with tempfile.TemporaryDirectory(prefix="fin_bench_") as tmp:
        app = create_app(Settings(data_dir=Path(tmp) / "vault", secure_cookies=False))
        with TestClient(app, base_url="http://127.0.0.1:8420") as c:
            init_res = c.post(
                "/api/v1/vault/init",
                json={
                    "household_name": "Bench Household",
                    "display_name": "Bench",
                    "email": "bench@example.com",
                    "passphrase": "passphrase123456",
                },
            )
            assert init_res.status_code in (200, 201), init_res.text
            csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
            _seed_synthetic_household(app, csrf, c)

            # Cold unlock + initial boot
            c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf})
            t0 = time.perf_counter()
            un = c.post(
                "/api/v1/vault/unlock",
                json={"email": "bench@example.com", "passphrase": "passphrase123456"},
            )
            assert un.status_code == 200
            c.get("/api/v1/auth/me")
            c.get("/api/v1/net-worth/summary")
            unlock_boot_ms = round((time.perf_counter() - t0) * 1000, 2)

            month_str = date.today().strftime("%Y-%m")
            endpoints = [
                ("net_worth_summary", "/api/v1/net-worth/summary", {}),
                ("net_worth_realtime", "/api/v1/net-worth/summary", {"realtime": "true"}),
                ("net_worth_history_1d", "/api/v1/net-worth/history", {"range": "1D"}),
                ("net_worth_history_1y", "/api/v1/net-worth/history", {"range": "1Y"}),
                ("accounts", "/api/v1/accounts", {}),
                ("portfolio_summary", "/api/v1/portfolio/summary", {}),
                ("portfolio_analytics", "/api/v1/portfolio/analytics", {}),
                ("transactions", "/api/v1/transactions", {"limit": 50}),
                ("cashflow_summary", "/api/v1/cashflow/summary", {"month": month_str}),
                ("tax_estimate_2025", "/api/v1/tax/estimate", {"tax_year": 2025}),
                ("documents_list", "/api/v1/documents", {}),
                ("projections_forecast", "/api/v1/projections/forecast", {}),
                ("projections_monte_carlo", "/api/v1/projections/monte-carlo", {}),
                ("projections_assumptions", "/api/v1/projections/assumptions", {}),
                ("projections_milestones", "/api/v1/projections/milestones", {}),
                ("checklist", "/api/v1/checklist", {}),
                ("finance_audit", "/api/v1/system/finance-audit", {}),
            ]

            timings: dict[str, dict[str, float]] = {}
            for name, path, params in endpoints:
                t1 = time.perf_counter()
                r1 = c.get(path, params=params)
                cold_ms = round((time.perf_counter() - t1) * 1000, 2)
                assert r1.status_code == 200, f"{path} failed: {r1.status_code}"

                t2 = time.perf_counter()
                r2 = c.get(path, params=params)
                warm_ms = round((time.perf_counter() - t2) * 1000, 2)
                assert r2.status_code == 200
                timings[name] = {"cold_ms": cold_ms, "warm_ms": warm_ms}

            return {"unlock_and_boot_ms": unlock_boot_ms, "endpoints": timings}


LATENCY_SLOS_MS: dict[str, tuple[float, float]] = {
    "unlock_and_boot": (2500.0, 2500.0),
    "net_worth_summary": (150.0, 25.0),
    "net_worth_realtime": (250.0, 40.0),
    "net_worth_history_1d": (150.0, 25.0),
    "net_worth_history_1y": (350.0, 60.0),
    "accounts": (100.0, 30.0),
    "portfolio_summary": (150.0, 30.0),
    "portfolio_analytics": (250.0, 40.0),
    "transactions": (100.0, 30.0),
    "cashflow_summary": (250.0, 25.0),
    "tax_estimate_2025": (200.0, 50.0),
    "documents_list": (100.0, 30.0),
    "projections_forecast": (300.0, 25.0),
    "projections_monte_carlo": (500.0, 25.0),
    "projections_assumptions": (100.0, 30.0),
    "projections_milestones": (100.0, 30.0),
    "checklist": (200.0, 50.0),
    "finance_audit": (400.0, 350.0),
}


def check_slos(result: dict) -> list[str]:
    violations: list[str] = []
    boot_limit = LATENCY_SLOS_MS["unlock_and_boot"][0]
    if result["unlock_and_boot_ms"] > boot_limit:
        violations.append(f"unlock_and_boot: {result['unlock_and_boot_ms']}ms > {boot_limit}ms")
    for name, (cold_limit, warm_limit) in LATENCY_SLOS_MS.items():
        if name == "unlock_and_boot":
            continue
        metrics = result["endpoints"].get(name)
        if not metrics:
            violations.append(f"{name}: missing from benchmark output")
            continue
        if metrics["cold_ms"] > cold_limit:
            violations.append(f"{name} cold: {metrics['cold_ms']}ms > {cold_limit}ms")
        if metrics["warm_ms"] > warm_limit:
            violations.append(f"{name} warm: {metrics['warm_ms']}ms > {warm_limit}ms")
    return violations


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Fin synthetic backend benchmark.")
    parser.add_argument("--json", action="store_true", help="Emit JSON output.")
    parser.add_argument("--check-slos", action="store_true", help="Fail if any view exceeds LATENCY_SLOS_MS.")
    args = parser.parse_args()
    result = run_benchmark()
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Unlock + Boot: {result['unlock_and_boot_ms']} ms")
        for k, v in result["endpoints"].items():
            print(f"  {k:24s} cold={v['cold_ms']:7.2f} ms  warm={v['warm_ms']:7.2f} ms")
    if args.check_slos:
        violations = check_slos(result)
        if violations:
            print("SLO VIOLATIONS:\n" + "\n".join(f"  - {v}" for v in violations), file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
