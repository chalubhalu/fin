"""Native Desktop Launcher for Fin - Personal Wealth (PyInstaller / macOS .app / pywebview) (v3.0.0)."""

from __future__ import annotations

import os
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path
from typing import Any


def resolve_frontend_dist() -> Path:
    """Resolve frontend/dist from PyInstaller _MEIPASS bundle or source tree."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidate = Path(str(meipass)) / "frontend" / "dist"
        if candidate.is_dir():
            return candidate
    return Path(__file__).resolve().parents[2] / "frontend" / "dist"


def build_desktop_launch_config(
    host: str = "127.0.0.1",
    port: int = 8420,
) -> dict[str, Any]:
    """Build deterministic desktop launch configuration."""
    dist_dir = resolve_frontend_dist()
    return {
        "host": host,
        "port": port,
        "url": f"http://{host}:{port}",
        "frontend_dist_dir": str(dist_dir),
        "title": "Fin - Personal Wealth",
    }


def _wait_for_health(url: str, timeout_seconds: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout_seconds
    health_url = f"{url.rstrip('/')}/api/v1/health"
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(health_url, timeout=1.5) as resp:
                if resp.status == 200:
                    return True
        except Exception:
            time.sleep(0.2)
    return False


def main() -> None:
    """Start local FastAPI/uvicorn server and open native webview (or system browser)."""
    import uvicorn

    cfg = build_desktop_launch_config()
    os.environ.setdefault("FIN_HOST", cfg["host"])
    os.environ.setdefault("FIN_PORT", str(cfg["port"]))
    os.environ.setdefault("FIN_FRONTEND_DIST_DIR", cfg["frontend_dist_dir"])

    from app.main import app

    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=cfg["host"],
            port=cfg["port"],
            log_level="warning",
        )
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    _wait_for_health(cfg["url"])

    try:
        import webview  # type: ignore[import-not-found]

        webview.create_window(cfg["title"], cfg["url"], width=1360, height=860, min_size=(1024, 680))
        webview.start()
    except ImportError:
        webbrowser.open(cfg["url"])
        try:
            while thread.is_alive():
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
    finally:
        server.should_exit = True
        thread.join(timeout=3.0)


if __name__ == "__main__":
    main()
