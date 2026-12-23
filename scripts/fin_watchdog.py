#!/usr/bin/env python3
"""Self-Healing Server Watchdog, Blue-Green Zero-Downtime Proxy & Live Smoke QA CLI for Fin (v3.24.0, stdlib-only).

Runs a lightweight stdlib asyncio L4 TCP proxy on `--host:--port` (default `0.0.0.0:8420`)
forwarding transparently to an active internal loopback slot (`blue = port + 1`,
`green = port + 2`). Handles `SIGHUP` (and `--reload`) for zero-downtime blue-green
graceful releases with automatic rollback if standby fails health checks, monitors
local Ollama, and writes zero-PII atomic telemetry to `~/.local/share/fin/watchdog.json`
(or `FIN_WATCHDOG_STATE_PATH`).
"""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import http.client
import json
import os
import shutil
import signal
import subprocess
import sys
import threading
import time
from datetime import datetime, UTC
from pathlib import Path
from typing import Any

BACKOFF_SCHEDULE_SECONDS: tuple[int, ...] = (1, 2, 5, 10, 30)
HEALTHY_RESET_SECONDS = 60.0
STARTUP_GRACE_SECONDS = 15.0
MAX_CONSECUTIVE_HEALTH_FAILS = 3
OLLAMA_RECOVERY_COOLDOWN_SECONDS = 60.0
MAX_RECENT_EVENTS = 20
RELOAD_HEALTH_TIMEOUT_SECONDS = 25.0
RELOAD_HEALTH_POLL_SECONDS = 0.25
RELOAD_DRAIN_TIMEOUT_SECONDS = 10.0


def utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


def default_state_path() -> Path:
    env_path = os.environ.get("FIN_WATCHDOG_STATE_PATH", "").strip()
    if env_path:
        return Path(env_path).expanduser()
    return Path.home() / ".local" / "share" / "fin" / "watchdog.json"


def compute_backoff_seconds(consecutive_failures: int) -> int:
    """Return exponential backoff delay in seconds: 1s -> 2s -> 5s -> 10s -> 30s."""
    idx = max(0, min(len(BACKOFF_SCHEDULE_SECONDS) - 1, int(consecutive_failures) - 1))
    return BACKOFF_SCHEDULE_SECONDS[idx]


def count_restarts_last_hour(restart_timestamps: list[float], now_ts: float) -> int:
    cutoff = float(now_ts) - 3600.0
    return sum(1 for ts in restart_timestamps if ts >= cutoff)


def write_state_atomic(state_path: Path, payload: dict[str, Any]) -> None:
    """Atomically persist zero-PII watchdog telemetry JSON via tmp file + os.replace."""
    state_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = state_path.with_suffix(state_path.suffix + ".tmp")
    tmp_path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp_path, state_path)


def probe_http(
    host: str,
    port: int,
    path: str,
    *,
    timeout: float = 5.0,
    headers: dict[str, str] | None = None,
) -> tuple[int | None, bytes, int]:
    """Perform a single local HTTP GET probe. Returns (status_code_or_None, body_bytes, elapsed_ms)."""
    t0 = time.monotonic()
    conn: http.client.HTTPConnection | None = None
    try:
        conn = http.client.HTTPConnection(host, port, timeout=timeout)
        conn.request("GET", path, headers=headers or {})
        resp = conn.getresponse()
        body = resp.read()
        elapsed_ms = int(round((time.monotonic() - t0) * 1000.0))
        return resp.status, body, elapsed_ms
    except Exception:
        elapsed_ms = int(round((time.monotonic() - t0) * 1000.0))
        return None, b"", elapsed_ms
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass


def run_check_once(port: int, *, ts_host: str = "pro.stingray-alkaline.ts.net") -> int:
    """Run live smoke QA checks against running Fin server + Ollama; print JSON summary and exit 0/1."""
    checks: list[dict[str, Any]] = []

    def _record(name: str, ok: bool, status: int | None, detail: str = "") -> None:
        checks.append({"name": name, "ok": ok, "status": status, "detail": detail})

    st, _b, ms = probe_http("127.0.0.1", port, "/api/v1/health", timeout=5.0)
    _record("health_localhost", st == 200, st, f"{ms}ms")

    st, _b, _ms = probe_http("127.0.0.1", port, "/api/v1/health", timeout=5.0, headers={"Host": ts_host})
    _record("host_tailscale_allowed", st == 200, st, ts_host)

    st, _b, _ms = probe_http("127.0.0.1", port, "/api/v1/health", timeout=5.0, headers={"Host": "evil.example.com"})
    _record("host_evil_rejected", st == 403, st, "evil.example.com")

    st, body, _ms = probe_http("127.0.0.1", port, "/api/v1/system/watchdog", timeout=5.0)
    pdfium_clean = False
    if st == 200 and body:
        try:
            wd_json = json.loads(body.decode("utf-8"))
            pdfium_clean = wd_json.get("in_process_pdfium_loaded") is False
        except Exception:
            pdfium_clean = False
    _record("watchdog_no_in_process_pdfium", st == 200 and pdfium_clean, st, f"pdfium_clean={pdfium_clean}")

    st, _b, _ms = probe_http("127.0.0.1", port, "/", timeout=5.0)
    _record("root_spa", st == 200, st)

    st, _b, _ms = probe_http("127.0.0.1", port, "/api/v1/vault/users", timeout=5.0)
    _record("vault_users", st == 200, st)

    st, _b, _ms = probe_http("127.0.0.1", port, "/api/v1/auth/csrf", timeout=5.0)
    _record("auth_csrf", st == 200, st)

    st, _b, _ms = probe_http("127.0.0.1", 11434, "/api/tags", timeout=3.0)
    _record("ollama_tags", st == 200, st)

    all_ok = all(c["ok"] for c in checks)
    print(json.dumps({"ok": all_ok, "port": port, "checks": checks}, indent=2))
    return 0 if all_ok else 1


def run_reload_command(state_path: Path, port: int, *, timeout: float = 25.0) -> int:
    """Trigger a zero-downtime blue-green reload via SIGHUP to the running watchdog."""
    if not state_path.exists():
        print(json.dumps({"ok": False, "error": f"Watchdog state file not found: {state_path}"}))
        return 1
    try:
        before = json.loads(state_path.read_text(encoding="utf-8"))
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"Failed to read watchdog state: {exc}"}))
        return 1

    wd_pid = int(before.get("watchdog_pid") or 0)
    prev_reload_count = int(before.get("reload_count") or 0)
    if wd_pid <= 0:
        print(json.dumps({"ok": False, "error": "Invalid watchdog_pid in state file"}))
        return 1

    try:
        os.kill(wd_pid, signal.SIGHUP)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"Failed to send SIGHUP to pid {wd_pid}: {exc}"}))
        return 1

    deadline = time.monotonic() + float(timeout)
    while time.monotonic() < deadline:
        time.sleep(0.25)
        try:
            after = json.loads(state_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        new_count = int(after.get("reload_count") or 0)
        if new_count > prev_reload_count:
            st, _b, ms = probe_http("127.0.0.1", port, "/api/v1/health", timeout=5.0)
            ok = st == 200
            print(
                json.dumps(
                    {
                        "ok": ok,
                        "watchdog_pid": wd_pid,
                        "active_slot": after.get("active_slot"),
                        "active_backend_port": after.get("active_backend_port"),
                        "reload_count": new_count,
                        "last_reload_at": after.get("last_reload_at"),
                        "health_status": st,
                        "health_ms": ms,
                    },
                    indent=2,
                )
            )
            return 0 if ok else 1

    print(
        json.dumps(
            {
                "ok": False,
                "error": "Timed out waiting for reload_count to increment",
                "watchdog_pid": wd_pid,
                "reload_count": prev_reload_count,
            },
            indent=2,
        )
    )
    return 1


def _terminate_child(proc: subprocess.Popen[Any] | None, *, grace_seconds: float = 5.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        proc.terminate()
    except Exception:
        return
    deadline = time.monotonic() + grace_seconds
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            return
        time.sleep(0.1)
    try:
        proc.kill()
        proc.wait(timeout=2.0)
    except Exception:
        pass


def _resolve_backend_cwd() -> Path:
    script_dir = Path(__file__).resolve().parent
    candidate = script_dir.parent / "backend"
    if candidate.is_dir() and (candidate / "app").is_dir():
        return candidate
    if (Path.cwd() / "app").is_dir():
        return Path.cwd()
    return Path.cwd()


class BlueGreenTCPProxy:
    """Zero-dependency stdlib asyncio L4 TCP proxy forwarding to the active loopback backend port."""

    def __init__(self, listen_host: str, listen_port: int, initial_backend_port: int) -> None:
        self.listen_host = listen_host
        self.listen_port = int(listen_port)
        self._lock = threading.Lock()
        self._active_backend_port = int(initial_backend_port)
        self._active_conns: dict[int, int] = {}
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: asyncio.AbstractServer | None = None
        self._thread: threading.Thread | None = None
        self._ready = threading.Event()
        self._start_error: BaseException | None = None

    @property
    def active_backend_port(self) -> int:
        with self._lock:
            return self._active_backend_port

    def set_backend_port(self, port: int) -> None:
        with self._lock:
            self._active_backend_port = int(port)

    def active_connections(self, port: int) -> int:
        with self._lock:
            return int(self._active_conns.get(int(port), 0))

    def _inc_conn(self, port: int) -> None:
        with self._lock:
            self._active_conns[port] = self._active_conns.get(port, 0) + 1

    def _dec_conn(self, port: int) -> None:
        with self._lock:
            cur = self._active_conns.get(port, 0)
            if cur <= 1:
                self._active_conns.pop(port, None)
            else:
                self._active_conns[port] = cur - 1

    async def _pipe(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while True:
                data = await reader.read(65536)
                if not data:
                    break
                writer.write(data)
                await writer.drain()
        except Exception:
            pass
        finally:
            with contextlib.suppress(Exception):
                if writer.can_write_eof():
                    writer.write_eof()

    async def _handle_client(
        self,
        client_reader: asyncio.StreamReader,
        client_writer: asyncio.StreamWriter,
    ) -> None:
        target_port = self.active_backend_port
        self._inc_conn(target_port)
        upstream_writer: asyncio.StreamWriter | None = None
        try:
            upstream_reader, upstream_writer = await asyncio.wait_for(
                asyncio.open_connection("127.0.0.1", target_port),
                timeout=5.0,
            )
            t1 = asyncio.create_task(self._pipe(client_reader, upstream_writer))
            t2 = asyncio.create_task(self._pipe(upstream_reader, client_writer))
            await asyncio.gather(t1, t2, return_exceptions=True)
        except Exception:
            pass
        finally:
            self._dec_conn(target_port)
            for w in (upstream_writer, client_writer):
                if w is not None:
                    with contextlib.suppress(Exception):
                        w.close()

    def _run_loop(self) -> None:
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self._loop = loop
        try:
            self._server = loop.run_until_complete(
                asyncio.start_server(self._handle_client, self.listen_host, self.listen_port, reuse_address=True)
            )
            self._ready.set()
            loop.run_forever()
        except BaseException as exc:
            self._start_error = exc
            self._ready.set()
        finally:
            if self._server is not None:
                self._server.close()
                with contextlib.suppress(Exception):
                    loop.run_until_complete(self._server.wait_closed())
            with contextlib.suppress(Exception):
                loop.close()

    def start(self, timeout: float = 5.0) -> None:
        self._thread = threading.Thread(target=self._run_loop, name="fin-bluegreen-proxy", daemon=True)
        self._thread.start()
        if not self._ready.wait(timeout=timeout):
            raise RuntimeError("Timed out starting BlueGreenTCPProxy")
        if self._start_error is not None:
            raise self._start_error

    def stop(self) -> None:
        loop = self._loop
        if loop is not None and loop.is_running():
            loop.call_soon_threadsafe(loop.stop)
        if self._thread is not None:
            self._thread.join(timeout=3.0)


class FinWatchdog:
    """Stateful blue-green zero-downtime supervisor loop for Fin uvicorn + optional Ollama companion."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        interval: float,
        watch_ollama: bool,
        state_path: Path,
        backend_cwd: Path | None = None,
    ) -> None:
        self.host = host
        self.port = int(port)
        self.blue_port = self.port + 1
        self.green_port = self.port + 2
        self.active_slot = "blue"
        self.active_backend_port = self.blue_port
        self.interval = max(2.0, float(interval))
        self.watch_ollama = bool(watch_ollama)
        self.state_path = state_path
        self.backend_cwd = backend_cwd or _resolve_backend_cwd()

        self.started_at = utc_now_iso()
        self.restart_count = 0
        self.restart_timestamps: list[float] = []
        self.reload_count = 0
        self.last_reload_at: str | None = None
        self.consecutive_failures = 0
        self.consecutive_health_fails = 0
        self.last_exit_code: int | None = None
        self.healthy = False
        self.last_probe_ms: int | None = None
        self.ollama_healthy: bool | None = None
        self.last_ollama_recovery_ts = 0.0
        self.recent_events: list[dict[str, Any]] = []
        self.child: subprocess.Popen[Any] | None = None
        self.child_started_mono = 0.0
        self._stop_requested = False
        self._reload_requested = False
        self.proxy: BlueGreenTCPProxy | None = None

    def _standby_slot_and_port(self) -> tuple[str, int]:
        if self.active_slot == "blue":
            return "green", self.green_port
        return "blue", self.blue_port

    def record_event(self, kind: str, detail: str) -> None:
        self.recent_events.append({"at": utc_now_iso(), "kind": kind, "detail": detail[:200]})
        if len(self.recent_events) > MAX_RECENT_EVENTS:
            self.recent_events = self.recent_events[-MAX_RECENT_EVENTS:]

    def build_state_payload(self, now_ts: float | None = None) -> dict[str, Any]:
        ts = time.time() if now_ts is None else now_ts
        return {
            "supervised": True,
            "zero_downtime_proxy": True,
            "watchdog_pid": os.getpid(),
            "server_pid": self.child.pid if (self.child is not None and self.child.poll() is None) else None,
            "host": self.host,
            "port": self.port,
            "active_slot": self.active_slot,
            "active_backend_port": self.active_backend_port,
            "reload_count": self.reload_count,
            "last_reload_at": self.last_reload_at,
            "started_at": self.started_at,
            "last_heartbeat_at": utc_now_iso(),
            "healthy": self.healthy,
            "last_probe_ms": self.last_probe_ms,
            "restart_count": self.restart_count,
            "restarts_last_hour": count_restarts_last_hour(self.restart_timestamps, ts),
            "last_exit_code": self.last_exit_code,
            "ollama_healthy": self.ollama_healthy,
            "recent_events": list(self.recent_events),
        }

    def persist_state(self) -> None:
        try:
            write_state_atomic(self.state_path, self.build_state_payload())
        except Exception:
            pass

    def _spawn_uvicorn_on_port(self, backend_port: int) -> subprocess.Popen[Any]:
        cmd = [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(backend_port),
            "--timeout-graceful-shutdown",
            "15",
        ]
        return subprocess.Popen(cmd, cwd=str(self.backend_cwd))  # noqa: S603

    def spawn_server(self) -> None:
        self.child = self._spawn_uvicorn_on_port(self.active_backend_port)
        self.child_started_mono = time.monotonic()
        self.consecutive_health_fails = 0
        if self.proxy is not None:
            self.proxy.set_backend_port(self.active_backend_port)
        self.record_event(
            "spawn",
            f"Started uvicorn pid={self.child.pid} on slot={self.active_slot} (127.0.0.1:{self.active_backend_port})",
        )
        self.persist_state()

    def perform_graceful_reload(
        self,
        *,
        health_timeout: float = RELOAD_HEALTH_TIMEOUT_SECONDS,
        poll_interval: float = RELOAD_HEALTH_POLL_SECONDS,
        drain_timeout: float = RELOAD_DRAIN_TIMEOUT_SECONDS,
    ) -> bool:
        """Zero-downtime blue-green reload: start standby, verify health, flip proxy, drain & stop old."""
        standby_slot, standby_port = self._standby_slot_and_port()
        old_slot = self.active_slot
        old_port = self.active_backend_port
        old_child = self.child

        self.record_event("reload_start", f"Spawning standby slot={standby_slot} on 127.0.0.1:{standby_port}")
        self.persist_state()
        standby_proc = self._spawn_uvicorn_on_port(standby_port)

        deadline = time.monotonic() + float(health_timeout)
        standby_ok = False
        while time.monotonic() < deadline:
            if standby_proc.poll() is not None:
                break
            st, _b, _ms = probe_http("127.0.0.1", standby_port, "/api/v1/health", timeout=2.0)
            if st == 200:
                standby_ok = True
                break
            time.sleep(poll_interval)

        if not standby_ok:
            _terminate_child(standby_proc, grace_seconds=3.0)
            self.record_event(
                "reload_aborted",
                f"Standby slot={standby_slot} (127.0.0.1:{standby_port}) failed health check; keeping {old_slot} active",
            )
            self.persist_state()
            return False

        # Atomic cutover: all new connections immediately route to standby
        self.active_slot = standby_slot
        self.active_backend_port = standby_port
        self.child = standby_proc
        self.child_started_mono = time.monotonic()
        self.consecutive_health_fails = 0
        self.healthy = True
        self.reload_count += 1
        self.last_reload_at = utc_now_iso()
        if self.proxy is not None:
            self.proxy.set_backend_port(standby_port)
        self.record_event(
            "reload_complete",
            f"Flipped active_slot {old_slot}->{standby_slot} (127.0.0.1:{standby_port}, pid={standby_proc.pid})",
        )
        self.persist_state()

        # Drain existing connections on the old slot before terminating old uvicorn
        if self.proxy is not None:
            drain_deadline = time.monotonic() + float(drain_timeout)
            while time.monotonic() < drain_deadline:
                if self.proxy.active_connections(old_port) <= 0:
                    break
                time.sleep(0.1)

        _terminate_child(old_child, grace_seconds=15.0)
        return True

    def handle_child_exit(self, exit_code: int, *, now_ts: float | None = None) -> int:
        """Record crash exit and return backoff delay in seconds before next restart."""
        ts = time.time() if now_ts is None else now_ts
        self.last_exit_code = int(exit_code)
        self.healthy = False
        self.restart_count += 1
        self.restart_timestamps.append(ts)
        # Keep only last 24h of timestamps in memory
        self.restart_timestamps = [t for t in self.restart_timestamps if t >= ts - 86400.0]
        self.consecutive_failures += 1
        delay = compute_backoff_seconds(self.consecutive_failures)
        self.record_event("crash_restart", f"Child exited with code {exit_code}; restarting in {delay}s")
        self.persist_state()
        return delay

    def check_ollama(self) -> None:
        if not self.watch_ollama:
            return
        st, _b, _ms = probe_http("127.0.0.1", 11434, "/api/tags", timeout=3.0)
        if st == 200:
            self.ollama_healthy = True
            return
        self.ollama_healthy = False
        now_mono = time.monotonic()
        if (now_mono - self.last_ollama_recovery_ts) >= OLLAMA_RECOVERY_COOLDOWN_SECONDS:
            ollama_bin = shutil.which("ollama")
            if ollama_bin:
                self.last_ollama_recovery_ts = now_mono
                try:
                    subprocess.Popen(  # noqa: S603
                        [ollama_bin, "serve"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        start_new_session=True,
                    )
                    self.record_event("ollama_recovery", "Attempted `ollama serve` recovery")
                except Exception as exc:
                    self.record_event("ollama_recovery_failed", f"{type(exc).__name__}")

    def run(self) -> int:
        def _on_stop_signal(signum: int, _frame: Any) -> None:
            self._stop_requested = True
            self.record_event("shutdown", f"Received signal {signum}; stopping child cleanly")

        def _on_reload_signal(_signum: int, _frame: Any) -> None:
            self._reload_requested = True

        signal.signal(signal.SIGTERM, _on_stop_signal)
        signal.signal(signal.SIGINT, _on_stop_signal)
        if hasattr(signal, "SIGHUP"):
            signal.signal(signal.SIGHUP, _on_reload_signal)

        self.proxy = BlueGreenTCPProxy(self.host, self.port, self.active_backend_port)
        self.proxy.start()
        self.spawn_server()
        next_probe_mono = time.monotonic() + min(self.interval, 5.0)

        try:
            while not self._stop_requested:
                if self._reload_requested:
                    self._reload_requested = False
                    self.perform_graceful_reload()
                    next_probe_mono = time.monotonic() + self.interval
                    continue

                if self.child is not None:
                    rc = self.child.poll()
                    if rc is not None:
                        delay = self.handle_child_exit(rc)
                        sleep_until = time.monotonic() + delay
                        while not self._stop_requested and time.monotonic() < sleep_until:
                            time.sleep(0.2)
                        if self._stop_requested:
                            break
                        self.spawn_server()
                        next_probe_mono = time.monotonic() + min(self.interval, 5.0)
                        continue

                now_mono = time.monotonic()
                if now_mono >= next_probe_mono:
                    st, _b, ms = probe_http("127.0.0.1", self.port, "/api/v1/health", timeout=5.0)
                    self.last_probe_ms = ms
                    uptime = now_mono - self.child_started_mono
                    if st == 200:
                        self.healthy = True
                        self.consecutive_health_fails = 0
                        if uptime >= HEALTHY_RESET_SECONDS and self.consecutive_failures > 0:
                            self.consecutive_failures = 0
                    elif uptime >= STARTUP_GRACE_SECONDS:
                        self.healthy = False
                        self.consecutive_health_fails += 1
                        self.record_event(
                            "health_probe_failed",
                            f"Probe failed ({self.consecutive_health_fails}/{MAX_CONSECUTIVE_HEALTH_FAILS}, status={st})",
                        )
                        if self.consecutive_health_fails >= MAX_CONSECUTIVE_HEALTH_FAILS:
                            self.record_event("hung_restart", "Terminating hung uvicorn process after 3 failed probes")
                            _terminate_child(self.child, grace_seconds=5.0)
                            self.handle_child_exit(-15)
                            self.spawn_server()
                    self.check_ollama()
                    self.persist_state()
                    next_probe_mono = time.monotonic() + self.interval

                time.sleep(0.25)
        finally:
            if self.proxy is not None:
                self.proxy.stop()
            _terminate_child(self.child, grace_seconds=5.0)
            self.healthy = False
            self.persist_state()
        return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fin Self-Healing Server Watchdog, Blue-Green Proxy & Live Smoke QA CLI")
    parser.add_argument("--host", default=os.environ.get("FIN_HOST", "0.0.0.0"))
    parser.add_argument("--port", type=int, default=int(os.environ.get("FIN_PORT", "8420")))
    parser.add_argument("--interval", type=float, default=15.0, help="Health probe interval in seconds")
    parser.add_argument(
        "--watch-ollama",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Monitor local Ollama on 127.0.0.1:11434 and attempt recovery",
    )
    parser.add_argument(
        "--check-once",
        action="store_true",
        help="Run live smoke QA probes once and exit 0 (all pass) or 1 (failure)",
    )
    parser.add_argument(
        "--reload",
        action="store_true",
        help="Send SIGHUP to running watchdog for zero-downtime blue-green reload",
    )
    args = parser.parse_args(argv)

    if args.check_once:
        return run_check_once(args.port)
    if args.reload:
        return run_reload_command(default_state_path(), args.port)

    wd = FinWatchdog(
        host=args.host,
        port=args.port,
        interval=args.interval,
        watch_ollama=args.watch_ollama,
        state_path=default_state_path(),
    )
    return wd.run()


if __name__ == "__main__":
    raise SystemExit(main())
