"""v3.5.0 tests: Multi-state (50 states + DC + NONE) & all-filers tax engine + Local LLM Gemma 3 provider."""

from __future__ import annotations

from pathlib import Path

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.egress_monitor import egress_monitor
from app.services.rag_service import ask_documents, register_vault_document
from tests.conftest import init_and_get_csrf


def test_tax_jurisdictions_and_household_defaults_inheritance(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path / "vault_tx", deployment_mode="local"))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_res = c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Lone Star Solo",
                "display_name": "Sam",
                "email": "sam@synthetic.example",
                "passphrase": "correct-horse-battery-staple",
                "default_filing_status": "single",
                "default_tax_state": "TX",
            },
        )
        assert init_res.status_code == 201, init_res.text
        hh = init_res.json()["household"]
        assert hh["default_filing_status"] == "single"
        assert hh["default_tax_state"] == "TX"

        csrf = c.get("/api/v1/auth/csrf").json()["csrf_token"]

        # Jurisdictions catalog contains all 50 US states + DC + NONE and all 5 filing statuses
        cat = c.get("/api/v1/tax/jurisdictions")
        assert cat.status_code == 200
        cat_data = cat.json()
        assert len(cat_data["filing_statuses"]) == 5
        state_codes = {s["code"] for s in cat_data["states"]}
        assert len(state_codes) == 52
        assert {"CA", "TX", "NY", "IL", "NJ", "MA", "WA", "DC", "NONE"}.issubset(state_codes)

        # Fresh tax profile inherits household defaults (single + TX)
        prof = c.get("/api/v1/tax/profile?tax_year=2026")
        assert prof.status_code == 200
        assert prof.json()["filing_status"] == "single"
        assert prof.json()["state"] == "TX"

        # Update household tax defaults and verify sync_active_year updates 2026 profile
        patch_res = c.patch(
            "/api/v1/household/tax-defaults",
            headers={"X-CSRF-Token": csrf},
            json={
                "default_filing_status": "hoh",
                "default_tax_state": "NY",
                "sync_active_year": True,
                "tax_year": 2026,
            },
        )
        assert patch_res.status_code == 200
        assert patch_res.json()["household"]["default_filing_status"] == "hoh"
        assert patch_res.json()["household"]["default_tax_state"] == "NY"

        prof2 = c.get("/api/v1/tax/profile?tax_year=2026").json()
        assert prof2["filing_status"] == "hoh"
        assert prof2["state"] == "NY"


def test_multistate_and_all_filing_statuses_tax_math_and_advisor(client: TestClient) -> None:
    csrf = init_and_get_csrf(client)

    # Ingest a $180,000 YTD salary paystub with $4,000 HSA contribution + $1,000 ER HSA seed
    ing = client.post(
        "/api/v1/tax/paystubs/ingest",
        headers={"X-CSRF-Token": csrf},
        json={
            "tax_year": 2026,
            "employer_name": "Northstar Corp",
            "pay_date": "2026-12-31",
            "is_full_year_summary": True,
            "ytd_gross_minor": 18_000_000,
            "ytd_regular_minor": 18_000_000,
            "ytd_fed_withheld_minor": 2_200_000,
            "ytd_ca_withheld_minor": 0,
            "ytd_pretax_401k_minor": 2_000_000,
            "ytd_pretax_hsa_minor": 400_000,
            "ytd_hsa_er_seed_minor": 100_000,
        },
    )
    assert ing.status_code == 201

    # 1) Texas Single: $0 state tax, no HSA non-conformity, Single brackets, no CA/FTB in advisor/events
    r_tx = client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={"tax_year": 2026, "filing_status": "single", "state": "TX"},
    )
    assert r_tx.status_code == 200
    est_tx = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_tx["filing_status"] == "single"
    assert est_tx["state_code"] == "TX"
    assert est_tx["state_liability_minor"] == 0
    assert est_tx["ca_liability_minor"] == 0
    assert est_tx["fed_liability_minor"] > 0
    assert est_tx["hsa_state_nonconforming"] is False

    adv_tx = client.get("/api/v1/advisor/recommendations?scope=household").json()
    tax_titles = [r["title"] for r in adv_tx["recommendations"] if r["pillar"] == "tax"]
    assert not any("California" in t or "CA MFJ" in t or "FTB" in t for t in tax_titles)

    ev_tx = client.get("/api/v1/events/upcoming?scope=household").json()
    for ev in ev_tx["events"]:
        if ev["kind"] == "tax_deadline":
            assert "CA FTB" not in ev["title"]

    # 2) Illinois MFS: flat 4.95% tax & HSA conforms (state AGI matches Fed AGI = $156,000)
    r_il = client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={"tax_year": 2026, "filing_status": "mfs", "state": "IL"},
    )
    assert r_il.status_code == 200
    est_il = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_il["filing_status"] == "mfs"
    assert est_il["state_code"] == "IL"
    assert est_il["hsa_state_nonconforming"] is False
    # Gross = $180k reg + $1k ER HSA seed = $181k; Fed AGI = $181k - $20k - $4k = $157k; IL ded = $2,775 -> $154,225
    assert est_il["agi_minor"] == 15_700_000
    assert est_il["state_taxable_income_minor"] == 15_422_500
    assert est_il["state_liability_minor"] > 700_000

    # 3) New Jersey Single: progressive brackets AND HSA non-conforming (adds back $4k EE + $1k ER seed)
    r_nj = client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={"tax_year": 2026, "filing_status": "single", "state": "NJ"},
    )
    assert r_nj.status_code == 200
    est_nj = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_nj["hsa_state_nonconforming"] is True
    assert est_nj["state_liability_minor"] > 0
    adv_nj = client.get("/api/v1/advisor/recommendations?scope=household").json()
    assert any("New Jersey HSA State Non-Conformity" in r["title"] for r in adv_nj["recommendations"])

    # 4) Massachusetts Single high earner: 5% base + 4% Millionaire Surtax above $1M
    r_ma = client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={"tax_year": 2026, "filing_status": "single", "state": "MA", "other_income_minor": 110_000_000},
    )
    assert r_ma.status_code == 200
    est_ma = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_ma["state_code"] == "MA"
    assert est_ma["state_liability_minor"] > 6_500_000  # includes 4% surtax on excess over $1M

    # 5) Non-US / Exempt profile: zero US federal, state, and FICA liability
    r_non = client.put(
        "/api/v1/tax/profile",
        headers={"X-CSRF-Token": csrf},
        json={"tax_year": 2026, "filing_status": "non_us", "state": "NONE"},
    )
    assert r_non.status_code == 200
    est_non = client.get("/api/v1/tax/estimate?tax_year=2026").json()
    assert est_non["tax_regime"] == "non_us"
    assert est_non["fed_liability_minor"] == 0
    assert est_non["state_liability_minor"] == 0
    assert est_non["fica_total_liability_minor"] == 0


def test_local_llm_gemma3_default_ssrf_and_providers(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("FIN_OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("FIN_LLM_PROVIDER", raising=False)

    app = create_app(Settings(data_dir=tmp_path / "vault_llm", deployment_mode="local"))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c)

        # 1) Default LLM settings default to gemma4:e4b & local ollama out of the box
        get_res = c.get("/api/v1/system/llm")
        assert get_res.status_code == 200
        d0 = get_res.json()
        assert d0["provider"] == "ollama"
        assert d0["model"] == "gemma4:e4b"
        assert d0["default_model"] == "gemma4:e4b"
        assert any(m["id"] == "gemma4:e4b" for m in d0["recommended_models"])

        # 2) SSRF guard: reject non-loopback remote LLM endpoints
        bad_res = c.put(
            "/api/v1/system/llm",
            headers={"X-CSRF-Token": csrf},
            json={
                "provider": "openai_compat",
                "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o",
            },
        )
        assert bad_res.status_code == 422

        # 3) Save valid loopback OpenAI-compatible provider with gemma4:e4b & verify RAG integration
        ok_res = c.put(
            "/api/v1/system/llm",
            headers={"X-CSRF-Token": csrf},
            json={
                "provider": "openai_compat",
                "base_url": "http://127.0.0.1:1234/v1",
                "model": "gemma4:e4b",
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["provider"] == "openai_compat"
        assert ok_res.json()["model"] == "gemma4:e4b"

        class _FakeLocalLlmClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, **kwargs):
                assert url.startswith("http://127.0.0.1:1234/v1/models")
                return httpx.Response(200, json={"data": [{"id": "gemma4:e4b"}, {"id": "qwen2.5:7b"}]})

            def post(self, url, **kwargs):
                assert url == "http://127.0.0.1:1234/v1/chat/completions"
                assert kwargs["json"]["model"] == "gemma4:e4b"
                return httpx.Response(
                    200,
                    json={"choices": [{"message": {"content": "Gemma 4 confirmed a $50,000 reserve."}}]},
                )

        monkeypatch.setattr(httpx, "Client", _FakeLocalLlmClient)
        egress_monitor.clear()
        egress_monitor.set_strict_offline_mode(False)

        test_res = c.post("/api/v1/system/llm/test", headers={"X-CSRF-Token": csrf}, json={})
        assert test_res.status_code == 200
        assert test_res.json()["reachable"] is True
        assert test_res.json()["model_available"] is True
        assert "gemma4:e4b" in test_res.json()["installed_models"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s-gemma")
            register_vault_document(
                db,
                vctx,
                filename="reserve.txt",
                content_bytes=b"Household liquidity policy specifies a $50,000 emergency reserve.",
                category="other",
                title="Liquidity Reserve Note",
                auto_route=False,
            )
            ans = ask_documents(db, vctx, query="emergency reserve")
            assert ans["answer"] == "Gemma 4 confirmed a $50,000 reserve."

            # Strict offline mode blocks loopback LLM call and falls back cleanly to BM25 summary
            egress_monitor.set_strict_offline_mode(True)
            ans_offline = ask_documents(db, vctx, query="emergency reserve")
            assert ans_offline["answer"].startswith("Based on ")
            egress_monitor.set_strict_offline_mode(False)

            # Unreachable local Ollama server falls back cleanly to BM25 summary
            c.put(
                "/api/v1/system/llm",
                headers={"X-CSRF-Token": csrf},
                json={
                    "provider": "ollama",
                    "base_url": "http://127.0.0.1:19999",
                    "model": "gemma4:e4b",
                    "timeout_seconds": 5,
                },
            )

            class _ClosedPortClient:
                def __init__(self, *args, **kwargs):
                    pass

                def __enter__(self):
                    return self

                def __exit__(self, *args):
                    return False

                def post(self, url, **kwargs):
                    raise httpx.ConnectError("Connection refused")

            monkeypatch.setattr(httpx, "Client", _ClosedPortClient)
            ans_unreachable = ask_documents(db, vctx, query="emergency reserve")
            assert ans_unreachable["answer"].startswith("Based on ")

            # Restore default loopback Ollama URL before discover/pull tests
            c.put(
                "/api/v1/system/llm",
                headers={"X-CSRF-Token": csrf},
                json={
                    "provider": "ollama",
                    "base_url": "http://127.0.0.1:11434",
                    "model": "gemma4:e4b",
                    "timeout_seconds": 15,
                },
            )

        # 4) Unknown /api/* PUT routes return 404 JSON (never 405 from SPA fallback)
        missing_api = c.put("/api/v1/does-not-exist", headers={"X-CSRF-Token": csrf}, json={})
        assert missing_api.status_code == 404
        assert missing_api.json()["error"]["code"] == "NOT_FOUND"

        # 5) Discover & 1-click Ollama pull endpoints + model identifier validation
        bad_pull = c.post(
            "/api/v1/system/llm/pull",
            headers={"X-CSRF-Token": csrf},
            json={"model": "gemma3:4b; rm -rf /"},
        )
        assert bad_pull.status_code == 422

        class _FakeOllamaPullClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, **kwargs):
                if "11434/api/tags" in url:
                    return httpx.Response(200, json={"models": [{"name": "gemma4:e4b"}]})
                return httpx.Response(404)

            def stream(self, method, url, **kwargs):
                assert method == "POST"
                assert url == "http://127.0.0.1:11434/api/pull"
                assert kwargs["json"]["name"] == "gemma4:e4b"

                class _FakeStreamResp:
                    status_code = 200

                    def __enter__(self_inner):
                        return self_inner

                    def __exit__(self_inner, *args):
                        return False

                    def iter_lines(self_inner):
                        yield '{"status":"pulling manifest"}'
                        yield '{"status":"downloading","completed":50,"total":100}'
                        yield '{"status":"success","completed":100,"total":100}'

                return _FakeStreamResp()

        monkeypatch.setattr(httpx, "Client", _FakeOllamaPullClient)
        disc = c.get("/api/v1/system/llm/discover")
        assert disc.status_code == 200
        assert disc.json()["reachable"] is True
        assert disc.json()["detected_provider"] == "ollama"

        from app.services.llm_provider import llm_manager

        pull_res = llm_manager.start_model_pull(model="gemma4:e4b", background=False)
        assert pull_res["status"] == "completed"
        assert pull_res["progress_pct"] == 100
        ps = c.get("/api/v1/system/llm/pull-status")
        assert ps.status_code == 200
        assert ps.json()["status"] == "completed"


def test_llm_inference_probe_failure_and_ollama_restart(tmp_path: Path, monkeypatch) -> None:
    """Verify /system/llm/test catches 500 inference error and /system/llm/restart enforces local-only."""
    import shutil
    import subprocess

    app = create_app(Settings(data_dir=tmp_path / "vault_llm_probe", deployment_mode="local"))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c)

        class _BrokenPipeOllamaClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, **kwargs):
                return httpx.Response(200, json={"models": [{"name": "gemma4:e4b"}]})

            def post(self, url, **kwargs):
                assert url.endswith("/api/chat")
                return httpx.Response(
                    500,
                    json={"error": "mlx runner exited unexpectedly: signal: broken pipe"},
                )

        monkeypatch.setattr(httpx, "Client", _BrokenPipeOllamaClient)
        t_res = c.post(
            "/api/v1/system/llm/test",
            headers={"X-CSRF-Token": csrf},
            json={"provider": "ollama", "base_url": "http://127.0.0.1:11434", "model": "gemma4:e4b"},
        )
        assert t_res.status_code == 200, t_res.text
        td = t_res.json()
        assert td["reachable"] is True
        assert td["model_available"] is True
        assert td["inference_ok"] is False
        assert "broken pipe" in td["error"]
        assert td["resolution_action"] == "restart_ollama"
        assert td["resolution_label"] == "Restart Local AI"

        # Now mock healthy post-restart Ollama + subprocess
        class _HealthyOllamaClient:
            def __init__(self, *args, **kwargs):
                pass

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def get(self, url, **kwargs):
                return httpx.Response(200, json={"models": [{"name": "gemma4:e4b"}]})

            def post(self, url, **kwargs):
                return httpx.Response(200, json={"message": {"role": "assistant", "content": "pong"}})

        monkeypatch.setattr(httpx, "Client", _HealthyOllamaClient)
        monkeypatch.setattr(shutil, "which", lambda cmd: "/usr/local/bin/ollama" if cmd == "ollama" else None)
        monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: None)
        monkeypatch.setattr(subprocess, "Popen", lambda *args, **kwargs: None)

        r_ok = c.post("/api/v1/system/llm/restart", headers={"X-CSRF-Token": csrf})
        assert r_ok.status_code == 200, r_ok.text
        rd = r_ok.json()
        assert rd["restarted"] is True
        assert rd["status"]["inference_ok"] is True
        assert rd["status"]["resolution_action"] is None

    # Remote deployment mode must reject /system/llm/restart with 403
    app_remote = create_app(
        Settings(
            data_dir=tmp_path / "vault_llm_remote",
            deployment_mode="remote",
            remote_proxy="tailscale_serve",
            public_origin="https://fin.example.ts.net",
        )
    )
    with TestClient(app_remote, base_url="https://fin.example.ts.net") as c_rem:
        csrf_rem = init_and_get_csrf(c_rem)
        r_forbid = c_rem.post("/api/v1/system/llm/restart", headers={"X-CSRF-Token": csrf_rem})
        assert r_forbid.status_code == 403
