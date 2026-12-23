"""Extensible loopback-only Local LLM provider manager (Ollama & OpenAI-compatible, Gemma 4 E4B default)."""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.errors import ApiError
from app.services.egress_monitor import egress_monitor

logger = logging.getLogger(__name__)

DEFAULT_LLM_MODEL = "gemma4:e4b"
RECOMMENDED_LOCAL_MODELS: tuple[dict[str, str], ...] = (
    {"id": "gemma4:e4b", "label": "Gemma 4 E4B (Recommended Default — Google On-Device, 128K Context)"},
    {"id": "gemma4:e2b", "label": "Gemma 4 E2B (Ultra-Light On-Device — ~4.3 GB RAM)"},
    {"id": "gemma3:4b", "label": "Gemma 3 4B (Compact Legacy — ~3.3 GB RAM)"},
    {"id": "qwen2.5:7b", "label": "Qwen 2.5 7B (Structured Math & Finance)"},
)
VALID_LLM_PROVIDERS: tuple[str, ...] = ("disabled", "ollama", "openai_compat")
DEFAULT_OLLAMA_BASE_URL = "http://127.0.0.1:11434"
DEFAULT_OPENAI_COMPAT_BASE_URL = "http://127.0.0.1:1234/v1"

_LOOPBACK_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})
_MODEL_NAME_RE = re.compile(r"^[a-zA-Z0-9._:/-]{1,80}$")


def validate_model_name(raw_model: str | None) -> str:
    clean = (raw_model or DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL
    if not _MODEL_NAME_RE.match(clean):
        raise ApiError(
            "VALIDATION_ERROR",
            "Invalid model identifier. Use only letters, numbers, and . _ : / - characters.",
            status_code=422,
        )
    return clean


def validate_loopback_base_url(raw_url: str, *, provider: str) -> str:
    """Enforce strictly loopback URLs so local financial excerpts never leave the machine."""
    raw = (raw_url or "").strip().rstrip("/")
    if not raw:
        return DEFAULT_OPENAI_COMPAT_BASE_URL if provider == "openai_compat" else DEFAULT_OLLAMA_BASE_URL
    parsed = urlparse(raw)
    if parsed.scheme not in ("http", "https"):
        raise ApiError("VALIDATION_ERROR", "Local LLM base_url must use http:// or https://.", status_code=422)
    host = (parsed.hostname or "").strip().lower().strip("[]")
    is_loopback = host in _LOOPBACK_HOSTNAMES
    if not is_loopback:
        try:
            is_loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            is_loopback = False
    if not is_loopback:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Local LLM base_url host {host!r} is disallowed; only loopback hosts (127.0.0.1, localhost, ::1) are permitted.",
            status_code=422,
        )
    if parsed.port is None and host in ("127.0.0.1", "localhost"):
        return raw
    return raw


@dataclass
class LlmSettings:
    provider: str = "ollama"  # ollama | openai_compat | disabled
    base_url: str = DEFAULT_OLLAMA_BASE_URL
    model: str = DEFAULT_LLM_MODEL
    timeout_seconds: float = 15.0


class LocalLlmManager:
    """Thread-safe configuration, discovery, and inference wrapper for local LLMs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._state_file: Path | None = None
        self._settings = LlmSettings()
        self._last_error: str | None = None
        self._pull_state: dict[str, Any] = {
            "status": "idle",  # idle | pulling | completed | error
            "model": None,
            "progress_pct": 0,
            "detail": "",
            "error": None,
        }

    @property
    def last_error(self) -> str | None:
        with self._lock:
            return self._last_error

    def _set_last_error(self, message: str | None) -> None:
        with self._lock:
            self._last_error = message[:240] if message else None

    def configure_storage(self, data_dir: Path) -> None:
        with self._lock:
            self._settings = LlmSettings()
            self._state_file = data_dir / "llm_settings.json"
            if self._state_file.is_file():
                try:
                    raw = json.loads(self._state_file.read_text(encoding="utf-8"))
                    provider = str(raw.get("provider") or "disabled").strip().lower()
                    if provider not in VALID_LLM_PROVIDERS:
                        provider = "disabled"
                    base_url = validate_loopback_base_url(
                        str(raw.get("base_url") or DEFAULT_OLLAMA_BASE_URL),
                        provider=provider,
                    )
                    model = str(raw.get("model") or DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL
                    timeout_s = max(2.0, min(60.0, float(raw.get("timeout_seconds") or 15.0)))
                    self._settings = LlmSettings(
                        provider=provider,
                        base_url=base_url,
                        model=model,
                        timeout_seconds=timeout_s,
                    )
                except Exception:
                    self._settings = LlmSettings()

    def _effective_settings(self) -> tuple[LlmSettings, str]:
        """Return `(effective_settings, source)` where env vars can override stored config."""
        with self._lock:
            stored = LlmSettings(
                provider=self._settings.provider,
                base_url=self._settings.base_url,
                model=self._settings.model,
                timeout_seconds=self._settings.timeout_seconds,
            )

        env_ollama = (os.environ.get("FIN_OLLAMA_MODEL") or "").strip()
        if env_ollama:
            env_url = validate_loopback_base_url(
                os.environ.get("FIN_OLLAMA_URL") or DEFAULT_OLLAMA_BASE_URL,
                provider="ollama",
            )
            return LlmSettings(provider="ollama", base_url=env_url, model=env_ollama, timeout_seconds=8.0), "env"

        env_provider = (os.environ.get("FIN_LLM_PROVIDER") or "").strip().lower()
        if env_provider in ("ollama", "openai_compat"):
            default_url = DEFAULT_OPENAI_COMPAT_BASE_URL if env_provider == "openai_compat" else DEFAULT_OLLAMA_BASE_URL
            env_url = validate_loopback_base_url(
                os.environ.get("FIN_LLM_BASE_URL") or default_url,
                provider=env_provider,
            )
            env_model = (os.environ.get("FIN_LLM_MODEL") or DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL
            return LlmSettings(provider=env_provider, base_url=env_url, model=env_model, timeout_seconds=15.0), "env"

        return stored, "vault"

    def get_settings_dto(self) -> dict[str, Any]:
        eff, source = self._effective_settings()
        return {
            "provider": eff.provider,
            "base_url": eff.base_url,
            "model": eff.model,
            "default_model": DEFAULT_LLM_MODEL,
            "timeout_seconds": eff.timeout_seconds,
            "source": source,
            "recommended_models": list(RECOMMENDED_LOCAL_MODELS),
        }

    def update_settings(
        self,
        *,
        provider: str,
        base_url: str | None = None,
        model: str | None = None,
        timeout_seconds: float = 15.0,
    ) -> dict[str, Any]:
        prov = (provider or "disabled").strip().lower()
        if prov not in VALID_LLM_PROVIDERS:
            raise ApiError("VALIDATION_ERROR", f"Unsupported LLM provider: {provider!r}", status_code=422)
        default_url = DEFAULT_OPENAI_COMPAT_BASE_URL if prov == "openai_compat" else DEFAULT_OLLAMA_BASE_URL
        clean_url = validate_loopback_base_url(base_url or default_url, provider=prov)
        clean_model = validate_model_name(model)
        clean_timeout = max(2.0, min(60.0, float(timeout_seconds)))

        new_cfg = LlmSettings(
            provider=prov,
            base_url=clean_url,
            model=clean_model,
            timeout_seconds=clean_timeout,
        )
        with self._lock:
            self._settings = new_cfg
            if self._state_file is not None:
                self._state_file.parent.mkdir(parents=True, exist_ok=True)
                self._state_file.write_text(
                    json.dumps(
                        {
                            "provider": new_cfg.provider,
                            "base_url": new_cfg.base_url,
                            "model": new_cfg.model,
                            "timeout_seconds": new_cfg.timeout_seconds,
                        },
                        indent=2,
                    ),
                    encoding="utf-8",
                )
                try:
                    os.chmod(self._state_file, 0o600)
                except OSError:
                    pass
        return self.get_settings_dto()

    def test_connection(
        self,
        *,
        provider: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
    ) -> dict[str, Any]:
        eff, _ = self._effective_settings()
        prov = (provider or eff.provider or "ollama").strip().lower()
        if prov == "disabled":
            prov = "ollama"
        if prov not in ("ollama", "openai_compat"):
            raise ApiError("VALIDATION_ERROR", f"Unsupported LLM provider: {prov!r}", status_code=422)
        default_url = DEFAULT_OPENAI_COMPAT_BASE_URL if prov == "openai_compat" else DEFAULT_OLLAMA_BASE_URL
        clean_url = validate_loopback_base_url(base_url or (eff.base_url if eff.provider == prov else default_url), provider=prov)
        clean_model = (model or eff.model or DEFAULT_LLM_MODEL).strip() or DEFAULT_LLM_MODEL

        probe_url = f"{clean_url}/api/tags" if prov == "ollama" else f"{clean_url.rstrip('/')}/models"
        allowed, reason = egress_monitor.check_outbound(probe_url, provider=prov, method="GET")
        if not allowed:
            return {
                "reachable": False,
                "inference_ok": False,
                "provider": prov,
                "base_url": clean_url,
                "model": clean_model,
                "installed_models": [],
                "model_available": False,
                "error": f"Blocked by privacy gate: {reason}",
                "install_hint": f"ollama pull {clean_model}",
                "resolution_action": "disable_offline_mode",
                "resolution_label": "Turn Off Strict Offline Mode",
            }

        ollama_cli = shutil.which("ollama") is not None
        unreach_action = ("restart_ollama" if ollama_cli else "install_ollama") if prov == "ollama" else "open_settings"
        unreach_label = ("Restart Local AI" if ollama_cli else "Install Ollama") if prov == "ollama" else "Check Local Server Settings"

        try:
            with httpx.Client(
                timeout=httpx.Timeout(connect=1.5, read=3.0, write=3.0, pool=1.5),
                follow_redirects=False,
            ) as client:
                resp = client.get(probe_url)
            egress_monitor.record_allowed(
                probe_url,
                provider=prov,
                method="GET",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                return {
                    "reachable": False,
                    "inference_ok": False,
                    "provider": prov,
                    "base_url": clean_url,
                    "model": clean_model,
                    "installed_models": [],
                    "model_available": False,
                    "error": f"Local endpoint returned HTTP {resp.status_code}.",
                    "install_hint": f"ollama pull {clean_model}" if prov == "ollama" else f"Load {clean_model} in your local server",
                    "resolution_action": unreach_action,
                    "resolution_label": unreach_label,
                }
            payload = resp.json() or {}
            if prov == "ollama":
                installed = [str(m.get("name")) for m in payload.get("models", []) if m.get("name")]
            else:
                installed = [str(m.get("id")) for m in payload.get("data", []) if m.get("id")]
            model_available = any(
                m == clean_model or m.split(":")[0] == clean_model.split(":")[0]
                for m in installed
            )
            if not model_available:
                return {
                    "reachable": True,
                    "inference_ok": False,
                    "provider": prov,
                    "base_url": clean_url,
                    "model": clean_model,
                    "installed_models": installed,
                    "model_available": False,
                    "error": None,
                    "install_hint": f"ollama pull {clean_model}" if prov == "ollama" else f"Load {clean_model} in your local server",
                    "resolution_action": "pull_model" if prov == "ollama" else "open_settings",
                    "resolution_label": f"Download {clean_model}" if prov == "ollama" else "Check Local Server Settings",
                }

            # Run lightweight 1-token inference probe to verify runner health
            if prov == "ollama":
                chat_url = f"{clean_url.rstrip('/')}/api/chat"
                chat_body: dict[str, Any] = {
                    "model": clean_model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "stream": False,
                    "options": {"num_predict": 1},
                }
            else:
                base = clean_url.rstrip("/")
                chat_url = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
                chat_body = {
                    "model": clean_model,
                    "messages": [{"role": "user", "content": "ping"}],
                    "max_tokens": 1,
                }

            inf_allowed, inf_reason = egress_monitor.check_outbound(chat_url, provider=prov, method="POST")
            if not inf_allowed:
                return {
                    "reachable": True,
                    "inference_ok": False,
                    "provider": prov,
                    "base_url": clean_url,
                    "model": clean_model,
                    "installed_models": installed,
                    "model_available": True,
                    "error": f"Blocked by privacy gate: {inf_reason}",
                    "install_hint": None,
                    "resolution_action": "disable_offline_mode",
                    "resolution_label": "Turn Off Strict Offline Mode",
                }

            try:
                with httpx.Client(
                    timeout=httpx.Timeout(connect=1.5, read=12.0, write=3.0, pool=1.5),
                    follow_redirects=False,
                ) as client:
                    inf_resp = client.post(chat_url, json=chat_body)
                egress_monitor.record_allowed(
                    chat_url,
                    provider=prov,
                    method="POST",
                    status_code=inf_resp.status_code,
                    bytes_received=len(inf_resp.content or b""),
                )
                if inf_resp.status_code != 200:
                    upstream_err = f"Inference probe returned HTTP {inf_resp.status_code}."
                    try:
                        err_data = inf_resp.json()
                        if isinstance(err_data, dict) and err_data.get("error"):
                            upstream_err = str(err_data["error"])
                    except Exception:
                        pass
                    self._set_last_error(upstream_err)
                    return {
                        "reachable": True,
                        "inference_ok": False,
                        "provider": prov,
                        "base_url": clean_url,
                        "model": clean_model,
                        "installed_models": installed,
                        "model_available": True,
                        "error": upstream_err,
                        "install_hint": None,
                        "resolution_action": "restart_ollama" if prov == "ollama" else "open_settings",
                        "resolution_label": "Restart Local AI" if prov == "ollama" else "Check Local Server Settings",
                    }
                self._set_last_error(None)
                return {
                    "reachable": True,
                    "inference_ok": True,
                    "provider": prov,
                    "base_url": clean_url,
                    "model": clean_model,
                    "installed_models": installed,
                    "model_available": True,
                    "error": None,
                    "install_hint": None,
                    "resolution_action": None,
                    "resolution_label": None,
                }
            except Exception as inf_exc:
                err_msg = str(inf_exc) or "Local inference probe failed."
                self._set_last_error(err_msg)
                return {
                    "reachable": True,
                    "inference_ok": False,
                    "provider": prov,
                    "base_url": clean_url,
                    "model": clean_model,
                    "installed_models": installed,
                    "model_available": True,
                    "error": err_msg,
                    "install_hint": None,
                    "resolution_action": "restart_ollama" if prov == "ollama" else "open_settings",
                    "resolution_label": "Restart Local AI" if prov == "ollama" else "Check Local Server Settings",
                }
        except Exception as exc:
            return {
                "reachable": False,
                "inference_ok": False,
                "provider": prov,
                "base_url": clean_url,
                "model": clean_model,
                "installed_models": [],
                "model_available": False,
                "error": str(exc) or "Could not connect to loopback LLM server.",
                "install_hint": f"ollama pull {clean_model}" if prov == "ollama" else f"Start local server on {clean_url}",
                "resolution_action": unreach_action,
                "resolution_label": unreach_label,
            }

    def restart_local_ollama(self, settings: Any) -> dict[str, Any]:
        """Safely restart local Ollama daemon (shell=False, local deployment_mode only) and verify inference."""
        if getattr(settings, "deployment_mode", "local") != "local":
            raise ApiError(
                "FORBIDDEN",
                "Restarting local Ollama is only permitted in local deployment mode.",
                status_code=403,
            )

        ollama_bin = shutil.which("ollama")
        if not ollama_bin:
            status = self.test_connection(provider="ollama")
            return {
                "restarted": False,
                "status": status,
                "message": "Ollama CLI not found on PATH. Please install Ollama first.",
            }

        try:
            subprocess.run(
                ["pkill", "-f", "ollama serve"],
                shell=False,
                check=False,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=3.0,
            )
        except Exception:
            pass

        try:
            subprocess.Popen(
                [ollama_bin, "serve"],
                shell=False,
                start_new_session=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception as exc:
            status = self.test_connection(provider="ollama")
            return {
                "restarted": False,
                "status": status,
                "message": f"Failed to launch local Ollama: {exc}",
            }

        # Poll loopback /api/tags up to 8s for startup
        deadline = time.monotonic() + 8.0
        tags_url = f"{DEFAULT_OLLAMA_BASE_URL}/api/tags"
        while time.monotonic() < deadline:
            try:
                with httpx.Client(
                    timeout=httpx.Timeout(connect=0.5, read=1.0, write=1.0, pool=0.5),
                    follow_redirects=False,
                ) as client:
                    r = client.get(tags_url)
                if r.status_code == 200:
                    break
            except Exception:
                pass
            time.sleep(0.35)

        status = self.test_connection(provider="ollama")
        ok = bool(status.get("reachable") and status.get("inference_ok"))
        return {
            "restarted": ok,
            "status": status,
            "message": (
                "Local Ollama restarted and inference verified."
                if ok
                else (status.get("error") or "Local Ollama restarted, but inference check did not pass.")
            ),
        }

    def discover_local_runtimes(self) -> dict[str, Any]:
        """Auto-detect local Ollama or LM Studio/OpenAI-compatible runtimes on loopback."""
        ollama_cli = shutil.which("ollama") is not None
        candidates: tuple[tuple[str, str], ...] = (
            ("ollama", DEFAULT_OLLAMA_BASE_URL),
            ("openai_compat", DEFAULT_OPENAI_COMPAT_BASE_URL),
        )
        for prov, base_url in candidates:
            probe = self.test_connection(provider=prov, base_url=base_url, model=DEFAULT_LLM_MODEL)
            if probe["reachable"]:
                return {
                    "reachable": True,
                    "detected_provider": prov,
                    "detected_base_url": base_url,
                    "ollama_cli_installed": ollama_cli,
                    "installed_models": probe["installed_models"],
                    "recommended_models": list(RECOMMENDED_LOCAL_MODELS),
                }
        return {
            "reachable": False,
            "detected_provider": None,
            "detected_base_url": None,
            "ollama_cli_installed": ollama_cli,
            "installed_models": [],
            "recommended_models": list(RECOMMENDED_LOCAL_MODELS),
        }

    def get_pull_status(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._pull_state)

    def _run_ollama_pull(self, endpoint: str, model: str) -> None:
        try:
            with httpx.Client(timeout=300.0, follow_redirects=False) as client:
                with client.stream("POST", endpoint, json={"name": model, "stream": True}) as resp:
                    egress_monitor.record_allowed(
                        endpoint,
                        provider="ollama",
                        method="POST",
                        status_code=resp.status_code,
                        bytes_received=0,
                    )
                    if resp.status_code != 200:
                        with self._lock:
                            self._pull_state = {
                                "status": "error",
                                "model": model,
                                "progress_pct": 0,
                                "detail": "",
                                "error": f"Ollama returned HTTP {resp.status_code} while pulling {model}.",
                            }
                        return
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        try:
                            evt = json.loads(line)
                        except Exception:
                            continue
                        if evt.get("error"):
                            with self._lock:
                                self._pull_state = {
                                    "status": "error",
                                    "model": model,
                                    "progress_pct": 0,
                                    "detail": "",
                                    "error": str(evt["error"]),
                                }
                            return
                        status_txt = str(evt.get("status") or "downloading")
                        total = int(evt.get("total") or 0)
                        completed = int(evt.get("completed") or 0)
                        pct = int(min(99, round((completed / total) * 100))) if total > 0 else 5
                        if status_txt.lower() == "success":
                            pct = 100
                        with self._lock:
                            self._pull_state = {
                                "status": "completed" if pct == 100 else "pulling",
                                "model": model,
                                "progress_pct": pct,
                                "detail": status_txt,
                                "error": None,
                            }
            with self._lock:
                if self._pull_state.get("status") == "pulling":
                    self._pull_state = {
                        "status": "completed",
                        "model": model,
                        "progress_pct": 100,
                        "detail": "Ready",
                        "error": None,
                    }
        except Exception as exc:
            with self._lock:
                self._pull_state = {
                    "status": "error",
                    "model": model,
                    "progress_pct": 0,
                    "detail": "",
                    "error": str(exc) or "Could not download model from local Ollama server.",
                }

    def start_model_pull(self, *, model: str, base_url: str | None = None, background: bool = True) -> dict[str, Any]:
        """Pull an Ollama model over loopback `/api/pull` with live progress tracking."""
        clean_model = validate_model_name(model)
        eff, _ = self._effective_settings()
        clean_url = validate_loopback_base_url(
            base_url or (eff.base_url if eff.provider == "ollama" else DEFAULT_OLLAMA_BASE_URL),
            provider="ollama",
        )
        endpoint = f"{clean_url.rstrip('/')}/api/pull"
        allowed, reason = egress_monitor.check_outbound(endpoint, provider="ollama", method="POST")
        if not allowed:
            raise ApiError("FORBIDDEN", f"Blocked by privacy gate: {reason}", status_code=403)

        with self._lock:
            if self._pull_state.get("status") == "pulling":
                return dict(self._pull_state)
            self._pull_state = {
                "status": "pulling",
                "model": clean_model,
                "progress_pct": 0,
                "detail": "Starting download…",
                "error": None,
            }

        if background:
            t = threading.Thread(target=self._run_ollama_pull, args=(endpoint, clean_model), daemon=True)
            t.start()
        else:
            self._run_ollama_pull(endpoint, clean_model)
        return self.get_pull_status()

    def generate_rag_answer(self, *, query: str, citations: list[dict[str, Any]]) -> str | None:
        """Synthesize a concise local RAG answer from excerpts when a local LLM is configured."""
        eff, _ = self._effective_settings()
        if eff.provider == "disabled" or not eff.model:
            return None

        ctx_lines = "\n".join(f"- [{c.get('citation_label') or c['title']}] {c['snippet']}" for c in citations)
        prompt = f"Answer concisely using only these local vault excerpts:\n{ctx_lines}\n\nQuestion: {query}"

        if eff.provider == "ollama":
            endpoint = f"{eff.base_url.rstrip('/')}/api/generate"
            body: dict[str, Any] = {"model": eff.model, "prompt": prompt, "stream": False}
            provider_tag = "ollama"
        elif eff.provider == "openai_compat":
            base = eff.base_url.rstrip("/")
            endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
            body = {
                "model": eff.model,
                "messages": [
                    {
                        "role": "system",
                        "content": "You are a concise, read-only local financial document assistant. Answer strictly using the provided excerpts.",
                    },
                    {"role": "user", "content": prompt},
                ],
                "temperature": 0.1,
            }
            provider_tag = "openai_compat"
        else:
            return None

        allowed, _reason = egress_monitor.check_outbound(endpoint, provider=provider_tag, method="POST")
        if not allowed:
            return None

        try:
            with httpx.Client(
                timeout=httpx.Timeout(connect=1.5, read=eff.timeout_seconds, write=5.0, pool=1.5),
                follow_redirects=False,
            ) as client:
                resp = client.post(endpoint, json=body)
            egress_monitor.record_allowed(
                endpoint,
                provider=provider_tag,
                method="POST",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                return None
            data = resp.json() or {}
            if eff.provider == "ollama":
                text = str(data.get("response") or "").strip()
            else:
                choices = data.get("choices") or []
                msg = (choices[0] or {}).get("message") if choices else {}
                text = str((msg or {}).get("content") or "").strip()
            return text or None
        except Exception:
            return None

    def generate_chat_answer(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        timeout_seconds: float | None = None,
    ) -> tuple[str, str, str] | None:
        """Run multi-turn local chat synthesis over Ollama /api/chat or OpenAI-compat /chat/completions."""
        eff, _ = self._effective_settings()
        if eff.provider == "disabled" or not eff.model:
            self._set_last_error("Local AI is disabled in Settings.")
            return None

        try:
            clean_url = validate_loopback_base_url(eff.base_url, provider=eff.provider)
        except Exception as exc:
            self._set_last_error(f"Invalid loopback LLM URL: {exc}")
            return None

        chat_messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for m in messages:
            role = str(m.get("role") or "user").strip().lower()
            if role not in ("user", "assistant", "system"):
                role = "user"
            content = str(m.get("content") or "").strip()
            if content:
                chat_messages.append({"role": role, "content": content})

        if eff.provider == "ollama":
            endpoint = f"{clean_url.rstrip('/')}/api/chat"
            body: dict[str, Any] = {
                "model": eff.model,
                "messages": chat_messages,
                "stream": False,
                "think": False,
                "keep_alive": "15m",
                "options": {"num_ctx": 24576, "num_predict": 2048, "temperature": 0.25},
            }
            provider_tag = "ollama"
        elif eff.provider == "openai_compat":
            base = clean_url.rstrip("/")
            endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
            body = {
                "model": eff.model,
                "messages": chat_messages,
                "temperature": 0.2,
            }
            provider_tag = "openai_compat"
        else:
            self._set_last_error(f"Unsupported LLM provider: {eff.provider}")
            return None

        allowed, reason = egress_monitor.check_outbound(endpoint, provider=provider_tag, method="POST")
        if not allowed:
            self._set_last_error(f"Blocked by privacy gate: {reason}")
            return None

        read_timeout = max(float(timeout_seconds if timeout_seconds is not None else eff.timeout_seconds), 90.0)
        try:
            with httpx.Client(
                timeout=httpx.Timeout(connect=1.5, read=read_timeout, write=5.0, pool=1.5),
                follow_redirects=False,
            ) as client:
                resp = client.post(endpoint, json=body)
            egress_monitor.record_allowed(
                endpoint,
                provider=provider_tag,
                method="POST",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                detail = ""
                try:
                    err_json = resp.json()
                    if isinstance(err_json, dict) and err_json.get("error"):
                        detail = f" — {err_json['error']}"
                except Exception:
                    pass
                self._set_last_error(f"Local LLM HTTP {resp.status_code}{detail}")
                return None
            data = resp.json() or {}
            if eff.provider == "ollama":
                msg = data.get("message") or {}
                text = str(msg.get("content") or "").strip()
                thinking_text = str(msg.get("thinking") or "").strip()
                if not text and thinking_text:
                    logger.warning(
                        "Ollama model %s emitted %d chars of thinking without content despite think=False.",
                        eff.model,
                        len(thinking_text),
                    )
            else:
                choices = data.get("choices") or []
                msg = (choices[0] or {}).get("message") if choices else {}
                text = str((msg or {}).get("content") or "").strip()
            if not text:
                self._set_last_error("Local LLM returned an empty response.")
                return None
            self._set_last_error(None)
            return (text, eff.model, eff.provider)
        except httpx.TimeoutException:
            self._set_last_error(f"Local LLM timed out after {int(read_timeout)}s ({eff.model}).")
            return None
        except Exception as exc:
            self._set_last_error(f"Local LLM unreachable ({type(exc).__name__}: {exc})")
            return None

    def stream_chat_answer(
        self,
        *,
        system_prompt: str,
        messages: list[dict[str, str]],
        timeout_seconds: float | None = None,
    ) -> Iterator[tuple[str, str, str]]:
        """Stream multi-turn local chat deltas (delta_text, model, provider) over Ollama or OpenAI-compat."""
        eff, _ = self._effective_settings()
        if eff.provider == "disabled" or not eff.model:
            self._set_last_error("Local AI is disabled in Settings.")
            return

        try:
            clean_url = validate_loopback_base_url(eff.base_url, provider=eff.provider)
        except Exception as exc:
            self._set_last_error(f"Invalid loopback LLM URL: {exc}")
            return

        chat_messages: list[dict[str, str]] = [{"role": "system", "content": system_prompt}]
        for m in messages:
            role = str(m.get("role") or "user").strip().lower()
            if role not in ("user", "assistant", "system"):
                role = "user"
            content = str(m.get("content") or "").strip()
            if content:
                chat_messages.append({"role": role, "content": content})

        if eff.provider == "ollama":
            endpoint = f"{clean_url.rstrip('/')}/api/chat"
            body: dict[str, Any] = {
                "model": eff.model,
                "messages": chat_messages,
                "stream": True,
                "think": False,
                "keep_alive": "15m",
                "options": {"num_ctx": 24576, "num_predict": 2048, "temperature": 0.25},
            }
            provider_tag = "ollama"
        elif eff.provider == "openai_compat":
            base = clean_url.rstrip("/")
            endpoint = f"{base}/chat/completions" if base.endswith("/v1") else f"{base}/v1/chat/completions"
            body = {
                "model": eff.model,
                "messages": chat_messages,
                "temperature": 0.25,
                "max_tokens": 1200,
                "stream": True,
            }
            provider_tag = "openai_compat"
        else:
            self._set_last_error(f"Unsupported LLM provider: {eff.provider}")
            return

        allowed, reason = egress_monitor.check_outbound(endpoint, provider=provider_tag, method="POST")
        if not allowed:
            self._set_last_error(f"Blocked by privacy gate: {reason}")
            return

        read_timeout = max(float(timeout_seconds if timeout_seconds is not None else eff.timeout_seconds), 90.0)
        yielded_any = False
        thinking_chars_seen = 0
        bytes_seen = 0
        try:
            with httpx.Client(
                timeout=httpx.Timeout(connect=1.5, read=read_timeout, write=5.0, pool=1.5),
                follow_redirects=False,
            ) as client:
                with client.stream("POST", endpoint, json=body) as resp:
                    status_code = resp.status_code
                    if status_code != 200:
                        raw_err = resp.read()
                        bytes_seen = len(raw_err or b"")
                        egress_monitor.record_allowed(
                            endpoint,
                            provider=provider_tag,
                            method="POST",
                            status_code=status_code,
                            bytes_received=bytes_seen,
                        )
                        detail = ""
                        try:
                            err_json = json.loads(raw_err.decode("utf-8", errors="replace"))
                            if isinstance(err_json, dict) and err_json.get("error"):
                                detail = f" — {err_json['error']}"
                        except Exception:
                            pass
                        self._set_last_error(f"Local LLM HTTP {status_code}{detail}")
                        return

                    for line in resp.iter_lines():
                        if not line:
                            continue
                        bytes_seen += len(line.encode("utf-8", errors="ignore"))
                        if eff.provider == "ollama":
                            try:
                                obj = json.loads(line)
                            except Exception:
                                continue
                            if not isinstance(obj, dict):
                                continue
                            if obj.get("error"):
                                self._set_last_error(str(obj["error"]))
                                return
                            msg = obj.get("message") or {}
                            thinking_delta = str(msg.get("thinking") or "")
                            if thinking_delta:
                                thinking_chars_seen += len(thinking_delta)
                            delta = str(msg.get("content") or "")
                            if delta:
                                yielded_any = True
                                yield (delta, eff.model, eff.provider)
                            if obj.get("done") is True:
                                break
                        else:
                            s_line = line.strip()
                            if not s_line.startswith("data:"):
                                continue
                            payload_str = s_line[5:].strip()
                            if payload_str == "[DONE]":
                                break
                            try:
                                obj = json.loads(payload_str)
                            except Exception:
                                continue
                            choices = obj.get("choices") or []
                            delta_obj = (choices[0] or {}).get("delta") if choices else {}
                            delta = str((delta_obj or {}).get("content") or "")
                            if delta:
                                yielded_any = True
                                yield (delta, eff.model, eff.provider)

            egress_monitor.record_allowed(
                endpoint,
                provider=provider_tag,
                method="POST",
                status_code=200,
                bytes_received=bytes_seen,
            )
            if yielded_any:
                self._set_last_error(None)
            else:
                if thinking_chars_seen > 0:
                    logger.warning(
                        "Ollama stream for %s emitted %d chars of thinking without content despite think=False.",
                        eff.model,
                        thinking_chars_seen,
                    )
                self._set_last_error("Local LLM returned an empty response.")
        except httpx.TimeoutException:
            self._set_last_error(f"Local LLM timed out after {int(read_timeout)}s ({eff.model}).")
        except Exception as exc:
            self._set_last_error(f"Local LLM unreachable ({type(exc).__name__}: {exc})")


llm_manager = LocalLlmManager()
