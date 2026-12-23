"""Synthetic tests for v3.24.0: Zero-Downtime Blue-Green Graceful Reload & TCP Proxy (SEC-01)."""

from __future__ import annotations

import http.server
import importlib.util
import json
import socket
import threading
from pathlib import Path
from typing import Any


def _load_watchdog_module():
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "fin_watchdog.py"
    spec = importlib.util.spec_from_file_location("fin_watchdog_v3240", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _pick_free_base_port() -> int:
    """Find a free base port where port, port+1, and port+2 are all bindable on 127.0.0.1."""
    for base in range(38420, 39900, 10):
        socks = []
        ok = True
        for p in (base, base + 1, base + 2):
            s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                s.bind(("127.0.0.1", p))
                socks.append(s)
            except OSError:
                ok = False
                s.close()
                break
        for s in socks:
            s.close()
        if ok:
            return base
    raise RuntimeError("Could not find 3 consecutive free loopback ports")


class _MockBackendProc:
    """Lightweight in-process HTTP server wrapped to look like subprocess.Popen for fast deterministic testing."""

    def __init__(self, port: int, version: str, *, healthy: bool = True) -> None:
        self.port = port
        self.pid = 90000 + (port % 1000)
        self._terminated = False
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

        if healthy:
            class _Handler(http.server.BaseHTTPRequestHandler):
                def do_GET(self):  # noqa: N802
                    body = json.dumps({"status": "ok", "version": version, "host_seen": self.headers.get("Host")}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                def log_message(self, format, *args):  # noqa: A002
                    pass

            self._server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Handler)
            self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
            self._thread.start()

    def poll(self) -> int | None:
        return 0 if self._terminated else None

    def terminate(self) -> None:
        self._terminated = True
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    def kill(self) -> None:
        self.terminate()

    def wait(self, timeout: float | None = None) -> int:
        _ = timeout
        return 0


def test_blue_green_slot_flip_rollback_and_watchdog_telemetry(tmp_path: Path) -> None:
    """Verify live TCP proxy forwards Host headers, flips blue->green with zero downtime, rolls back on failed standby, and writes reload telemetry."""
    wd_mod = _load_watchdog_module()
    base_port = _pick_free_base_port()
    state_path = tmp_path / "watchdog.json"

    wd = wd_mod.FinWatchdog(
        host="127.0.0.1",
        port=base_port,
        interval=10.0,
        watch_ollama=False,
        state_path=state_path,
    )

    spawn_plan: list[tuple[str, bool]] = [
        ("3.23.9", True),   # initial blue slot
        ("3.24.0", True),   # standby green slot (healthy -> cutover succeeds)
        ("3.24.1-bad", False),  # standby blue slot (unhealthy -> rollback, keep green active)
    ]
    spawned: list[_MockBackendProc] = []

    def _fake_spawn(backend_port: int) -> Any:
        ver, ok = spawn_plan.pop(0)
        proc = _MockBackendProc(backend_port, ver, healthy=ok)
        spawned.append(proc)
        return proc

    wd._spawn_uvicorn_on_port = _fake_spawn  # type: ignore[method-assign]

    proxy = wd_mod.BlueGreenTCPProxy("127.0.0.1", base_port, wd.blue_port)
    wd.proxy = proxy
    proxy.start()
    try:
        # 1. Initial boot on blue slot
        wd.spawn_server()
        assert wd.active_slot == "blue"
        assert wd.active_backend_port == base_port + 1

        st1, body1, _ms1 = wd_mod.probe_http(
            "127.0.0.1", base_port, "/api/v1/health", headers={"Host": "pro.stingray-alkaline.ts.net"}
        )
        assert st1 == 200
        j1 = json.loads(body1.decode("utf-8"))
        assert j1["version"] == "3.23.9"
        assert j1["host_seen"] == "pro.stingray-alkaline.ts.net"

        # 2. Graceful reload -> flips blue -> green with 0ms downtime
        ok_reload = wd.perform_graceful_reload(health_timeout=5.0, poll_interval=0.05, drain_timeout=1.0)
        assert ok_reload is True
        assert wd.active_slot == "green"
        assert wd.active_backend_port == base_port + 2
        assert wd.reload_count == 1
        assert wd.last_reload_at is not None

        st2, body2, _ms2 = wd_mod.probe_http("127.0.0.1", base_port, "/api/v1/health")
        assert st2 == 200
        assert json.loads(body2.decode("utf-8"))["version"] == "3.24.0"

        # Old blue backend was terminated after cutover
        assert spawned[0].poll() == 0

        # Watchdog JSON telemetry records blue-green reload state
        disk = json.loads(state_path.read_text(encoding="utf-8"))
        assert disk["zero_downtime_proxy"] is True
        assert disk["active_slot"] == "green"
        assert disk["active_backend_port"] == base_port + 2
        assert disk["reload_count"] == 1
        assert disk["last_reload_at"] is not None

        # 3. Failed standby health -> aborts cutover & rolls back cleanly (green stays active!)
        ok_bad = wd.perform_graceful_reload(health_timeout=0.4, poll_interval=0.05, drain_timeout=0.5)
        assert ok_bad is False
        assert wd.active_slot == "green"
        assert wd.active_backend_port == base_port + 2
        assert wd.reload_count == 1

        st3, body3, _ms3 = wd_mod.probe_http("127.0.0.1", base_port, "/api/v1/health")
        assert st3 == 200
        assert json.loads(body3.decode("utf-8"))["version"] == "3.24.0"
    finally:
        proxy.stop()
        for p in spawned:
            p.terminate()
