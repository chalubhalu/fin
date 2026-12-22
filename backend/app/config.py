"""Application configuration for Fin backend (local-first & v0.5 remote perimeter)."""

from __future__ import annotations

import ipaddress
import os
import socket
import subprocess
from pathlib import Path
from urllib.parse import urlparse

from fastapi import Request
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings with fail-closed remote defaults (SEC-28, SEC-29)."""

    model_config = SettingsConfigDict(env_prefix="FIN_", extra="ignore")

    app_version: str = "3.21.1"
    deployment_mode: str = "local"  # local | remote
    remote_proxy: str = "none"  # none | tailscale_serve | cloudflare_access | render
    public_origin: str | None = None
    cf_access_team_domain: str | None = None
    cf_access_aud: str | None = None
    trusted_proxy_cidrs: str = ""
    quote_provider: str = "auto"  # auto | finnhub | tiingo | stooq | offline
    finnhub_api_key: str | None = None
    tiingo_api_key: str | None = None

    host: str = "127.0.0.1"
    port: int = 8420
    data_dir: Path = Path.home() / ".local" / "share" / "fin"
    idle_timeout_seconds: int = 900  # 15 minutes default
    session_ttl_seconds: int = 86400  # 24 hours max before re-auth
    unlock_rate_limit_max: int = 5
    unlock_rate_limit_window_seconds: int = 900
    max_upload_bytes: int = 10 * 1024 * 1024  # 10 MB CSV/OFX cap (SEC-09)
    max_backup_bytes: int = 50 * 1024 * 1024  # 50 MB backup verify cap (SEC-34)

    allowed_hosts: tuple[str, ...] = ("127.0.0.1:8420", "localhost:8420", "testserver")
    allowed_origins: tuple[str, ...] = (
        "http://127.0.0.1:8420",
        "http://localhost:8420",
        "http://127.0.0.1:5173",
        "http://localhost:5173",
    )
    frontend_dist_dir: Path = Path(__file__).resolve().parents[2] / "frontend" / "dist"

    @staticmethod
    def _lan_addresses() -> list[str]:
        """Discover local .local hostnames and active LAN IPv4 addresses cross-platform (macOS/Linux/Windows)."""
        addrs: list[str] = []

        hostname = socket.gethostname().strip().lower()
        if hostname:
            addrs.append(hostname)
            if not hostname.endswith(".local"):
                addrs.append(f"{hostname}.local")
            try:
                for info in socket.getaddrinfo(hostname, None, family=socket.AF_INET):
                    ip = str(info[4][0])
                    if ip and not ip.startswith("127."):
                        addrs.append(ip)
            except OSError:
                pass

        # Optional macOS Bonjour LocalHostName (mDNS .local resolution)
        try:
            local_name = subprocess.check_output(
                ["scutil", "--get", "LocalHostName"], stderr=subprocess.DEVNULL, text=True
            ).strip().lower()
            if local_name:
                addrs.append(f"{local_name}.local")
        except Exception:
            pass

        # Primary outbound interface IP (cross-platform without subprocesses)
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect(("10.255.255.255", 1))
                ip = str(s.getsockname()[0])
                if ip and not ip.startswith("127."):
                    addrs.append(ip)
        except OSError:
            pass

        return list(dict.fromkeys(addrs))

    def validate_remote_config(self) -> None:
        """Fail closed at startup if remote mode is misconfigured (SEC-28)."""
        if self.deployment_mode not in ("local", "remote"):
            raise RuntimeError(f"Invalid FIN_DEPLOYMENT_MODE: {self.deployment_mode!r}")
        if self.deployment_mode == "remote":
            if self.remote_proxy not in ("tailscale_serve", "cloudflare_access", "render"):
                raise RuntimeError("FIN_REMOTE_PROXY must be 'tailscale_serve', 'cloudflare_access', or 'render' in remote mode")
            if self.remote_proxy == "render" and not self.public_origin:
                render_url = os.environ.get("RENDER_EXTERNAL_URL", "").strip()
                if render_url:
                    self.public_origin = render_url.rstrip("/")
            if not self.public_origin or not self.public_origin.startswith("https://"):
                raise RuntimeError("FIN_PUBLIC_ORIGIN must be set to an https:// URL when FIN_DEPLOYMENT_MODE=remote")
            if self.remote_proxy == "cloudflare_access" and (not self.cf_access_team_domain or not self.cf_access_aud):
                raise RuntimeError("FIN_CF_ACCESS_TEAM_DOMAIN and FIN_CF_ACCESS_AUD are required for cloudflare_access")

    @property
    def effective_allowed_hosts(self) -> tuple[str, ...]:
        if self.deployment_mode == "remote" and self.public_origin:
            netloc = urlparse(self.public_origin).netloc.lower()
            return tuple(dict.fromkeys((netloc, f"127.0.0.1:{self.port}", f"localhost:{self.port}", "127.0.0.1:8420", "testserver")))
        if self.deployment_mode == "local" and self.host == "0.0.0.0":
            lan_hosts = tuple(
                f"{addr}:{p}"
                for addr in self._lan_addresses()
                for p in (self.port, 5173)
            )
            return tuple(dict.fromkeys((*self.allowed_hosts, *lan_hosts)))
        return self.allowed_hosts

    @property
    def effective_allowed_origins(self) -> tuple[str, ...]:
        if self.deployment_mode == "remote" and self.public_origin:
            return (self.public_origin.rstrip("/"),)
        if self.deployment_mode == "local" and self.host == "0.0.0.0":
            lan_origins = tuple(
                f"http://{addr}:{p}"
                for addr in self._lan_addresses()
                for p in (self.port, 5173)
            )
            return tuple(dict.fromkeys((*self.allowed_origins, *lan_origins)))
        return self.allowed_origins

    @staticmethod
    def _is_lan_hostname(hostname: str) -> bool:
        """Accept localhost, .local, .ts.net, or loopback/private/CGNAT IP literals."""
        h = hostname.strip().lower().strip("[]")
        if not h:
            return False
        if h in ("localhost", "testserver") or h.endswith(".local") or h.endswith(".ts.net"):
            return True
        try:
            ip = ipaddress.ip_address(h)
            return ip.is_loopback or ip.is_private or (
                isinstance(ip, ipaddress.IPv4Address) and ip in ipaddress.IPv4Network("100.64.0.0/10")
            )
        except ValueError:
            return False

    def is_trusted_proxy_peer(self, peer_ip: str) -> bool:
        """Return True if socket peer is a trusted reverse proxy allowed to supply X-Forwarded-* headers."""
        raw = (peer_ip or "").strip().strip("[]")
        if raw in ("127.0.0.1", "::1", "testclient"):
            return True
        try:
            addr = ipaddress.ip_address(raw)
        except ValueError:
            return False
        if addr.is_loopback:
            return True

        for token in (self.trusted_proxy_cidrs or "").split(","):
            cidr = token.strip()
            if not cidr:
                continue
            try:
                if addr in ipaddress.ip_network(cidr, strict=False):
                    return True
            except ValueError:
                continue

        if self.deployment_mode == "remote" and self.remote_proxy == "render":
            if isinstance(addr, ipaddress.IPv4Address) and any(
                addr in ipaddress.ip_network(net)
                for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")
            ):
                return True
        return False

    def is_allowed_host(self, host_header: str) -> bool:
        """Validate Host header (expands to private LAN/mDNS/Tailscale IPs only when local + 0.0.0.0)."""
        h = host_header.strip().lower()
        if not h:
            return False
        if h in self.effective_allowed_hosts:
            return True
        if self.deployment_mode == "local" and self.host == "0.0.0.0":
            hostname = urlparse(f"http://{h}").hostname or ""
            return self._is_lan_hostname(hostname)
        return False

    def is_allowed_origin(self, origin: str) -> bool:
        """Validate Origin header (expands to private LAN/mDNS/Tailscale origins only when local + 0.0.0.0)."""
        o = origin.strip().rstrip("/")
        if o in self.effective_allowed_origins:
            return True
        if self.deployment_mode == "local" and self.host == "0.0.0.0":
            parsed = urlparse(o)
            if parsed.scheme in ("http", "https") and parsed.hostname:
                return self._is_lan_hostname(parsed.hostname)
        return False

    @property
    def db_path(self) -> Path:
        return self.data_dir / "vault.sqlcipher"

    @property
    def key_envelope_path(self) -> Path:
        return self.data_dir / "vault.key.json"


def get_settings() -> Settings:
    """Create Settings reading current environment variables."""
    return Settings()


def get_app_settings(request: Request) -> Settings:
    """FastAPI dependency returning the app's configured Settings instance."""
    return request.app.state.settings


def ensure_secure_data_dir(data_dir: Path) -> None:
    """Ensure vault directory exists with owner-only 0700 permissions (SEC-02)."""
    data_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(data_dir, 0o700)
