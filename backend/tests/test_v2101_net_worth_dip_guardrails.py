"""v2.10.1 tests: Historical Net Worth dip guardrails, source priority, liability interpolation, Plaid tagging & self-heal."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import text

from app.config import Settings
from app.db.migrate import purge_anomalous_historical_snapshots
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_text_pdf(lines: list[str]) -> bytes:
    y = 740
    ops = ["BT", "/F1 10 Tf"]
    for ln in lines:
        esc = ln.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        ops.append(f"1 0 0 1 50 {y} Tm ({esc}) Tj")
        y -= 16
    ops.append("ET")
    stream_bytes = "\n".join(ops).encode("latin-1")

    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(out)


def test_zero_statement_vdip_vspike_liability_cliff_and_cross_endpoint_consistency(tmp_path: Path) -> None:
    today = date.today()
    d_30 = (today - timedelta(days=30)).isoformat()
    d_29 = (today - timedelta(days=29)).isoformat()
    d_28 = (today - timedelta(days=28)).isoformat()
    d_25 = (today - timedelta(days=25)).isoformat()
    d_20 = (today - timedelta(days=20)).isoformat()

    settings = Settings(data_dir=tmp_path / "v2101_dips", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Investment account ($300k): valid snapshots on d_30 ($300k) and d_28 ($302k),
        #    PLUS a $0 PortfolioStatement on d_29 AND a $500 V-dip market_backfill on d_29 AND a $900k V-spike on d_25!
        inv = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Charles Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 30_500_000,
            },
        ).json()

        # 2. Credit card ($2k debt): payment marked internal transfer + snapshot on d_29
        cc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 200_000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            hh_id = conn.execute(text("SELECT id FROM households LIMIT 1")).scalar_one()
            # Investment snapshots: d_30 ($300k plaid), d_29 ($500 market_backfill V-dip!), d_28 ($302k plaid), d_25 ($900k statement V-spike!)
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('s1', :inv, :d30, 30000000, 'plaid', '2026-01-01T00:00:00Z'),"
                    "('s2', :inv, :d29, 50000, 'market_backfill', '2026-01-01T00:00:00Z'),"
                    "('s3', :inv, :d28, 30200000, 'plaid', '2026-01-01T00:00:00Z'),"
                    "('s4', :inv, :d25, 90000000, 'statement', '2026-01-01T00:00:00Z'),"
                    "('s5', :cc, :d29, 200000, 'plaid', '2026-01-01T00:00:00Z')"
                ),
                {"inv": inv["id"], "cc": cc["id"], "d30": d_30, "d29": d_29, "d28": d_28, "d25": d_25},
            )
            # Zero-value PortfolioStatement on d_29
            conn.execute(
                text(
                    "INSERT INTO portfolio_statements (id, household_id, account_id, period_start, period_end, "
                    "beginning_value_minor, ending_value_minor, net_contributions_minor, dividends_minor, organic_growth_minor, growth_bps, source_type, created_at) "
                    "VALUES ('ps1', :hh, :inv, :d30, :d29, 0, 0, 0, 0, 0, 0, 'plaid', '2026-01-01T00:00:00Z')"
                ),
                {"hh": hh_id, "inv": inv["id"], "d30": d_30, "d29": d_29},
            )
            # Credit card charge on d_20 ($500) -> without liability snapshot fix, reverse-walk collapses liability to $0 on d_28!
            conn.execute(
                text(
                    "INSERT INTO transactions (id, household_id, account_id, external_tx_id, idempotency_fingerprint, "
                    "posted_date, amount_minor, currency, status, merchant_raw, merchant_normalized, description_raw, "
                    "is_internal_transfer, is_excluded_from_cashflow, is_quarantined, is_reviewed, notes, created_at) "
                    "VALUES ('tcc1', :hh, :cc, NULL, 'fp-tcc1', :d20, -50000, 'USD', 'posted', 'Dining', 'Dining', 'Dining', 0, 0, 0, 0, '', '2026-01-01T00:00:00Z')"
                ),
                {"hh": hh_id, "cc": cc["id"], "d20": d_20},
            )

        # Check all 3 endpoints on d_29 and d_25 (both without and with wealth_start_date)
        ts = c.get("/api/v1/net-worth/timeseries?range=3M").json()["points"]
        hist_no_ws = c.get("/api/v1/net-worth/history?range=3M").json()
        bd_29 = c.get(f"/api/v1/net-worth/breakdown?date={d_29}").json()
        bd_25 = c.get(f"/api/v1/net-worth/breakdown?date={d_25}").json()

        ts_29 = next(p for p in ts if p["date"] == d_29)
        ts_28 = next(p for p in ts if p["date"] == d_28)
        ts_25 = next(p for p in ts if p["date"] == d_25)
        hist_29 = next(p for p in hist_no_ws["points"] if p["date"] == d_29)

        # Zero dip on d_29 (interpolated between $300k and $302k = $301k, minus $2k CC = $299k)
        assert ts_29["net_worth_minor"] == 29_900_000
        assert hist_29["net_worth_minor"] == 29_900_000
        assert bd_29["net_worth_minor"] == 29_900_000
        assert any(a["date"] == d_29 and a["balance_minor"] == 50_000 for a in bd_29["excluded_anomalies"])

        # Liability did NOT collapse to $0 on d_28
        assert ts_28["liabilities_minor"] == 200_000

        # V-spike ($900k) rejected on d_25
        assert ts_25["net_worth_minor"] < 40_000_000
        assert bd_25["net_worth_minor"] == ts_25["net_worth_minor"]
        assert any(a["date"] == d_25 and a["balance_minor"] == 90_000_000 for a in bd_25["excluded_anomalies"])

        # Also test with wealth_start_date set: cross-endpoint consistency on d_29
        c.put(
            "/api/v1/projections/settings",
            headers={"X-CSRF-Token": csrf},
            json={"wealth_start_date": (today - timedelta(days=90)).isoformat(), "starting_net_worth_minor": 25_000_000},
        )
        hist_ws = c.get("/api/v1/net-worth/history?range=3M").json()
        hist_ws_29 = next(p for p in hist_ws["points"] if p["date"] == d_29)
        bd_ws_29 = c.get(f"/api/v1/net-worth/breakdown?date={d_29}").json()
        assert hist_ws_29["net_worth_minor"] == 29_900_000
        assert bd_ws_29["net_worth_minor"] == 29_900_000


def test_pdf_total_interest_not_saved_as_snapshot_and_plaid_source_plus_attribution(tmp_path: Path) -> None:
    today = date.today()
    d_5 = (today - timedelta(days=5)).isoformat()

    class PlaidTagTransport:
        def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
            if path == "/item/public_token/exchange":
                return {"access_token": "access-plaid-tag", "item_id": "item-plaid-tag"}
            if path == "/accounts/get":
                return {
                    "accounts": [
                        {
                            "account_id": "chk_plaid_1",
                            "name": "SFCU Checking",
                            "mask": "5555",
                            "type": "depository",
                            "subtype": "checking",
                            "balances": {"current": 25000.00, "iso_currency_code": "USD"},
                        }
                    ]
                }
            if path == "/transactions/sync":
                return {
                    "added": [
                        {
                            "transaction_id": "tx_pay_1",
                            "account_id": "chk_plaid_1",
                            "date": d_5,
                            "name": "GUSTO PAYROLL",
                            "amount": -5000.00,
                            "pending": False,
                        }
                    ],
                    "modified": [],
                    "removed": [],
                    "next_cursor": "cur-1",
                    "has_more": False,
                }
            return {}

    settings = Settings(data_dir=tmp_path / "v2101_plaid_pdf", deployment_mode="local")
    app = create_app(settings)
    app.state.plaid_transport = PlaidTagTransport()

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        c.put(
            "/api/v1/plaid/config",
            headers={"X-CSRF-Token": csrf},
            json={"client_id": "synthetic_client_12345", "secret": "synthetic_secret_99999", "env": "sandbox"},
        )
        ex = c.post(
            "/api/v1/plaid/exchange",
            headers={"X-CSRF-Token": csrf},
            json={"public_token": "pub-sfcu", "institution_name": "Stanford FCU", "institution_id": "sfcu"},
        ).json()
        conn_id = ex["connection"]["id"]
        fin = c.post(
            f"/api/v1/plaid/connections/{conn_id}/finalize",
            headers={"X-CSRF-Token": csrf},
            json={"mappings": [{"plaid_account_id": "chk_plaid_1", "action": "create_new", "visibility": "household"}]},
        )
        assert fin.status_code == 200, fin.text
        acc_id = c.get("/api/v1/accounts").json()["accounts"][0]["id"]

        # Verify Plaid sync tagged BalanceSnapshot.source == "plaid"
        snaps = c.get(f"/api/v1/accounts/{acc_id}/snapshots").json()["snapshots"]
        assert snaps[-1]["source"] == "plaid"
        assert snaps[-1]["balance_minor"] == 2_500_000

        # Upload a bank statement PDF on today's date with Total Interest $4.12 AND Ending Balance $19,999.00:
        # 1) Total Interest ($4.12) must NOT be written as BalanceSnapshot
        # 2) Existing Plaid snapshot on today must NOT be overwritten by statement!
        pdf_bytes = _build_text_pdf(
            [
                "Stanford FCU Checking Statement",
                f"{today.strftime('%m/%d/%Y')} Total Interest $4.12",
                f"{today.strftime('%m/%d/%Y')} Ending Balance $19,999.00",
            ]
        )
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("sfcu_stmt.pdf", pdf_bytes, "application/pdf")},
            data={
                "category": "bank_credit_statements",
                "title": "SFCU Statement",
                "document_date": today.isoformat(),
                "account_id": acc_id,
            },
        )
        assert up.status_code == 201, up.text

        snaps_after = c.get(f"/api/v1/accounts/{acc_id}/snapshots").json()["snapshots"]
        assert len(snaps_after) == 1
        assert snaps_after[0]["source"] == "plaid"
        assert snaps_after[0]["balance_minor"] == 2_500_000

        # Verify compute_net_worth_history attribution invariant
        hist = c.get("/api/v1/net-worth/history?range=1M").json()
        assert hist["plaid_snapshot_days"] >= 1
        assert hist["net_inflows_minor"] + hist["organic_growth_minor"] == hist["period_change_minor"]


def test_purge_anomalous_historical_snapshots_preserves_manual_and_plaid(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v2101_purge_snaps", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")
        acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Charles Schwab",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 30_000_000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            hh_id = conn.execute(text("SELECT id FROM households LIMIT 1")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('bad-bf', :aid, '2026-10-30', 0, 'market_backfill', '2026-10-30T00:00:00Z'),"
                    "('bad-st', :aid, '2026-10-31', 0, 'statement', '2026-10-31T00:00:00Z'),"
                    "('bad-mn', :aid, '2026-11-01', 0, 'manual', '2026-11-01T00:00:00Z'),"
                    "('keep-mv', :aid, '2026-11-02', 0, 'manual_verified', '2026-11-02T00:00:00Z')"
                ),
                {"aid": acc["id"]},
            )
            conn.execute(
                text(
                    "INSERT INTO portfolio_statements (id, household_id, account_id, period_start, period_end, "
                    "beginning_value_minor, ending_value_minor, net_contributions_minor, dividends_minor, organic_growth_minor, growth_bps, source_type, created_at) "
                    "VALUES ('bad-ps', :hh, :aid, '2026-10-01', '2026-10-31', 0, 0, 0, 0, 0, 0, 'plaid', '2026-10-31T00:00:00Z')"
                ),
                {"hh": hh_id, "aid": acc["id"]},
            )
            purged = purge_anomalous_historical_snapshots(conn)
            assert purged == 4

        snaps = c.get(f"/api/v1/accounts/{acc['id']}/snapshots").json()["snapshots"]
        sources = {s["source"] for s in snaps}
        assert sources == {"manual", "manual_verified"}
        assert all(s["balance_minor"] > 0 or s["source"] == "manual_verified" for s in snaps)


def test_v2102_blind_spots_manual_default_earliest_snap_liability_spike_and_series_breaker(tmp_path: Path) -> None:
    today = date.today()
    d_30 = (today - timedelta(days=30)).isoformat()
    d_29 = (today - timedelta(days=29)).isoformat()
    d_28 = (today - timedelta(days=28)).isoformat()
    d_25 = (today - timedelta(days=25)).isoformat()
    d_24 = (today - timedelta(days=24)).isoformat()
    d_23 = (today - timedelta(days=23)).isoformat()

    settings = Settings(data_dir=tmp_path / "v2102_blind_spots", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Account 1: $2.24M asset with pre-v2.10.1 $0 source="manual" snapshot on d_29
        a1 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "schwab",
                "name": "Schwab Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 224_000_000,
            },
        ).json()

        # Account 2: $2.245M asset whose EARLIEST snapshot (prev_val is None) is $5k (500_000) source="manual" within 35 days of today
        a2 = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401k",
                "account_class": "retirement",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 224_500_000,
            },
        ).json()

        # Account 3: $5k credit card with a $2.24M liability V-spike on d_29 (source="manual")
        cc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Sapphire",
                "account_class": "credit",
                "account_subtype": "credit_card",
                "is_liability": True,
                "current_balance_minor": 500_000,
            },
        ).json()

        engine = app.state.vault_runtime.engine
        assert engine is not None
        with engine.begin() as conn:
            hh_id = conn.execute(text("SELECT id FROM households LIMIT 1")).scalar_one()
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('bs-a1-30', :a1, :d30, 224000000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-a1-29', :a1, :d29, 0, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-a1-28', :a1, :d28, 224000000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-a2-29', :a2, :d29, 500000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-cc-30', :cc, :d30, 500000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-cc-29', :cc, :d29, 224000000, 'manual', '2026-01-01T00:00:00Z'),"
                    "('bs-cc-28', :cc, :d28, 500000, 'manual', '2026-01-01T00:00:00Z')"
                ),
                {"a1": a1["id"], "a2": a2["id"], "cc": cc["id"], "d30": d_30, "d29": d_29, "d28": d_28},
            )
            # Also insert a bad HouseholdWealthSnapshot on d_24 ($2.24M below d_25 and d_23) to test series-level circuit breaker
            conn.execute(
                text(
                    "INSERT INTO household_wealth_snapshots (id, household_id, snapshot_date, assets_minor, liabilities_minor, net_worth_minor, note, created_at) VALUES "
                    "('hws-25', :hh, :d25, 448500000, 500000, 448000000, 'ok', '2026-01-01T00:00:00Z'),"
                    "('hws-24', :hh, :d24, 224500000, 500000, 224000000, 'bad dip', '2026-01-01T00:00:00Z'),"
                    "('hws-23', :hh, :d23, 448500000, 500000, 448000000, 'ok', '2026-01-01T00:00:00Z')"
                ),
                {"hh": hh_id, "d25": d_25, "d24": d_24, "d23": d_23},
            )

        ts = c.get("/api/v1/net-worth/timeseries?range=3M").json()["points"]
        hist = c.get("/api/v1/net-worth/history?range=3M").json()["points"]
        bd_29 = c.get(f"/api/v1/net-worth/breakdown?date={d_29}").json()

        ts_29 = next(p for p in ts if p["date"] == d_29)
        hist_29 = next(p for p in hist if p["date"] == d_29)
        ts_24 = next(p for p in ts if p["date"] == d_24)
        hist_24 = next(p for p in hist if p["date"] == d_24)

        # 1, 2, 3: Zero dip on d_29 across all 3 endpoints (~$4.48M)
        assert ts_29["net_worth_minor"] == 448_000_000
        assert hist_29["net_worth_minor"] == 448_000_000
        assert bd_29["net_worth_minor"] == 448_000_000

        # 4: Series-level circuit breaker smoothed the bad d_24 HouseholdWealthSnapshot
        assert ts_24["net_worth_minor"] == 448_000_000
        assert hist_24["net_worth_minor"] == 448_000_000

        # 5: purge_anomalous_historical_snapshots deletes pre-v2.10.1 source="manual" $0 historical rows while preserving manual_verified
        with engine.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO balance_snapshots (id, account_id, snapshot_date, balance_minor, source, created_at) VALUES "
                    "('mv-0', :a1, :d25, 0, 'manual_verified', '2026-01-01T00:00:00Z')"
                ),
                {"a1": a1["id"], "d25": d_25},
            )
            purged = purge_anomalous_historical_snapshots(conn)
            assert purged >= 1
            remaining_sources = {
                r[0]
                for r in conn.execute(
                    text("SELECT source FROM balance_snapshots WHERE account_id = :a1 AND balance_minor = 0"),
                    {"a1": a1["id"]},
                ).fetchall()
            }
            assert remaining_sources == {"manual_verified"}
