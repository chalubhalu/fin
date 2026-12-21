"""Tests for v3.9.0: Local Advisor Chat, Starter Prompts, Multi-Turn Gemma 4 & Ask Fallback (SEC-01)."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AdvisorMessage, AuditLog, User
from app.main import create_app
from app.services.llm_provider import llm_manager


def _mock_ollama_client(reply_text: str):
    """Build a mock httpx.Client context manager returning a deterministic Ollama /api/chat JSON response."""
    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.content = reply_text.encode("utf-8")
    mock_resp.json.return_value = {"message": {"role": "assistant", "content": reply_text}}

    mock_client = MagicMock()
    mock_client.post.return_value = mock_resp

    cm = MagicMock()
    cm.__enter__.return_value = mock_client
    cm.__exit__.return_value = False
    return cm, mock_client


@pytest.fixture()
def vault_env(tmp_path: Path):
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic Chat Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        assert res.status_code in (200, 201), res.text
        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]
        yield app, c, csrf


def test_starter_prompts_empty_and_seeded_vault(vault_env) -> None:
    _app, c, csrf = vault_env

    # Empty vault still returns 6 clean starter prompts
    r_empty = c.get("/api/v1/advisor/prompts", params={"scope": "household"})
    assert r_empty.status_code == 200, r_empty.text
    d_empty = r_empty.json()
    assert d_empty["scope"] == "household"
    assert len(d_empty["prompts"]) >= 5
    for p in d_empty["prompts"]:
        assert {"id", "title", "prompt", "context_preset", "category"} <= set(p.keys())

    # Seed an account -> prompt contextualizes net worth
    acc = c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Synthetic Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 12_500_000,
            "visibility": "household",
        },
    )
    assert acc.status_code in (200, 201)

    r_seeded = c.get("/api/v1/advisor/prompts", params={"scope": "mine"})
    assert r_seeded.status_code == 200
    d_seeded = r_seeded.json()
    assert d_seeded["scope"] == "mine"
    assert any("$125,000" in p["prompt"] for p in d_seeded["prompts"])


def test_advisor_threads_crud_isolation_and_audit(vault_env) -> None:
    app, c, csrf = vault_env

    # Create thread
    create_res = c.post(
        "/api/v1/advisor/threads",
        headers={"X-CSRF-Token": csrf},
        json={"scope": "household", "context_preset": "portfolio"},
    )
    assert create_res.status_code == 201, create_res.text
    thread = create_res.json()["thread"]
    tid = thread["id"]
    assert thread["title"] == "New Conversation"
    assert thread["context_preset"] == "portfolio"
    assert thread["message_count"] == 0

    # List threads
    list_res = c.get("/api/v1/advisor/threads")
    assert list_res.status_code == 200
    assert [t["id"] for t in list_res.json()["threads"]] == [tid]

    # Patch thread title & preset
    patch_res = c.patch(
        f"/api/v1/advisor/threads/{tid}",
        headers={"X-CSRF-Token": csrf},
        json={"title": "Q4 Portfolio Review", "context_preset": "tax"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["thread"]["title"] == "Q4 Portfolio Review"
    assert patch_res.json()["thread"]["context_preset"] == "tax"

    # Add partner and verify cross-user 404 isolation
    m_res = c.post(
        "/api/v1/household/members",
        headers={"X-CSRF-Token": csrf},
        json={
            "display_name": "Sam",
            "email": "sam@example.com",
            "passphrase": "partnerpassword123",
            "role": "partner",
        },
    )
    assert m_res.status_code in (200, 201), m_res.text

    with TestClient(app, base_url="http://127.0.0.1:8420") as c_partner:
        login_res = c_partner.post(
            "/api/v1/vault/unlock",
            json={"email": "sam@example.com", "passphrase": "partnerpassword123"},
        )
        assert login_res.status_code == 200, login_res.text
        p_csrf = c_partner.get("/api/v1/auth/csrf").json()["csrf_token"]

        assert c_partner.get("/api/v1/advisor/threads").json()["threads"] == []
        assert c_partner.get(f"/api/v1/advisor/threads/{tid}").status_code == 404
        assert (
            c_partner.patch(
                f"/api/v1/advisor/threads/{tid}",
                headers={"X-CSRF-Token": p_csrf},
                json={"title": "Hijacked"},
            ).status_code
            == 404
        )
        assert (
            c_partner.post(
                f"/api/v1/advisor/threads/{tid}/messages",
                headers={"X-CSRF-Token": p_csrf},
                json={"content": "Spying"},
            ).status_code
            == 404
        )
        assert (
            c_partner.delete(
                f"/api/v1/advisor/threads/{tid}",
                headers={"X-CSRF-Token": p_csrf},
            ).status_code
            == 404
        )

    # Delete thread and verify cascade + audit log
    del_res = c.delete(f"/api/v1/advisor/threads/{tid}", headers={"X-CSRF-Token": csrf})
    assert del_res.status_code == 200
    assert del_res.json() == {"deleted": True, "id": tid}
    assert c.get(f"/api/v1/advisor/threads/{tid}").status_code == 404

    with Session(app.state.vault_runtime.engine) as db:
        actions = [
            row.action
            for row in db.scalars(select(AuditLog).where(AuditLog.target_id == tid)).all()
        ]
        assert "advisor.thread_create" in actions
        assert "advisor.thread_update" in actions
        assert "advisor.thread_delete" in actions


def test_multiturn_gemma4_chat_and_deterministic_fallback(vault_env) -> None:
    app, c, csrf = vault_env

    # Seed an account and a vault document so citations & context tags populate
    c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "fidelity",
            "name": "Synthetic 401k",
            "account_class": "retirement",
            "account_subtype": "401k",
            "is_liability": False,
            "current_balance_minor": 20_000_000,
            "visibility": "household",
        },
    )
    c.post(
        "/api/v1/documents/upload",
        headers={"X-CSRF-Token": csrf},
        data={"category": "tax_returns", "title": "2025 Tax Summary", "document_date": "2026-04-01"},
        files={"file": ("tax.txt", b"Federal safe harbor withholding verified for 2025.", "text/plain")},
    )

    llm_manager.update_settings(
        provider="ollama",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )

    tid = c.post(
        "/api/v1/advisor/threads",
        headers={"X-CSRF-Token": csrf},
        json={"scope": "household", "context_preset": "all"},
    ).json()["thread"]["id"]

    # Turn 1: mocked Ollama /api/chat
    cm1, mock_client1 = _mock_ollama_client("Your Synthetic 401k is $200,000 and safe harbor withholding is verified.")
    with patch("app.services.llm_provider.httpx.Client", return_value=cm1):
        r1 = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "How is my safe harbor withholding looking?"},
        )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    assert d1["thread"]["title"] == "How is my safe harbor withholding looking?"
    assert d1["assistant_message"]["model_used"] == "gemma4:e4b"
    assert d1["assistant_message"]["provider_used"] == "ollama"
    assert "Net Worth" in d1["assistant_message"]["context_tags"]
    assert "Vault Docs" in d1["assistant_message"]["context_tags"]
    assert len(d1["assistant_message"]["citations"]) >= 1

    # Verify /api/chat endpoint was called with system + user messages
    call_url = mock_client1.post.call_args.args[0]
    call_body = mock_client1.post.call_args.kwargs["json"]
    assert call_url.endswith("/api/chat")
    assert call_body["model"] == "gemma4:e4b"
    assert call_body["messages"][0]["role"] == "system"
    assert "$200,000" in call_body["messages"][0]["content"]
    assert call_body["messages"][-1] == {"role": "user", "content": "How is my safe harbor withholding looking?"}

    # Turn 2: multi-turn history includes Turn 1 user + assistant messages
    cm2, mock_client2 = _mock_ollama_client("Follow-up: consider maxing out your 401k contribution.")
    with patch("app.services.llm_provider.httpx.Client", return_value=cm2):
        r2 = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "What should I do next?"},
        )
    assert r2.status_code == 200
    sent_msgs = mock_client2.post.call_args.kwargs["json"]["messages"]
    assert len(sent_msgs) == 4  # system + user1 + asst1 + user2
    assert sent_msgs[1]["role"] == "user"
    assert sent_msgs[2]["role"] == "assistant"
    assert sent_msgs[3]["content"] == "What should I do next?"

    # Turn 3: Ollama unreachable -> deterministic local fallback (still HTTP 200!)
    with patch("app.services.llm_provider.httpx.Client", side_effect=RuntimeError("connection refused")):
        r3 = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Give me a quick net worth check"},
        )
    assert r3.status_code == 200
    d3 = r3.json()
    assert d3["assistant_message"]["model_used"] is None
    assert d3["assistant_message"]["provider_used"] is None
    assert "$200,000" in d3["assistant_message"]["content"]

    # Detail endpoint returns all 6 messages in chronological order
    det = c.get(f"/api/v1/advisor/threads/{tid}").json()
    assert det["thread"]["message_count"] == 6
    assert len(det["messages"]) == 6

    # Deleting thread cascades all AdvisorMessage rows
    c.delete(f"/api/v1/advisor/threads/{tid}", headers={"X-CSRF-Token": csrf})
    with Session(app.state.vault_runtime.engine) as db:
        remaining = db.scalars(select(AdvisorMessage).where(AdvisorMessage.thread_id == tid)).all()
        assert remaining == []


def test_ask_documents_empty_vault_gemma_fallback(vault_env) -> None:
    _app, c, csrf = vault_env

    c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "chase",
            "name": "Synthetic Checking",
            "account_class": "depository",
            "account_subtype": "checking",
            "is_liability": False,
            "current_balance_minor": 4_200_000,
            "visibility": "household",
        },
    )

    # With Ollama enabled & reachable, ask_documents answers using live financial snapshot even with 0 docs
    llm_manager.update_settings(
        provider="ollama",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )
    cm, _mock_client = _mock_ollama_client("Your current net worth is $42,000 in Synthetic Checking.")
    with patch("app.services.llm_provider.httpx.Client", return_value=cm):
        r_on = c.post(
            "/api/v1/documents/ask",
            headers={"X-CSRF-Token": csrf},
            json={"query": "What is my current net worth?", "scope": "household"},
        )
    assert r_on.status_code == 200
    assert "$42,000" in r_on.json()["answer"]
    assert r_on.json()["citations"] == []

    # With LLM disabled, falls back to standard "No matching passages" message
    llm_manager.update_settings(
        provider="disabled",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )
    r_off = c.post(
        "/api/v1/documents/ask",
        headers={"X-CSRF-Token": csrf},
        json={"query": "What is my current net worth?", "scope": "household"},
    )
    assert r_off.status_code == 200
    assert "No matching passages were found" in r_off.json()["answer"]


def test_rich_structured_meta_and_regenerate_endpoint(vault_env) -> None:
    app, c, csrf = vault_env

    c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "vanguard",
            "name": "Synthetic Index Brokerage",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 30_000_000,
            "visibility": "household",
        },
    )

    tid = c.post(
        "/api/v1/advisor/threads",
        headers={"X-CSRF-Token": csrf},
        json={"scope": "household", "context_preset": "portfolio"},
    ).json()["thread"]["id"]

    # Regenerate on empty thread (no prior user message) -> 422
    empty_regen = c.post(f"/api/v1/advisor/threads/{tid}/regenerate", headers={"X-CSRF-Token": csrf})
    assert empty_regen.status_code == 422

    # Send initial user message with mocked Ollama
    llm_manager.update_settings(
        provider="ollama",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )
    cm1, _ = _mock_ollama_client("### Portfolio Summary\n\n- **Balance:** $300,000")
    with patch("app.services.llm_provider.httpx.Client", return_value=cm1):
        m_res = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Review my portfolio allocation"},
        )
    assert m_res.status_code == 200, m_res.text
    asst1 = m_res.json()["assistant_message"]
    assert len(asst1["key_metrics"]) >= 2
    assert all(k["tone"] in ("neutral", "positive", "warning") for k in asst1["key_metrics"])
    kinds = {a["kind"] for a in asst1["suggested_actions"]}
    assert 1 <= len(asst1["suggested_actions"]) <= 2
    assert "navigate" in kinds
    assert len(asst1["follow_ups"]) >= 2
    assert any("gemma4:e4b" in s["detail"] for s in asst1["grounding_steps"])

    # Regenerate replaces trailing assistant message & logs AuditLog("advisor.chat_regenerate")
    cm2, _ = _mock_ollama_client("### Regenerated Portfolio Summary\n\n| Metric | Value |\n| --- | --- |\n| Net Worth | **$300,000** |")
    with patch("app.services.llm_provider.httpx.Client", return_value=cm2):
        regen_res = c.post(f"/api/v1/advisor/threads/{tid}/regenerate", headers={"X-CSRF-Token": csrf})
    assert regen_res.status_code == 200, regen_res.text
    regen_data = regen_res.json()
    assert regen_data["thread"]["message_count"] == 2
    assert regen_data["assistant_message"]["id"] != asst1["id"]
    assert "Regenerated Portfolio Summary" in regen_data["assistant_message"]["content"]
    assert len(regen_data["assistant_message"]["key_metrics"]) >= 2
    assert len(regen_data["assistant_message"]["grounding_steps"]) >= 3

    # Cross-user 404 isolation on /regenerate
    m_partner = c.post(
        "/api/v1/household/members",
        headers={"X-CSRF-Token": csrf},
        json={
            "display_name": "Sam",
            "email": "sam-regen@example.com",
            "passphrase": "partnerpassword123",
            "role": "partner",
        },
    )
    assert m_partner.status_code in (200, 201)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c_partner:
        c_partner.post(
            "/api/v1/vault/unlock",
            json={"email": "sam-regen@example.com", "passphrase": "partnerpassword123"},
        )
        p_csrf = c_partner.get("/api/v1/auth/csrf").json()["csrf_token"]
        assert c_partner.post(f"/api/v1/advisor/threads/{tid}/regenerate", headers={"X-CSRF-Token": p_csrf}).status_code == 404

    with Session(app.state.vault_runtime.engine) as db:
        actions = [row.action for row in db.scalars(select(AuditLog).where(AuditLog.target_id == tid)).all()]
        assert "advisor.chat_regenerate" in actions


def _parse_sse_events(raw_text: str) -> list[tuple[str, dict]]:
    import json

    events: list[tuple[str, dict]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        ev_name = ""
        ev_data = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                ev_data = line[5:].strip()
        if ev_name and ev_data:
            events.append((ev_name, json.loads(ev_data)))
    return events


def test_numbered_citations_followups_strip_edit_rewind_and_sse_stream(vault_env) -> None:
    _app, c, csrf = vault_env

    c.post(
        "/api/v1/accounts/manual",
        headers={"X-CSRF-Token": csrf},
        json={
            "institution_id": "schwab",
            "name": "Synthetic Taxable",
            "account_class": "investment",
            "account_subtype": "brokerage",
            "is_liability": False,
            "current_balance_minor": 15_000_000,
            "visibility": "household",
        },
    )
    c.post(
        "/api/v1/documents/upload",
        headers={"X-CSRF-Token": csrf},
        data={"category": "tax_returns", "title": "2025 W2 Summary", "document_date": "2026-02-01"},
        files={"file": ("w2.txt", b"Total federal tax withheld was 42000 for 2025.", "text/plain")},
    )

    llm_manager.update_settings(
        provider="ollama",
        base_url="http://127.0.0.1:11434",
        model="gemma4:e4b",
        timeout_seconds=15.0,
    )

    tid = c.post(
        "/api/v1/advisor/threads",
        headers={"X-CSRF-Token": csrf},
        json={"scope": "household", "context_preset": "all"},
    ).json()["thread"]["id"]

    # 1) Non-streaming turn: verify numbered ledger + document citations AND FOLLOWUPS: stripping
    cm1, _ = _mock_ollama_client(
        "Your taxable balance is **$150,000** [1] and W2 withholding is $42,000 [5].\n"
        "FOLLOWUPS: Compare my 2025 withholding | Check concentration risk"
    )
    with patch("app.services.llm_provider.httpx.Client", return_value=cm1):
        r1 = c.post(
            f"/api/v1/advisor/threads/{tid}/messages",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Summarize my taxable balance and federal tax withheld"},
        )
    assert r1.status_code == 200, r1.text
    d1 = r1.json()
    u1_id = d1["user_message"]["id"]
    a1 = d1["assistant_message"]
    assert "FOLLOWUPS:" not in a1["content"]
    assert a1["follow_ups"] == ["Compare my 2025 withholding", "Check concentration risk"]
    cits = a1["citations"]
    assert any(ct["source_kind"] == "ledger" and ct["route"] == "/accounts" and ct["index"] == 1 for ct in cits)
    assert any(ct["source_kind"] == "document" and ct["route"] == "/documents" and ct["document_id"] for ct in cits)

    # 2) SSE streaming endpoint: verify user_message -> sources -> delta* -> done and FOLLOWUPS stripped from stream
    def _fake_stream(*, system_prompt, messages, timeout_seconds=None):
        _ = (system_prompt, messages, timeout_seconds)
        yield ("Your net worth ", "gemma4:e4b", "ollama")
        yield ("is **$150,000** [1].\n", "gemma4:e4b", "ollama")
        yield ("FOLLOWUPS: Review cashflow | Check tax gap", "gemma4:e4b", "ollama")

    with patch.object(llm_manager, "stream_chat_answer", side_effect=_fake_stream):
        s_res = c.post(
            f"/api/v1/advisor/threads/{tid}/messages/stream",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Why?"},
        )
    assert s_res.status_code == 200
    assert "text/event-stream" in s_res.headers.get("content-type", "")
    evs = _parse_sse_events(s_res.text)
    ev_names = [e[0] for e in evs]
    assert ev_names[0] == "user_message"
    assert ev_names[1] == "sources"
    assert "delta" in ev_names
    assert ev_names[-1] == "done"
    streamed_text = "".join(data["text"] for name, data in evs if name == "delta")
    assert "$150,000" in streamed_text
    assert "FOLLOWUPS:" not in streamed_text
    done_asst = evs[-1][1]["assistant_message"]
    assert done_asst["model_used"] == "gemma4:e4b"
    assert done_asst["follow_ups"] == ["Review cashflow", "Check tax gap"]

    # 3) Edit & rewind from u1_id deletes both prior turns and replaces with 1 edited turn (2 messages total)
    with patch.object(llm_manager, "stream_chat_answer", return_value=iter([])):
        llm_manager._set_last_error("simulated offline")
        s_edit = c.post(
            f"/api/v1/advisor/threads/{tid}/messages/stream",
            headers={"X-CSRF-Token": csrf},
            json={"content": "Edited prompt about my net worth", "edit_from_message_id": u1_id},
        )
    assert s_edit.status_code == 200
    evs_fb = _parse_sse_events(s_edit.text)
    assert evs_fb[-1][0] == "done"
    assert evs_fb[-1][1]["thread"]["message_count"] == 2
    fb_asst = evs_fb[-1][1]["assistant_message"]
    assert fb_asst["model_used"] is None
    assert "$150,000" in fb_asst["content"]
    assert any(st["label"] == "Inference Fallback" for st in fb_asst["grounding_steps"])

    # Invalid edit_from_message_id -> 404
    bad_edit = c.post(
        f"/api/v1/advisor/threads/{tid}/messages",
        headers={"X-CSRF-Token": csrf},
        json={"content": "Bad edit", "edit_from_message_id": "nonexistent-msg-id"},
    )
    assert bad_edit.status_code == 404
