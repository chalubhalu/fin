"""Connector adapters for Tier A (LocalSessionSync), Tier B (SimpleFIN), and Tier C (BYOK)."""

from __future__ import annotations

import base64
import hashlib
import os
import shutil
import sys
import tempfile
import time
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AccountOwner,
    AuditLog,
    BalanceSnapshot,
    InstitutionConnection,
    SyncRun,
    Transaction,
    new_uuid,
)
from app.db.repository import ViewerContext
from app.errors import ApiError
from app.security.crypto import decrypt_connection_secret, encrypt_connection_secret
from app.security.ssrf import validate_https_url_and_resolve
from app.services.catalog import INSTITUTION_BY_ID
from app.services.import_service import compute_idempotency_fingerprint, sanitize_csv_text

TIER_A_TYPES = {"local_session"}
TIER_B_TYPES = {"simplefin"}
TIER_C_TYPES = {"snaptrade", "schwab_direct", "teller", "plaid"}
FORBIDDEN_WRITE_SCOPES = {"trade", "trading", "order", "orders", "transfer", "transfers", "payment", "payments", "write"}


class ConnectorTransport(Protocol):
    """Injectable transport for testing LocalSessionSync & SimpleFIN without live bank network calls."""

    def claim_simplefin_token(self, claim_url: str) -> str: ...
    def fetch_simplefin_accounts(self, access_url: str) -> dict[str, Any]: ...
    def run_local_session_login(self, institution_id: str, allowed_domains: list[str], ephemeral_dir: Path) -> dict[str, Any]: ...
    def fetch_local_session_data(self, institution_id: str, allowed_domains: list[str], cookies: dict[str, Any]) -> dict[str, Any]: ...


INSTITUTION_LOGIN_URLS: dict[str, str] = {
    "stanford_fcu": "https://digital.sfcu.org/",
    "robinhood_banking": "https://robinhood.com/login",
    "robinhood_brokerage": "https://robinhood.com/login",
    "schwab": "https://client.schwab.com/",
    "vanguard": "https://investor.vanguard.com/",
    "my529": "https://account.my529.org/",
    "healthequity": "https://my.healthequity.com/",
    "chase": "https://secure.chase.com/",
}


def _host_matches_allowlist(host: str, allowed_domains: list[str]) -> bool:
    h = host.lower().strip(".")
    for dom in allowed_domains:
        d = dom.lower().strip(".")
        if h == d or h.endswith(f".{d}"):
            return True
    return False


class DefaultConnectorTransport:
    """Production transport enforcing SSRF checks, zero plaintext profiles, and read-only HTTP."""

    def __init__(self, login_timeout_seconds: int = 180) -> None:
        self.login_timeout_seconds = login_timeout_seconds

    def claim_simplefin_token(self, claim_url: str) -> str:
        from app.services.egress_monitor import egress_monitor

        safe_url = validate_https_url_and_resolve(claim_url)
        allowed, reason = egress_monitor.check_outbound(safe_url, provider="simplefin", method="POST")
        if not allowed:
            raise ApiError("EGRESS_BLOCKED", f"Outbound connector request blocked ({reason}).", status_code=403)
        with httpx.Client(timeout=15.0, follow_redirects=False) as client:
            resp = client.post(safe_url)
        egress_monitor.record_allowed(
            safe_url,
            provider="simplefin",
            method="POST",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )
        if resp.status_code != 200 or not resp.text.strip().startswith("https://"):
            raise ApiError("VALIDATION_ERROR", "Failed to claim SimpleFIN Setup Token.", status_code=422)
        return validate_https_url_and_resolve(resp.text.strip())

    def fetch_simplefin_accounts(self, access_url: str) -> dict[str, Any]:
        from app.services.egress_monitor import egress_monitor

        safe_url = validate_https_url_and_resolve(access_url)
        parsed = urlparse(safe_url)
        base_url = f"https://{parsed.hostname}" + (f":{parsed.port}" if parsed.port else "") + parsed.path.rstrip("/") + "/accounts"
        allowed, reason = egress_monitor.check_outbound(base_url, provider="simplefin", method="GET")
        if not allowed:
            raise ApiError("EGRESS_BLOCKED", f"Outbound connector request blocked ({reason}).", status_code=403)
        auth = (parsed.username, parsed.password) if parsed.username and parsed.password else None
        with httpx.Client(timeout=20.0, follow_redirects=False) as client:
            resp = client.get(base_url, params={"version": "2"}, auth=auth)
        egress_monitor.record_allowed(
            base_url,
            provider="simplefin",
            method="GET",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )
        if resp.status_code in (401, 403):
            raise ApiError("UNAUTHORIZED", "SimpleFIN access token rejected or expired.", status_code=401)
        if resp.status_code == 429:
            raise ApiError("VALIDATION_ERROR", "SimpleFIN rate limit exceeded.", status_code=429)
        if resp.status_code != 200:
            raise ApiError("VALIDATION_ERROR", f"SimpleFIN upstream error ({resp.status_code}).", status_code=502)
        return dict(resp.json())

    def _launch_headed_context(self, pw: Any, ephemeral_dir: Path) -> Any:
        """Launch a headed Chromium/Chrome/Edge persistent context in ephemeral_dir."""
        launch_errors: list[str] = []
        for kwargs in (
            {"headless": False},
            {"headless": False, "channel": "chrome"},
            {"headless": False, "channel": "msedge"},
        ):
            try:
                return pw.chromium.launch_persistent_context(str(ephemeral_dir), **kwargs)
            except Exception as exc:
                launch_errors.append(f"{kwargs}: {type(exc).__name__}")
        raise ApiError(
            "VALIDATION_ERROR",
            "Unable to launch a local Chromium/Chrome browser window for interactive login. "
            "Install Chrome or run 'uv run playwright install chromium', or use CSV/OFX import.",
            status_code=422,
        )

    def run_local_session_login(self, institution_id: str, allowed_domains: list[str], ephemeral_dir: Path) -> dict[str, Any]:
        """Open a headed browser window for user-assisted MFA login; capture cookies and wipe profile (SEC-15)."""
        if sys.platform.startswith("linux") and not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            raise ApiError(
                "VALIDATION_ERROR",
                f"No GUI display available in container for interactive {institution_id} login. "
                "Run Fin locally on host for interactive browser capture, or use CSV/OFX import or SimpleFIN.",
                status_code=422,
            )

        login_url = INSTITUTION_LOGIN_URLS.get(institution_id)
        if not login_url:
            raise ApiError("VALIDATION_ERROR", f"No login URL configured for {institution_id}.", status_code=422)
        validate_allowed_domain(login_url, allowed_domains)

        try:
            from playwright.sync_api import sync_playwright
        except ImportError as exc:
            raise ApiError("VALIDATION_ERROR", f"Playwright is not installed: {exc}", status_code=422)

        with sync_playwright() as pw:
            context = self._launch_headed_context(pw, ephemeral_dir)
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto(login_url, wait_until="domcontentloaded", timeout=30000)

                deadline = time.monotonic() + self.login_timeout_seconds
                authenticated_cookies: list[dict[str, Any]] = []

                while time.monotonic() < deadline:
                    if page.is_closed():
                        raise ApiError("VALIDATION_ERROR", "Browser window closed before login completed.", status_code=422)
                    current_url = page.url or ""
                    parsed = urlparse(current_url)
                    if (
                        parsed.scheme.lower() == "https"
                        and parsed.hostname
                        and _host_matches_allowlist(parsed.hostname, allowed_domains)
                    ):
                        path_lower = parsed.path.lower()
                        on_login_page = any(tok in path_lower for tok in ("/login", "/signin", "/sign-in", "/auth"))
                        cookies = [
                            c
                            for c in context.cookies()
                            if _host_matches_allowlist(str(c.get("domain", "")).lstrip("."), allowed_domains)
                        ]
                        if not on_login_page and len(cookies) > 0 and current_url != login_url:
                            authenticated_cookies = [
                                {
                                    "name": str(c["name"]),
                                    "value": str(c["value"]),
                                    "domain": str(c["domain"]),
                                    "path": str(c.get("path", "/")),
                                    "secure": bool(c.get("secure", True)),
                                }
                                for c in cookies
                            ]
                            break
                    time.sleep(1.0)

                if not authenticated_cookies:
                    raise ApiError(
                        "VALIDATION_ERROR",
                        f"Timed out waiting for {institution_id} login & MFA completion.",
                        status_code=422,
                    )
                return {"login_url": login_url, "cookies": {"items": authenticated_cookies}}
            finally:
                try:
                    context.close()
                except Exception:
                    pass

    def fetch_local_session_data(self, institution_id: str, allowed_domains: list[str], cookies: dict[str, Any]) -> dict[str, Any]:
        """Perform strictly read-only GET validation/fetch with stored session cookies (SEC-14/SEC-15)."""
        cookie_items = cookies.get("items") if isinstance(cookies, dict) else None
        if not isinstance(cookie_items, list) or len(cookie_items) == 0:
            raise ApiError("UNAUTHORIZED", "Session cookies missing or expired; click Re-auth.", status_code=401)

        target_url = INSTITUTION_LOGIN_URLS.get(institution_id, "")
        if not target_url:
            raise ApiError("VALIDATION_ERROR", f"Unknown institution {institution_id}.", status_code=422)
        parsed_target = urlparse(target_url)
        check_url = f"https://{parsed_target.hostname}/"
        validate_allowed_domain(check_url, allowed_domains)

        jar = httpx.Cookies()
        for c in cookie_items:
            if isinstance(c, dict) and "name" in c and "value" in c:
                jar.set(str(c["name"]), str(c["value"]), domain=str(c.get("domain", parsed_target.hostname)))

        with httpx.Client(timeout=20.0, follow_redirects=False, cookies=jar) as client:
            resp = client.get(check_url)

        if resp.status_code in (401, 403):
            raise ApiError("UNAUTHORIZED", f"{institution_id} session expired or blocked; click Re-auth.", status_code=401)
        if resp.status_code == 429:
            raise ApiError("VALIDATION_ERROR", f"Rate limited by {institution_id}.", status_code=429)
        if resp.status_code in (301, 302, 303, 307, 308):
            loc = resp.headers.get("location", "").lower()
            if any(tok in loc for tok in ("login", "signin", "auth")):
                raise ApiError("UNAUTHORIZED", f"{institution_id} session expired; click Re-auth.", status_code=401)

        return {"accounts": []}


def validate_institution_id(institution_id: str) -> dict[str, Any]:
    inst = INSTITUTION_BY_ID.get(institution_id)
    if inst is None:
        raise ApiError("VALIDATION_ERROR", f"Unknown institution_id: {institution_id}", status_code=422)
    return inst


def validate_allowed_domain(url: str, allowed_domains: list[str]) -> str:
    """Enforce https:// and strict domain allowlist for LocalSessionSyncAdapter (SEC-15)."""
    parsed = urlparse(url.strip())
    if parsed.scheme.lower() != "https" or not parsed.hostname:
        raise ApiError("FORBIDDEN", "Institution URL must use https://.", status_code=403)
    host = parsed.hostname.lower()
    if host not in [d.lower() for d in allowed_domains]:
        raise ApiError("FORBIDDEN", f"Domain {host!r} is outside institution allowlist.", status_code=403)
    return parsed.geturl()


def validate_readonly_scopes(credentials: dict[str, Any]) -> None:
    """Reject any write/trade/transfer scopes on Tier C BYOK connectors (SEC-14)."""
    scopes = credentials.get("scopes") or credentials.get("scope") or []
    if isinstance(scopes, str):
        scope_tokens = [s.strip().lower() for s in scopes.replace(",", " ").split() if s.strip()]
    elif isinstance(scopes, list):
        scope_tokens = [str(s).strip().lower() for s in scopes]
    else:
        scope_tokens = []
    for tok in scope_tokens:
        if any(bad in tok for bad in FORBIDDEN_WRITE_SCOPES):
            raise ApiError("FORBIDDEN", f"Disallowed write/trade scope {tok!r}; Fin is strictly read-only.", status_code=403)


def _decode_simplefin_setup_token(setup_token: str) -> str:
    try:
        decoded = base64.b64decode(setup_token.strip().encode("ascii"), validate=True).decode("utf-8").strip()
    except Exception:
        raise ApiError("VALIDATION_ERROR", "Invalid SimpleFIN Setup Token format.", status_code=422)
    return validate_https_url_and_resolve(decoded)


def create_connection(
    *,
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: ConnectorTransport,
    institution_id: str,
    connector_type: str,
    display_name: str | None = None,
    setup_token: str | None = None,
    credentials: dict[str, Any] | None = None,
) -> InstitutionConnection:
    inst = validate_institution_id(institution_id)
    conn_id = new_uuid()
    label = (display_name or inst["display_name"]).strip()
    secret_payload: dict[str, Any] = {}
    consent_expires_at: str | None = None

    if connector_type in TIER_A_TYPES:
        allowed = list(inst["allowed_domains"])
        # Always run interactive capture inside an ephemeral temp dir and wipe immediately (SEC-15)
        ephemeral_dir = Path(tempfile.mkdtemp(prefix="fin_sess_"))
        try:
            session_data = transport.run_local_session_login(institution_id, allowed, ephemeral_dir)
            if "login_url" in session_data:
                validate_allowed_domain(str(session_data["login_url"]), allowed)
            secret_payload = {"cookies": session_data.get("cookies", {}), "allowed_domains": allowed}
        finally:
            shutil.rmtree(ephemeral_dir, ignore_errors=True)

    elif connector_type in TIER_B_TYPES:
        if not setup_token:
            raise ApiError("VALIDATION_ERROR", "setup_token is required for simplefin.", status_code=422)
        claim_url = _decode_simplefin_setup_token(setup_token)
        access_url = transport.claim_simplefin_token(claim_url)
        validate_https_url_and_resolve(access_url)
        secret_payload = {"access_url": access_url}

    elif connector_type in TIER_C_TYPES:
        creds = dict(credentials or {})
        validate_readonly_scopes(creds)
        secret_payload = creds
        if connector_type == "schwab_direct":
            consent_expires_at = (datetime.now(timezone.utc) + timedelta(days=7)).isoformat()

    else:
        raise ApiError("VALIDATION_ERROR", f"Unsupported connector_type: {connector_type}", status_code=422)

    ciphertext, nonce = encrypt_connection_secret(dek, conn_id, connector_type, ctx.user_id, secret_payload)
    conn = InstitutionConnection(
        id=conn_id,
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        institution_id=institution_id,
        connector_type=connector_type,
        display_name=label,
        encrypted_credentials_blob=ciphertext,
        nonce=nonce,
        key_version=1,
        status="healthy",
        status_message="Connected",
        consent_expires_at=consent_expires_at,
    )
    db.add(conn)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="connection.create",
            target_type="institution_connection",
            target_id=conn_id,
            metadata_json=f'{{"institution_id":"{institution_id}","connector_type":"{connector_type}"}}',
        )
    )
    db.commit()
    db.refresh(conn)
    return conn


def _amount_str_to_minor(raw: str | int | float) -> int:
    dec = Decimal(str(raw))
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def sync_connection(
    *,
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: ConnectorTransport,
    conn: InstitutionConnection,
    plaid_transport: Any = None,
    is_batch_sync: bool = False,
) -> dict[str, Any]:
    """Execute idempotent sync for SimpleFIN, LocalSessionSync, or Plaid."""
    if conn.connector_type == "plaid":
        from app.services.plaid_service import DefaultPlaidTransport, sync_plaid_connection

        return sync_plaid_connection(
            db=db,
            ctx=ctx,
            dek=dek,
            transport=plaid_transport or DefaultPlaidTransport(),
            conn=conn,
            is_batch_sync=is_batch_sync,
        )
    now_iso = datetime.now(timezone.utc).isoformat()
    run = SyncRun(
        id=new_uuid(),
        connection_id=conn.id,
        owner_user_id=ctx.user_id,
        trigger="manual",
        started_at=now_iso,
        status="running",
    )
    db.add(run)
    db.flush()

    try:
        secret = decrypt_connection_secret(
            dek, conn.id, conn.connector_type, conn.owner_user_id, conn.encrypted_credentials_blob, conn.nonce
        )
    except Exception:
        conn.status = "error"
        conn.status_message = "Failed to decrypt connection credentials."
        run.status = "failed"
        run.error_code = "DECRYPT_ERROR"
        run.finished_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        raise ApiError("FORBIDDEN", "Unable to decrypt connection credentials.", status_code=403)

    raw_payload: dict[str, Any] = {}
    try:
        if conn.connector_type == "simplefin":
            access_url = validate_https_url_and_resolve(str(secret["access_url"]))
            raw_payload = transport.fetch_simplefin_accounts(access_url)
        elif conn.connector_type == "local_session":
            inst = validate_institution_id(conn.institution_id)
            raw_payload = transport.fetch_local_session_data(
                conn.institution_id, list(inst["allowed_domains"]), dict(secret.get("cookies", {}))
            )
        else:
            raw_payload = {"accounts": []}
    except ApiError as exc:
        # Circuit breaker on MFA/CAPTCHA/401/403/429 (SEC-15 / TM-AGG-07)
        if exc.status_code in (401, 403):
            conn.status = "needs_reauth"
            conn.status_message = "Re-authentication required (MFA or session expired)."
        elif exc.status_code == 429:
            conn.status = "circuit_open"
            conn.status_message = "Rate limited by institution; sync paused."
        else:
            conn.status = "error"
            conn.status_message = exc.message
        conn.consecutive_failures += 1
        run.status = "failed"
        run.error_code = exc.code
        run.error_summary = exc.message
        run.finished_at = datetime.now(timezone.utc).isoformat()
        db.commit()
        return {
            "sync_run_id": run.id,
            "status": conn.status,
            "accounts_updated": 0,
            "txns_added": 0,
            "quarantined_txns": 0,
        }

    accounts_updated = 0
    txns_added = 0
    quarantined_txns = 0
    today = date.today()

    for raw_acc in raw_payload.get("accounts", []):
        ext_acc_id = str(raw_acc["id"])
        acc = db.scalar(
            select(Account).where(
                and_(Account.connection_id == conn.id, Account.external_account_id == ext_acc_id)
            )
        )
        bal_minor = _amount_str_to_minor(raw_acc.get("balance", "0"))
        is_liab = bool(raw_acc.get("is_liability", False))
        if acc is None:
            acc = Account(
                id=new_uuid(),
                household_id=ctx.household_id,
                owner_user_id=ctx.user_id,
                connection_id=conn.id,
                external_account_id=ext_acc_id,
                institution_id=conn.institution_id,
                name=str(raw_acc.get("name", conn.display_name))[:160],
                account_class=str(raw_acc.get("account_class", "depository")),
                account_subtype=str(raw_acc.get("account_subtype", "checking")),
                is_liability=is_liab,
                ownership_scope="individual",
                visibility="household",  # ADR-003 v2 default
                currency=str(raw_acc.get("currency", "USD"))[:3],
                current_balance_minor=bal_minor,
                sync_health="healthy",
                last_synced_at=now_iso,
                earliest_trusted_sync_date=today - timedelta(days=365),
            )
            db.add(acc)
            db.flush()
            db.add(AccountOwner(account_id=acc.id, user_id=ctx.user_id, split_bps=10000))
        else:
            acc.current_balance_minor = bal_minor
            acc.sync_health = "healthy"
            acc.last_synced_at = now_iso

        # Upsert today's BalanceSnapshot
        snap = db.scalar(
            select(BalanceSnapshot).where(
                and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == today)
            )
        )
        if snap is None:
            db.add(BalanceSnapshot(account_id=acc.id, snapshot_date=today, balance_minor=bal_minor, source="sync"))
        else:
            snap.balance_minor = bal_minor

        accounts_updated += 1

        # Ingest transactions idempotently with Vanguard back-date quarantine
        for raw_tx in raw_acc.get("transactions", []):
            ext_tx_id = str(raw_tx["id"]) if raw_tx.get("id") is not None else None
            posted_ts = raw_tx.get("posted")
            if isinstance(posted_ts, (int, float)):
                posted_dt = datetime.fromtimestamp(int(posted_ts), tz=timezone.utc).date()
            else:
                posted_dt = date.fromisoformat(str(raw_tx["posted_date"])[:10])
            amt_minor = _amount_str_to_minor(raw_tx["amount"])
            desc = sanitize_csv_text(str(raw_tx.get("description", "Synced Transaction")))
            fp = compute_idempotency_fingerprint(acc.id, posted_dt, amt_minor, desc, 1)

            if ext_tx_id:
                exists = db.scalar(
                    select(Transaction.id).where(
                        and_(Transaction.account_id == acc.id, Transaction.external_tx_id == ext_tx_id)
                    )
                )
                if exists is not None:
                    continue
            else:
                exists = db.scalar(
                    select(Transaction.id).where(
                        and_(Transaction.account_id == acc.id, Transaction.idempotency_fingerprint == fp)
                    )
                )
                if exists is not None:
                    continue

            is_quarantined = False
            if acc.earliest_trusted_sync_date and posted_dt < (acc.earliest_trusted_sync_date - timedelta(days=14)):
                is_quarantined = True
                quarantined_txns += 1

            db.add(
                Transaction(
                    household_id=ctx.household_id,
                    account_id=acc.id,
                    external_tx_id=ext_tx_id,
                    idempotency_fingerprint=fp,
                    posted_date=posted_dt,
                    amount_minor=amt_minor,
                    currency=acc.currency,
                    status="posted",
                    merchant_raw=desc[:255],
                    merchant_normalized=desc[:80],
                    description_raw=desc,
                    is_quarantined=is_quarantined,
                    is_excluded_from_cashflow=is_quarantined,
                )
            )
            txns_added += 1

    conn.status = "healthy"
    conn.status_message = "Synced successfully"
    conn.consecutive_failures = 0
    conn.last_synced_at = now_iso

    run.status = "success"
    run.accounts_updated = accounts_updated
    run.txns_added = txns_added
    run.quarantined_txns = quarantined_txns
    run.finished_at = datetime.now(timezone.utc).isoformat()
    db.commit()

    return {
        "sync_run_id": run.id,
        "status": "success",
        "accounts_updated": accounts_updated,
        "txns_added": txns_added,
        "quarantined_txns": quarantined_txns,
    }


def reauth_connection(
    *,
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: ConnectorTransport,
    conn: InstitutionConnection,
) -> InstitutionConnection:
    inst = validate_institution_id(conn.institution_id)
    if conn.connector_type == "local_session":
        ephemeral_dir = Path(tempfile.mkdtemp(prefix="fin_reauth_"))
        try:
            session_data = transport.run_local_session_login(conn.institution_id, list(inst["allowed_domains"]), ephemeral_dir)
            secret_payload = {"cookies": session_data.get("cookies", {}), "allowed_domains": list(inst["allowed_domains"])}
        finally:
            shutil.rmtree(ephemeral_dir, ignore_errors=True)
        ciphertext, nonce = encrypt_connection_secret(dek, conn.id, conn.connector_type, ctx.user_id, secret_payload)
        conn.encrypted_credentials_blob = ciphertext
        conn.nonce = nonce

    conn.status = "healthy"
    conn.status_message = "Re-authenticated"
    conn.consecutive_failures = 0
    db.commit()
    db.refresh(conn)
    return conn


def delete_connection(
    db: Session,
    ctx: ViewerContext,
    conn: InstitutionConnection,
    *,
    permanent: bool = False,
) -> None:
    conn_id = conn.id
    if conn.connector_type == "plaid" and not permanent:
        conn.status = "archived"
        conn.status_message = "Archived (Plaid token safely preserved for reuse)"
        for acc in db.scalars(select(Account).where(Account.connection_id == conn_id)):
            acc.connection_id = None
        db.add(
            AuditLog(
                household_id=ctx.household_id,
                actor_user_id=ctx.user_id,
                action="connection.archive",
                target_type="institution_connection",
                target_id=conn_id,
                metadata_json="{}",
            )
        )
        db.commit()
        return

    # Purge encrypted credential material locally and write audit log (SEC-19)
    db.delete(conn)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="connection.revoke",
            target_type="institution_connection",
            target_id=conn_id,
            metadata_json="{}",
        )
    )
    db.commit()
