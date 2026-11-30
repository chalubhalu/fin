"""v2.23.1 tests: my529 quarterly statement holdings, SecurityQuote duplicate-key fix & backward cliff filter."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Account, BalanceSnapshot, Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.market_data import refresh_portfolio_quotes
from app.services.portfolio_math import (
    compute_net_worth_date_breakdown,
    compute_net_worth_history,
    compute_net_worth_timeseries,
)
from tests.conftest import init_and_get_csrf


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF with Helvetica text lines readable by pdfplumber."""
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            text_ops.append(f"({escaped}) Tj")
        else:
            text_ops.append(f"T* ({escaped}) Tj")
    text_ops.append("ET")
    stream_bytes = "\n".join(text_ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)

    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(
        f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(pdf)


def test_refresh_portfolio_quotes_multi_account_same_security_no_integrity_error(tmp_path: Path) -> None:
    """Two accounts holding the same Security (VTI) refresh quotes without UNIQUE constraint IntegrityError."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        acc1_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage One",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        acc2_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Synthetic Retirement Two",
                "account_class": "investment",
                "account_subtype": "ira",
                "is_liability": False,
                "current_balance_minor": 20_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equity")
            db.add(sec)
            db.flush()
            db.add(
                Holding(
                    account_id=acc1_id,
                    security_id=sec.id,
                    quantity_decimal="100.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=2_500_000,
                    quote_source="manual",
                )
            )
            db.add(
                Holding(
                    account_id=acc2_id,
                    security_id=sec.id,
                    quantity_decimal="200.0000",
                    unit_price_decimal="250.0000",
                    market_value_minor=5_000_000,
                    quote_source="manual",
                )
            )
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")

            res = refresh_portfolio_quotes(
                db,
                vctx,
                quote_fetcher=lambda syms: {"VTI": ("260.0000", "synthetic_feed", "250.0000")},
            )
            assert res["updated_count"] == 2
            assert res["stale_count"] == 0


def test_backward_cliff_filter_strips_consecutive_partial_snapshots(tmp_path: Path) -> None:
    """Consecutive partial snapshots (12.1M vs 74.5M today) within 45 days are excluded across history/timeseries/breakdown."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        ret_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Synthetic 401k",
                "account_class": "investment",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 74_500_000,
                "visibility": "household",
            },
        ).json()["id"]

        today = date.today()
        d_10 = today - timedelta(days=10)
        d_1 = today - timedelta(days=1)

        with Session(app.state.vault_runtime.engine) as db:
            db.add(BalanceSnapshot(account_id=ret_id, snapshot_date=d_10, balance_minor=12_100_000, source="plaid"))
            db.add(BalanceSnapshot(account_id=ret_id, snapshot_date=d_1, balance_minor=12_100_000, source="plaid"))
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")

            hist = compute_net_worth_history(db, vctx, "household", "3M")
            hist_pts = hist.get("points") or hist.get("series") or []
            assert hist_pts
            for pt in hist_pts:
                assert pt["net_worth_minor"] >= 74_500_000, f"History dipped at {pt}"

            ts = compute_net_worth_timeseries(db, vctx, "household", "1M")
            ts_pts = ts.get("points") or ts.get("series") or []
            assert ts_pts
            for pt in ts_pts:
                assert pt["net_worth_minor"] >= 74_500_000, f"Timeseries dipped at {pt}"

            bd = compute_net_worth_date_breakdown(db, vctx, "household", d_1)
            assert bd["net_worth_minor"] >= 74_500_000
            ret_rows = [a for a in bd["accounts"] if a["account_id"] == ret_id]
            assert len(ret_rows) == 1
            assert ret_rows[0]["balance_minor"] == 74_500_000


def test_my529_quarterly_statement_granular_and_fallback_holdings(tmp_path: Path) -> None:
    """my529 quarterly PDFs populate Portfolio Holdings (both granular ticker-less options and ending-balance fallback)."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        acc_granular = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 Kid One",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        granular_pdf = _build_minimal_pdf(
            [
                "my529 Utah Educational Savings Plan",
                "Account: my529 Kid One",
                "Quarterly Statement - Period Ending: 2026-09-30",
                "Ending Account Value: $45,000.00",
                "Vanguard Total Stock Market 500.000 $60.00 $30,000.00",
                "Vanguard Total International 300.000 $50.00 $15,000.00",
                "Account Total $45,000.00",
            ]
        )
        up1 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("my529_q3_granular.pdf", granular_pdf, "application/pdf")},
            data={
                "category": "portfolio_statements",
                "title": "my529 Q3 Granular",
                "document_date": "2026-09-30",
                "linked_account_id": acc_granular,
            },
        )
        assert up1.status_code in (200, 201), up1.text

        acc_fallback = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 Kid Two",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        fallback_pdf = _build_minimal_pdf(
            [
                "my529 Utah Educational Savings Plan",
                "Account: my529 Kid Two",
                "Enrollment Date 2042",
                "Period Ending: 2026-09-30",
                "Quarter Ending Value: $18,250.00",
            ]
        )
        up2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("my529_q3_fallback.pdf", fallback_pdf, "application/pdf")},
            data={
                "category": "portfolio_statements",
                "title": "my529 Q3 Fallback",
                "document_date": "2026-09-30",
                "linked_account_id": acc_fallback,
            },
        )
        assert up2.status_code in (200, 201), up2.text

        with Session(app.state.vault_runtime.engine) as db:
            h1 = db.execute(
                select(Holding, Security)
                .join(Security, Holding.security_id == Security.id)
                .where(Holding.account_id == acc_granular)
            ).all()
            syms1 = {s.symbol: h.market_value_minor for h, s in h1}
            assert syms1 == {"VTI": 3_000_000, "VXUS": 1_500_000}

            a1 = db.get(Account, acc_granular)
            assert a1 is not None and a1.current_balance_minor == 4_500_000

            h2 = db.execute(
                select(Holding, Security)
                .join(Security, Holding.security_id == Security.id)
                .where(Holding.account_id == acc_fallback)
            ).all()
            assert len(h2) == 1
            assert h2[0][1].symbol == "MY529-ED2042"
            assert h2[0][0].market_value_minor == 1_825_000

            a2 = db.get(Account, acc_fallback)
            assert a2 is not None and a2.current_balance_minor == 1_825_000


def test_guarded_today_in_breakdown_and_365d_partial_account_cliff_filter(tmp_path: Path) -> None:
    """Breakdown uses guarded today balance (delta==0 on $800k->$5 crash) and 365d filter strips <20% partial snapshots."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Synthetic Brokerage Crash",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 80_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        rsu_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "morgan_stanley",
                "name": "Synthetic RSU Plan",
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
            # 1) Brokerage has healthy snapshot at d-2 ($800k) and crashed live balance ($5)
            db.add(BalanceSnapshot(account_id=brok_id, snapshot_date=d_2, balance_minor=80_000_000, source="plaid"))
            brok_acc = db.get(Account, brok_id)
            assert brok_acc is not None
            brok_acc.current_balance_minor = 500  # $5 crash

            # 2) RSU account ($1M today) has a 120-day-old partial snapshot ($40k = 4%)
            db.add(BalanceSnapshot(account_id=rsu_id, snapshot_date=d_120, balance_minor=4_000_000, source="plaid"))
            db.commit()

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")

            bd_d2 = compute_net_worth_date_breakdown(db, vctx, "household", d_2)
            brok_row = next(a for a in bd_d2["accounts"] if a["account_id"] == brok_id)
            assert brok_row["balance_minor"] == 80_000_000
            assert brok_row["today_balance_minor"] == 80_000_000
            assert brok_row["delta_vs_today_minor"] == 0

            hist = compute_net_worth_history(db, vctx, "household", "1Y")
            for pt in hist.get("points") or hist.get("series") or []:
                assert pt["net_worth_minor"] >= 180_000_000, f"History dipped at {pt}"

            ts = compute_net_worth_timeseries(db, vctx, "household", "1Y")
            for pt in ts.get("points") or ts.get("series") or []:
                assert pt["net_worth_minor"] >= 180_000_000, f"Timeseries dipped at {pt}"

            bd_d120 = compute_net_worth_date_breakdown(db, vctx, "household", d_120)
            rsu_row = next(a for a in bd_d120["accounts"] if a["account_id"] == rsu_id)
            assert rsu_row["balance_minor"] == 100_000_000
