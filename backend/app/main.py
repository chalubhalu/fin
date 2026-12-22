"""FastAPI application entrypoint with local-first security hardening (SEC-04..SEC-08)."""

from __future__ import annotations

from contextlib import asynccontextmanager
import ipaddress
import time
from pathlib import Path

import anyio
from fastapi import FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings, get_settings
from app.db.engine import VaultRuntime
from app.errors import register_exception_handlers
from app.routers import accounts, advisor, auth, budgets, cashflow, connections, connectors, credit, documents, events, health, household, inbox, imports, net_worth, plaid, planning, portfolio, projections, quotes, rules, statements, system, tax, transactions
from app.security.cf_access import verify_cloudflare_access_jwt
from app.security.logging import configure_logging
from app.security.rate_limit import SlidingWindowRateLimiter
from app.services.autonomous_scheduler import AutonomousScheduler
from app.services.connectors import DefaultConnectorTransport
from app.services.egress_monitor import egress_monitor
from app.services.import_service import ImportPreviewStore
from app.services.llm_provider import llm_manager
from app.services.plaid_service import DefaultPlaidTransport
from app.services.sse_broker import SseBroker
from app.services.statement_scanner import StatementPreviewStore


class _SSESafeGZipMiddleware:
    """Apply GZip compression while bypassing SSE streams so events never buffer."""

    def __init__(self, app: ASGIApp, minimum_size: int = 1024) -> None:
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=minimum_size)

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path", "").endswith("/stream"):
            await self.app(scope, receive, send)
            return
        await self.gzip(scope, receive, send)


def _extract_trusted_client_ip(request: Request, cfg: Settings, peer_ip: str) -> str:
    """Resolve client IP from trusted proxy headers (CF-Connecting-IP or right-to-left X-Forwarded-For)."""
    if cfg.deployment_mode == "remote" and cfg.remote_proxy == "cloudflare_access":
        cf_ip = request.headers.get("cf-connecting-ip", "").strip().strip("[]")
        if cf_ip:
            try:
                return str(ipaddress.ip_address(cf_ip))
            except ValueError:
                pass

    fwd_for = request.headers.get("x-forwarded-for", "")
    if fwd_for:
        for raw_hop in reversed(fwd_for.split(",")):
            hop = raw_hop.strip().strip("[]")
            if not hop:
                continue
            try:
                normalized = str(ipaddress.ip_address(hop))
            except ValueError:
                continue
            if not cfg.is_trusted_proxy_peer(normalized):
                return normalized
    return peer_ip


def create_app(settings: Settings | None = None) -> FastAPI:
    cfg = settings or get_settings()
    cfg.validate_remote_config()
    configure_logging()
    egress_monitor.configure_storage(cfg.data_dir)
    llm_manager.configure_storage(cfg.data_dir)

    @asynccontextmanager
    async def lifespan(fastapi_app: FastAPI):  # type: ignore[no-untyped-def]
        scheduler = fastapi_app.state.autonomous_scheduler
        await scheduler.start()
        try:
            yield
        finally:
            await scheduler.stop()

    app = FastAPI(
        title="Fin - Personal Wealth API",
        version=cfg.app_version,
        docs_url="/api/docs",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.vault_runtime = VaultRuntime()
    app.state.import_store = ImportPreviewStore()
    app.state.statement_store = StatementPreviewStore()
    app.state.sse_broker = SseBroker()
    app.state.connector_transport = DefaultConnectorTransport()
    app.state.plaid_transport = DefaultPlaidTransport()
    app.state.quote_fetcher = None
    app.state.history_fetcher = None
    app.state.rate_limiter = SlidingWindowRateLimiter(
        max_attempts=cfg.unlock_rate_limit_max,
        window_seconds=cfg.unlock_rate_limit_window_seconds,
    )
    app.state.cf_jwt_verifier = verify_cloudflare_access_jwt
    app.state.autonomous_scheduler = AutonomousScheduler(app)

    register_exception_handlers(app)
    app.add_middleware(_SSESafeGZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def security_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        # 0. Trusted proxy header extraction from configured/local proxy peers (SEC-28)
        peer_ip = request.client.host if request.client else "127.0.0.1"
        if cfg.is_trusted_proxy_peer(peer_ip):
            request.state.trusted_client_ip = _extract_trusted_client_ip(request, cfg, peer_ip)
            request.state.trusted_proto = request.headers.get("x-forwarded-proto", request.url.scheme).lower()
        else:
            request.state.trusted_client_ip = peer_ip
            request.state.trusted_proto = request.url.scheme.lower()

        # 1. Host header allowlist (blocks DNS rebinding in local mode and host spoofing in remote mode, SEC-04/SEC-28)
        host = request.headers.get("host", "").lower()
        if not cfg.is_allowed_host(host):
            return JSONResponse(
                status_code=403,
                content={"error": {"code": "FORBIDDEN", "message": "Invalid Host header."}},
            )

        # 2. Cloudflare Access JWT assertion check when configured (SEC-28)
        if cfg.deployment_mode == "remote" and cfg.remote_proxy == "cloudflare_access":
            assertion = request.headers.get("cf-access-jwt-assertion")
            verifier = getattr(app.state, "cf_jwt_verifier", None)
            verified = (
                bool(
                    await anyio.to_thread.run_sync(
                        verifier,
                        assertion,
                        cfg.cf_access_team_domain,
                        cfg.cf_access_aud,
                    )
                )
                if assertion and verifier is not None
                else False
            )
            if not verified:
                return JSONResponse(
                    status_code=401,
                    content={"error": {"code": "UNAUTHORIZED", "message": "Missing or invalid Cloudflare Access assertion."}},
                )

        # 3. Origin check on mutating API calls (SEC-05, SEC-28)
        if request.url.path.startswith("/api/") and request.method in ("POST", "PUT", "PATCH", "DELETE"):
            origin = request.headers.get("origin")
            if origin and not cfg.is_allowed_origin(origin):
                return JSONResponse(
                    status_code=403,
                    content={"error": {"code": "FORBIDDEN", "message": "Disallowed Origin."}},
                )

        t_start = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
        response.headers["Server-Timing"] = f"app;dur={elapsed_ms:.2f}"
        response.headers["X-Response-Time-Ms"] = f"{elapsed_ms:.2f}"

        if (
            request.method in ("POST", "PUT", "PATCH", "DELETE")
            and request.url.path.startswith("/api/")
            and request.url.path != "/api/v1/projections/simulate"
            and response.status_code < 400
        ):
            from app.services.read_cache import bump_read_cache_generation

            bump_read_cache_generation()

        # 4. Security headers, HSTS & Cache-Control: no-store on all API responses (SEC-07, SEC-29)
        is_doc_content = (
            request.method == "GET"
            and request.url.path.startswith("/api/v1/documents/")
            and request.url.path.endswith("/content")
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if is_doc_content:
            response.headers["X-Frame-Options"] = "SAMEORIGIN"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'none'; style-src 'unsafe-inline'; "
                "img-src 'self' data:; object-src 'self'; frame-ancestors 'self'"
            )
        else:
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self' https://cdn.plaid.com; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data:; font-src 'self'; connect-src 'self' https://*.plaid.com; "
                "frame-src 'self' https://cdn.plaid.com; frame-ancestors 'none'; object-src 'none'"
            )
        if cfg.deployment_mode == "remote" or request.state.trusted_proto == "https":
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        elif request.url.path.startswith("/assets/"):
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        else:
            response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        return response

    for router_mod in (health, auth, household, system, tax, projections, advisor, budgets, cashflow, connectors, connections, plaid, accounts, net_worth, portfolio, quotes, transactions, rules, imports, statements, inbox, documents, planning, events, credit):
        app.include_router(router_mod.router)

    @app.api_route(
        "/api/{rest:path}",
        methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        include_in_schema=False,
    )
    async def api_not_found(rest: str) -> JSONResponse:
        return JSONResponse(
            status_code=404,
            content={
                "error": {
                    "code": "NOT_FOUND",
                    "message": "API endpoint not found. If you recently upgraded Fin, restart the backend server.",
                }
            },
        )

    # Serve static Vite SPA from frontend/dist when built (SEC-07 same-origin mode)
    dist_dir: Path = cfg.frontend_dist_dir
    if dist_dir.is_dir():
        assets_dir = dist_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

        @app.get("/{full_path:path}")
        async def serve_spa(full_path: str) -> Response:
            if full_path == "api" or full_path.startswith("api/"):
                return JSONResponse(
                    status_code=404,
                    content={"error": {"code": "NOT_FOUND", "message": "API endpoint not found."}},
                )
            candidate = (dist_dir / full_path).resolve()
            if full_path and candidate.is_file() and dist_dir.resolve() in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(dist_dir / "index.html")

    return app


app = create_app()
