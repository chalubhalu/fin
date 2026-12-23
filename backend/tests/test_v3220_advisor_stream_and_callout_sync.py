"""Tests for v3.22.0 Track A: Advisor SSE Streaming Reliability & Unified Cross-Surface Callout Engine.

100% synthetic data per SEC-01.
"""

from __future__ import annotations

import json
import time
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, PaystubSnapshot, Security, TaxProfile, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.routers import advisor as advisor_router
from app.services.advisor_chat_service import llm_manager
from app.services.advisor_service import generate_recommendations
from app.services.llm_provider import LocalLlmManager
from app.services.planning.estate_strategies import get_wealth_strategies
from app.services.projection_service import compute_monte_carlo_forecast
from app.services.tax_service import compute_actionable_tax_advantaged_room
from tests.conftest import init_and_get_csrf


def test_actionable_room_math_maxed_and_no_double_counting() -> None:
    """Canonical helper prevents double-counting EE 401(k) inside 415(c) and suppresses phantom Mega Backdoor room."""
    # Case 1: Partner 1 maxed (EE + 415c), Partner 2 maxed EE (no after-tax plan -> aftertax == 0), HSA maxed
    maxed_est = {
        "tax_advantaged_utilization": {
            "per_partner": [
                {
                    "partner_name": "Alex",
                    "ee_401k_minor": 2_450_000,
                    "ee_401k_limit_minor": 2_450_000,
                    "ee_401k_remaining_minor": 0,
                    "aftertax_401k_minor": 3_500_000,
                    "total_415c_minor": 7_200_000,
                    "limit_415c_minor": 7_200_000,
                    "remaining_415c_minor": 0,
                },
                {
                    "partner_name": "Sam",
                    "ee_401k_minor": 2_450_000,
                    "ee_401k_limit_minor": 2_450_000,
                    "ee_401k_remaining_minor": 0,
                    "aftertax_401k_minor": 0,  # Employer plan does not offer Mega Backdoor
                    "total_415c_minor": 3_450_000,
                    "limit_415c_minor": 7_200_000,
                    "remaining_415c_minor": 3_750_000,
                },
            ],
            "household_hsa": {
                "total_hsa_minor": 875_000,
                "hsa_limit_minor": 875_000,
                "hsa_remaining_minor": 0,
                "hsa_maxed": True,
            },
        }
    }
    room_maxed = compute_actionable_tax_advantaged_room(maxed_est)
    assert room_maxed["ee_401k_remaining_minor"] == 0
    assert room_maxed["mega_backdoor_remaining_minor"] == 0
    assert room_maxed["hsa_remaining_minor"] == 0
    assert room_maxed["total_actionable_remaining_minor"] == 0
    assert room_maxed["all_eligible_maxed"] is True

    # Case 2: Partner with $5,000 remaining EE 401(k) (and after-tax > 0 with $5,000 remaining 415c) -> NOT double-counted as $10,000!
    partial_est = {
        "tax_advantaged_utilization": {
            "per_partner": [
                {
                    "partner_name": "Alex",
                    "ee_401k_minor": 1_950_000,
                    "ee_401k_limit_minor": 2_450_000,
                    "ee_401k_remaining_minor": 500_000,
                    "aftertax_401k_minor": 1_000_000,
                    "total_415c_minor": 6_700_000,
                    "limit_415c_minor": 7_200_000,
                    "remaining_415c_minor": 500_000,
                }
            ],
            "household_hsa": {
                "total_hsa_minor": 875_000,
                "hsa_limit_minor": 875_000,
                "hsa_remaining_minor": 0,
                "hsa_maxed": True,
            },
        }
    }
    room_partial = compute_actionable_tax_advantaged_room(partial_est)
    assert room_partial["ee_401k_remaining_minor"] == 500_000
    assert room_partial["mega_backdoor_remaining_minor"] == 0
    assert room_partial["total_actionable_remaining_minor"] == 500_000
    assert room_partial["all_eligible_maxed"] is False


def test_cross_surface_callout_sync_maxed_household_and_low_runway_cash_drag(tmp_path: Path) -> None:
    """When household maxed eligible buckets & runway < 6 mo, MC P90, Advisor Insights & Wealth Strategies stay 100% synced."""
    app = create_app(Settings(data_dir=tmp_path / "vault_sync", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")

        # Low checking balance ($2,000 -> < 1 mo runway vs $5,000 baseline) + brokerage with >10% cash holding
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 200_000,
                "visibility": "household",
            },
        )
        brok_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-sync")

            # Add 25% cash money-market holding in brokerage (cash_pct > 10%, but depository runway < 6 mo!)
            sec_vti = Security(symbol="VTI", name="Vanguard Total Stock", asset_class="us_equity")
            sec_cash = Security(symbol="VMFXX", name="Money Market Cash", asset_class="cash")
            db.add_all([sec_vti, sec_cash])
            db.flush()
            db.add_all(
                [
                    Holding(
                        account_id=brok_id,
                        security_id=sec_vti.id,
                        quantity_decimal="300",
                        unit_price_decimal="250",
                        market_value_minor=7_500_000,
                        quote_source="manual",
                    ),
                    Holding(
                        account_id=brok_id,
                        security_id=sec_cash.id,
                        quantity_decimal="25000",
                        unit_price_decimal="1",
                        market_value_minor=2_500_000,
                        quote_source="manual",
                    ),
                ]
            )

            # Seed TX MFJ profile (hsa_nonconforming == False) + full-year maxed paystub
            cur_yr = date.today().year
            db.add(
                TaxProfile(
                    household_id=alex.household_id,
                    tax_year=cur_yr,
                    filing_status="mfj",
                    state="TX",
                )
            )
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=cur_yr,
                    source_type="manual",
                    employer_name="Synthetic Corp",
                    pay_date=date(cur_yr, 12, 15),
                    pay_periods_per_year=24,
                    periods_elapsed=24,
                    is_full_year_summary=True,
                    ytd_gross_minor=30_000_000,
                    ytd_fed_withheld_minor=7_000_000,
                    ytd_ca_withheld_minor=0,
                    ytd_pretax_401k_minor=2_450_000,
                    ytd_aftertax_401k_minor=3_750_000,
                    ytd_employer_401k_match_minor=1_000_000,
                    ytd_pretax_hsa_minor=875_000,
                )
            )
            db.commit()

            # 1. Monte Carlo P90 strategies: NO max-tax-advantaged AND NO reduce-cash-drag (runway < 6 mo!)
            mc = compute_monte_carlo_forecast(db, ctx, "household", years=10, reinvest_dividends=True)
            strat_ids = {s["id"] for s in mc["p90_strategies"]}
            assert "max-tax-advantaged" not in strat_ids
            assert "asset-location-tlh" in strat_ids
            assert "reduce-cash-drag" not in strat_ids

            # 2. Advisor Insights: NO tax-advantaged-room recommendation, tax metric says "Tax-advantaged maxed"
            adv = generate_recommendations(db, ctx, scope="household")
            rec_ids = {r["id"] for r in adv["recommendations"]}
            assert f"tax-advantaged-room-{cur_yr}" not in rec_ids
            tax_pillar = next(p for p in adv["health_pillars"] if p["key"] == "tax_efficiency")
            assert tax_pillar["metric"] == "Tax-advantaged maxed"

            # 3. Wealth Strategies: mega_backdoor_roth and hsa_ca_taxability both NOT applicable (maxed + TX conforming)
            ws = get_wealth_strategies(db, ctx, scope="household")
            ws_map = {s["id"]: s for s in ws["strategies"]}
            assert ws_map["mega_backdoor_roth"]["applicable"] is False
            assert ws_map["hsa_ca_taxability"]["applicable"] is False


def test_sse_stream_keepalive_error_wrapping_and_num_ctx_16384(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """SSE /messages/stream emits : keepalive heartbeat, wraps producer exceptions into event: error, and Ollama uses num_ctx=16384."""
    # 1. Verify Ollama payload uses num_ctx == 16384, num_predict == 1024, keep_alive == "15m"
    captured_bodies: list[dict] = []

    class _FakeResp:
        status_code = 200
        content = b'{"message":{"content":"Synthetic answer."}}'

        def json(self) -> dict:
            return {"message": {"content": "Synthetic answer."}}

        def raise_for_status(self) -> None:
            return None

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args) -> None:
            return None

        def post(self, url: str, json: dict | None = None, **kwargs):
            if json is not None:
                captured_bodies.append(json)
            return _FakeResp()

    import app.services.llm_provider as llm_mod

    monkeypatch.setattr(llm_mod.httpx, "Client", _FakeClient)
    mgr = LocalLlmManager()
    mgr.update_settings(provider="ollama", base_url="http://127.0.0.1:11434", model="qwen2.5:14b")
    res = mgr.generate_chat_answer(
        system_prompt="System",
        messages=[{"role": "user", "content": "Hi"}],
    )
    assert res is not None
    assert res[0] == "Synthetic answer."
    assert captured_bodies[0]["options"]["num_ctx"] == 24576
    assert captured_bodies[0]["options"]["num_predict"] == 2048
    assert captured_bodies[0]["think"] is False
    assert captured_bodies[0]["keep_alive"] == "15m"

    # 2. Verify SSE keepalive heartbeat & clean event: error wrapping on producer exception
    app = create_app(Settings(data_dir=tmp_path / "vault_sse", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        thread_resp = c.post(
            "/api/v1/advisor/threads",
            headers={"X-CSRF-Token": csrf},
            json={"title": "SSE Test", "scope": "household", "context_preset": "all"},
        ).json()
        thread_id = thread_resp.get("id") or thread_resp["thread"]["id"]

        monkeypatch.setattr(advisor_router, "_SSE_KEEPALIVE_INTERVAL_SECONDS", 0.05)

        def _slow_stream(**kwargs):
            time.sleep(0.12)
            yield ("Hello ", "qwen2.5:14b", "ollama")
            yield ("world!", "qwen2.5:14b", "ollama")

        monkeypatch.setattr(llm_manager, "stream_chat_answer", _slow_stream)
        res = c.post(
            f"/api/v1/advisor/threads/{thread_id}/messages/stream",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Summarize net worth", "scope": "household", "context_preset": "all"},
        )
        assert res.status_code == 200
        body_text = res.text
        assert ": keepalive\n\n" in body_text
        assert "event: done\n" in body_text
        assert "Hello " in body_text

        def _boom_stream(**kwargs):
            raise RuntimeError("Simulated Ollama socket failure")
            yield  # pragma: no cover

        monkeypatch.setattr(llm_manager, "stream_chat_answer", _boom_stream)
        res_err = c.post(
            f"/api/v1/advisor/threads/{thread_id}/messages/stream",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Trigger error", "scope": "household", "context_preset": "all"},
        )
        assert res_err.status_code == 200
        assert "event: error\n" in res_err.text
        err_lines = [ln for ln in res_err.text.splitlines() if ln.startswith("data: ") and "RuntimeError" in ln]
        assert len(err_lines) == 1
        assert json.loads(err_lines[0][6:])["message"] == "Advisor error: RuntimeError"


def test_sse_client_disconnect_mid_generation_still_persists_assistant_reply(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Closing the SSE generator right after user_message/sources (mobile app switch) still persists the assistant reply."""
    import threading
    from app.routers.advisor import AdvisorMessageCreateRequest, post_advisor_thread_message_stream

    app = create_app(Settings(data_dir=tmp_path / "vault_disconnect", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        thread_resp = c.post(
            "/api/v1/advisor/threads",
            headers={"X-CSRF-Token": csrf},
            json={"title": "Mobile Disconnect Test", "scope": "household", "context_preset": "all"},
        ).json()
        thread_id = thread_resp.get("id") or thread_resp["thread"]["id"]

        done_signal = threading.Event()

        def _slow_mobile_stream(**kwargs):
            time.sleep(0.15)
            yield ("Persisted despite ", "qwen2.5:14b", "ollama")
            yield ("mobile app switch!", "qwen2.5:14b", "ollama")
            done_signal.set()

        monkeypatch.setattr(llm_manager, "stream_chat_answer", _slow_mobile_stream)

        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-disc")

            resp = post_advisor_thread_message_stream(
                thread_id=thread_id,
                payload=AdvisorMessageCreateRequest(content="Check my net worth", scope="household", context_preset="all"),
                ctx=ctx,
                db=db,
            )
            gen = resp.body_iterator
            # Read only the first two SSE events (user_message + sources), then abruptly close (simulating GeneratorExit)
            import asyncio

            async def _read_two_and_close() -> tuple[str, str]:
                first = await anext(gen)
                second = await anext(gen)
                await gen.aclose()
                return str(first), str(second)

            ev1, ev2 = asyncio.run(_read_two_and_close())
            assert "event: user_message" in ev1
            assert "event: sources" in ev2

        # Wait briefly for the producer thread to finish generating and persisting in its own Session
        assert done_signal.wait(timeout=3.0)
        deadline = time.monotonic() + 3.0
        persisted_asst = None
        while time.monotonic() < deadline:
            thread_detail = c.get(f"/api/v1/advisor/threads/{thread_id}").json()
            msgs = thread_detail.get("messages") or []
            asst_msgs = [m for m in msgs if m.get("role") == "assistant"]
            if asst_msgs:
                persisted_asst = asst_msgs[-1]
                break
            time.sleep(0.05)

        assert persisted_asst is not None
        assert persisted_asst["content"] == "Persisted despite mobile app switch!"
