"""Synthetic tests for v3.24.1 P0 Fix: Ollama think=False payload, thinking-only warning, and query-aware fallback (SEC-01)."""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.services.advisor_chat_service import _build_deterministic_fallback_answer
from app.services.llm_provider import LocalLlmManager


def test_ollama_chat_and_stream_send_think_false_and_expanded_budget(monkeypatch, caplog) -> None:
    """Verify Ollama /api/chat and streaming payloads set think=False, num_ctx=24576, num_predict=2048, and warn on thinking-only output."""
    captured_bodies: list[dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict[str, Any], lines: list[str] | None = None) -> None:
            self.status_code = status_code
            self._payload = payload
            self._lines = lines or []
            self.content = json.dumps(payload).encode("utf-8")

        def json(self) -> dict[str, Any]:
            return self._payload

        def iter_lines(self):
            yield from self._lines

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def post(self, url: str, json: dict[str, Any]):
            captured_bodies.append(dict(json))
            if len(captured_bodies) == 1:
                return _FakeResp(200, {"message": {"content": "Direct synthetic answer."}})
            return _FakeResp(200, {"message": {"content": "", "thinking": "Hidden reasoning tokens"}})

        def stream(self, method: str, url: str, json: dict[str, Any]):
            captured_bodies.append(dict(json))
            return _FakeResp(
                200,
                {},
                lines=[
                    '{"message":{"content":"Streamed "},"done":false}',
                    '{"message":{"content":"answer."},"done":true}',
                ],
            )

    monkeypatch.setattr(httpx, "Client", _FakeClient)
    mgr = LocalLlmManager()
    mgr.update_settings(provider="ollama", base_url="http://127.0.0.1:11434", model="gemma4:e4b")

    # 1. Non-streaming chat
    res = mgr.generate_chat_answer(system_prompt="You are Fin.", messages=[{"role": "user", "content": "Hi"}])
    assert res == ("Direct synthetic answer.", "gemma4:e4b", "ollama")
    assert captured_bodies[0]["think"] is False
    assert captured_bodies[0]["options"]["num_ctx"] == 24576
    assert captured_bodies[0]["options"]["num_predict"] == 2048

    # 2. Thinking-only empty content logs warning
    with caplog.at_level(logging.WARNING):
        res_empty = mgr.generate_chat_answer(system_prompt="You are Fin.", messages=[{"role": "user", "content": "Plan?"}])
    assert res_empty is None
    assert any("thinking without content" in rec.message for rec in caplog.records)

    # 3. Streaming chat
    chunks = list(mgr.stream_chat_answer(system_prompt="You are Fin.", messages=[{"role": "user", "content": "Stream"}]))
    assert "".join(c[0] for c in chunks) == "Streamed answer."
    assert captured_bodies[2]["think"] is False
    assert captured_bodies[2]["options"]["num_ctx"] == 24576
    assert captured_bodies[2]["options"]["num_predict"] == 2048


def test_deterministic_fallback_is_query_aware_and_strips_raw_dict_repr() -> None:
    """Verify fallback directly answers Mega Backdoor, Tax Cliffs, and Monte Carlo queries, and never leaks tax_packet={...}."""
    metrics: dict[str, Any] = {
        "net_worth": {"net_worth_minor": 150_000_000},
        "tax": {
            "tax_year": 2026,
            "total_liability_minor": 30_000_000,
            "projected_total_withheld_minor": 32_000_000,
            "net_balance_due_minor": -2_000_000,
            "safe_harbor_gap_minor": 0,
            "cliff_radar": [
                {
                    "id": "ca_1m_safe_harbor",
                    "label": "CA $1M Safe Harbor Disallowance",
                    "status": "approaching",
                    "priority": "critical",
                    "headroom_minor": 5_000_000,
                    "detail": "$50,000 CA AGI headroom before 110% safe harbor disallowance.",
                }
            ],
            "tax_advantaged_utilization": {
                "partners": [
                    {
                        "display_name": "Alex",
                        "remaining_401k_ee_minor": 0,
                        "remaining_415c_minor": 1_963_400,
                        "aftertax_401k_minor": 500_000,
                    }
                ],
                "household_hsa": {
                    "total_hsa_minor": 875_000,
                    "limit_minor": 875_000,
                    "remaining_minor": 0,
                },
            },
        },
        "forecast": {
            "horizon_years": 20,
            "starting_net_worth_minor": 150_000_000,
            "ending_nominal_net_worth_minor": 900_000_000,
            "ending_real_net_worth_minor": 550_000_000,
            "projected_reinvested_dividends_minor": 45_000_000,
            "historical_10y_model": {
                "basis": "10y_actual_holdings",
                "weighted_return_10y_bps": 1540,
                "benchmark_return_10y_bps": 1280,
            },
        },
        "monte_carlo": {
            "final_p10_minor": 320_000_000,
            "final_p50_minor": 550_000_000,
            "final_p90_minor": 910_000_000,
            "p90_spread_minor": 360_000_000,
        },
    }
    citations = [
        {"index": 1, "source_kind": "ledger", "route": "/tax"},
        {"index": 2, "source_kind": "ledger", "route": "/forecast"},
        {
            "index": 3,
            "source_kind": "document",
            "title": "2025 Tax Return.pdf",
            "snippet": "2025 Filed Return tax_packet={'tax_year': 2025, 'page_count': 80, 'actuals': {'fed_wages_minor': 0,",
        },
    ]

    ans_mbdr = _build_deterministic_fallback_answer(
        query="How should I fund my Mega Backdoor Roth room?",
        metrics=metrics,
        citations=citations,
    )
    assert "$19,634" in ans_mbdr
    assert "Mega Backdoor Roth room" in ans_mbdr
    assert "tax_packet={" not in ans_mbdr

    ans_cliff = _build_deterministic_fallback_answer(
        query="Am I near any tax cliffs this year?",
        metrics=metrics,
        citations=citations,
    )
    assert "CA $1M Safe Harbor Disallowance" in ans_cliff
    assert "$50,000" in ans_cliff
    assert "Est. Net Refund **$20,000**" in ans_cliff

    ans_plan = _build_deterministic_fallback_answer(
        query="How do I capture the P90 spread in my retirement plan?",
        metrics=metrics,
        citations=citations,
    )
    assert "15.40%" in ans_plan
    assert "$3,600,000" in ans_plan
    assert "Monte Carlo" in ans_plan

    ans_gen = _build_deterministic_fallback_answer(
        query="Give me a quick overview",
        metrics=metrics,
        citations=citations,
    )
    assert "tax_packet={" not in ans_gen
    assert "'fed_wages_minor'" not in ans_gen
    assert "2025 Filed Return" in ans_gen
