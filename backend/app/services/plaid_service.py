"""Encrypted Plaid Link, Account Reconciliation, and Read-Only Sync Service (v1.9.0)."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AccountLiabilityDetail,
    AuditLog,
    BalanceSnapshot,
    Category,
    Holding,
    InstitutionConnection,
    PlaidConfigRecord,
    PlaidRecurringStream,
    PortfolioStatement,
    Security,
    SyncRun,
    Transaction,
    User,
    new_uuid,
)
from app.db.repository import ViewerContext, get_owned_connection_or_404
from app.errors import ApiError
from app.security.crypto import decrypt_connection_secret, encrypt_connection_secret
from app.services.statement_scanner import suggest_category

logger = logging.getLogger(__name__)
from app.services.transfer_matcher import deduplicate_transactions, match_internal_transfers, tx_texts_match

ALLOWED_PLAID_HOSTS = {"sandbox.plaid.com", "production.plaid.com"}
READ_ONLY_PLAID_PRODUCTS = {"transactions", "investments", "liabilities"}
MAX_TRIAL_ITEMS = 10
_MAX_LOGO_BYTES = 256 * 1024
_BROKERAGE_INSTITUTION_IDS = (
    "schwab",
    "vanguard",
    "fidelity",
    "robinhood_brokerage",
    "etrade",
    "wealthfront",
    "betterment",
    "morgan_stanley",
    "my529",
    "healthequity",
)


def _validate_and_encode_plaid_logo(raw_b64: Any) -> str | None:
    """Validate base64 logo from Plaid (PNG/JPEG only, <= 256 KB; rejects SVG/HTML per SEC-07)."""
    if not isinstance(raw_b64, str) or not raw_b64.strip():
        return None
    clean = "".join(raw_b64.split())
    try:
        decoded = base64.b64decode(clean, validate=True)
    except Exception:
        return None
    if not (0 < len(decoded) <= _MAX_LOGO_BYTES):
        return None
    if decoded.startswith(b"\x89PNG\r\n\x1a\n"):
        mime = "png"
    elif decoded.startswith(b"\xff\xd8\xff"):
        mime = "jpeg"
    else:
        return None
    return f"data:image/{mime};base64,{base64.b64encode(decoded).decode('ascii')}"


def _fetch_plaid_institution_logo(
    transport: PlaidTransport, creds: dict[str, str], raw_institution_id: str | None
) -> str | None:
    """Best-effort fetch of official institution logo via /institutions/get_by_id."""
    rid = (raw_institution_id or "").strip()
    if not rid.startswith("ins_"):
        return None
    try:
        res = transport.post_json(
            creds["env"],
            "/institutions/get_by_id",
            {
                "client_id": creds["client_id"],
                "secret": creds["secret"],
                "institution_id": rid,
                "country_codes": ["US"],
                "options": {"include_optional_metadata": True},
            },
        )
        logo_raw = (res.get("institution") or {}).get("logo")
        return _validate_and_encode_plaid_logo(logo_raw)
    except Exception:
        return None

_CANONICAL_INSTITUTION_IDS = {
    "chase",
    "amex",
    "schwab",
    "vanguard",
    "robinhood_brokerage",
    "robinhood_banking",
    "fidelity",
    "bofa",
    "wells_fargo",
    "citi",
    "capital_one",
    "discover",
    "stanford_fcu",
    "my529",
    "healthequity",
    "sofi",
    "ally",
    "bilt",
    "apple_card",
    "morgan_stanley",
    "etrade",
    "wealthfront",
    "betterment",
    "coinbase",
    "marcus",
    "us_bank",
    "pnc",
    "td_bank",
    "hsbc",
    "paypal",
    "venmo",
}

_PLAID_INS_ID_MAP = {
    "ins_56": "chase",
    "ins_10": "amex",
    "ins_1": "bofa",
    "ins_11": "schwab",
    "ins_5": "citi",
    "ins_4": "wells_fargo",
    "ins_128026": "capital_one",
    "ins_12": "fidelity",
    "ins_115": "vanguard",
    "ins_116530": "schwab",
    "ins_54": "robinhood_brokerage",
    "ins_13": "discover",
}

_INSTITUTION_KEYWORDS: list[tuple[tuple[str, ...], str]] = [
    (("chase", "jpmorgan", "jp morgan"), "chase"),
    (("amex", "american express"), "amex"),
    (("schwab", "charles schwab"), "schwab"),
    (("vanguard",), "vanguard"),
    (("fidelity",), "fidelity"),
    (("bank of america", "bofa"), "bofa"),
    (("wells fargo",), "wells_fargo"),
    (("citibank", "citi"), "citi"),
    (("capital one",), "capital_one"),
    (("discover",), "discover"),
    (("stanford federal credit union", "stanford fcu"), "stanford_fcu"),
    (("my529",), "my529"),
    (("healthequity", "health equity"), "healthequity"),
    (("sofi",), "sofi"),
    (("ally",), "ally"),
    (("bilt",), "bilt"),
    (("apple card", "apple savings"), "apple_card"),
    (("morgan stanley",), "morgan_stanley"),
    (("e*trade", "etrade"), "etrade"),
    (("wealthfront",), "wealthfront"),
    (("betterment",), "betterment"),
    (("coinbase",), "coinbase"),
    (("marcus",), "marcus"),
    (("us bank", "u.s. bank"), "us_bank"),
    (("pnc",), "pnc"),
    (("td bank",), "td_bank"),
    (("hsbc",), "hsbc"),
    (("paypal",), "paypal"),
    (("venmo",), "venmo"),
]


def normalize_institution_id(
    raw_id: str | None,
    institution_name: str | None = None,
    account_class: str | None = None,
) -> str:
    """Normalize a Plaid `ins_*` ID or institution name to a canonical Fin institution ID, or 'custom'."""
    rid = (raw_id or "").strip().lower()
    # Always check institution_name keywords FIRST so human-readable names win over ins_* guesses
    haystack = " ".join(part for part in (institution_name or "", "" if rid.startswith("ins_") else rid) if part).lower()
    if haystack:
        if "robinhood" in haystack:
            if account_class in ("depository", "credit") or any(w in haystack for w in ("bank", "cash", "spend")):
                return "robinhood_banking"
            return "robinhood_brokerage"
        for keywords, canonical in _INSTITUTION_KEYWORDS:
            if any(re.search(rf"(?<![a-z0-9]){re.escape(kw)}(?![a-z0-9])", haystack) for kw in keywords):
                return canonical

    if rid in _CANONICAL_INSTITUTION_IDS:
        return rid
    if rid in _PLAID_INS_ID_MAP:
        mapped = _PLAID_INS_ID_MAP[rid]
        if mapped == "robinhood_brokerage" and account_class in ("depository", "credit"):
            return "robinhood_banking"
        return mapped
    return "custom"


def _heal_connection_institution(db: Session, conn: InstitutionConnection) -> None:
    """Re-normalize conn.institution_id and linked accounts when display_name maps to a canonical institution."""
    if not conn.display_name:
        return
    healed = normalize_institution_id(None, conn.display_name)
    if healed != "custom" and healed != conn.institution_id:
        conn.institution_id = healed
        for acc in db.scalars(select(Account).where(Account.connection_id == conn.id)):
            if acc.institution_id != healed:
                acc.institution_id = healed


class PlaidItemLoginRequired(Exception):
    """Raised when Plaid returns ITEM_LOGIN_REQUIRED."""


class PlaidTransport(Protocol):
    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]: ...


class DefaultPlaidTransport:
    """Hardened HTTPS transport strictly restricted to sandbox.plaid.com and production.plaid.com."""

    def post_json(self, env: str, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        if env not in ("sandbox", "production"):
            raise ApiError("VALIDATION_ERROR", f"Invalid Plaid environment: {env!r}", status_code=422)
        url = f"https://{env}.plaid.com{path}"
        parsed = urlparse(url)
        if parsed.scheme != "https" or parsed.hostname not in ALLOWED_PLAID_HOSTS:
            raise ApiError("FORBIDDEN", "Disallowed Plaid endpoint host.", status_code=403)
        from app.services.egress_monitor import egress_monitor

        allowed, reason = egress_monitor.check_outbound(url, provider="plaid", method="POST")
        if not allowed:
            raise ApiError("EGRESS_BLOCKED", f"Outbound Plaid request blocked ({reason}).", status_code=403)
        try:
            with httpx.Client(timeout=20.0, follow_redirects=False) as client:
                resp = client.post(url, json=payload, headers={"Content-Type": "application/json"})
        except httpx.HTTPError as exc:
            raise ApiError("CONNECTOR_ERROR", f"Plaid network error: {type(exc).__name__}", status_code=502)
        egress_monitor.record_allowed(
            url,
            provider="plaid",
            method="POST",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )

        try:
            data = resp.json()
        except Exception:
            data = {}
        if resp.status_code >= 400:
            err_code = str(data.get("error_code") or "")
            err_msg = str(data.get("error_message") or data.get("display_message") or f"Plaid HTTP {resp.status_code}")
            if err_code == "ITEM_LOGIN_REQUIRED" or _is_reauth_error_msg(err_msg) or _is_reauth_error_msg(err_code):
                raise PlaidItemLoginRequired(err_msg)
            raise ApiError("CONNECTOR_ERROR", f"Plaid error ({err_code or resp.status_code}): {err_msg}", status_code=502)
        return dict(data)


def _to_minor(val: Any) -> int:
    if val is None:
        return 0
    dec = Decimal(str(val))
    return int((dec * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _mask_client_id(client_id: str) -> str:
    s = client_id.strip()
    if len(s) <= 8:
        return s[:2] + "***"
    return f"{s[:4]}...{s[-4:]}"


def _map_plaid_account_class(p_type: str, p_subtype: str | None) -> tuple[str, str, bool]:
    t = (p_type or "").lower()
    sub = (p_subtype or "other").lower()
    if t == "credit":
        return "credit", sub or "credit_card", True
    if t == "loan":
        return "liability", sub or "loan", True
    if t == "investment":
        if any(k in sub for k in ("401k", "403b", "ira", "roth", "pension", "retirement")):
            return "retirement", sub, False
        return "investment", sub or "brokerage", False
    return "depository", sub or "checking", False


def _get_plaid_config_record(db: Session, ctx: ViewerContext) -> PlaidConfigRecord | None:
    return db.scalar(
        select(PlaidConfigRecord).where(
            and_(
                PlaidConfigRecord.household_id == ctx.household_id,
                PlaidConfigRecord.owner_user_id == ctx.user_id,
            )
        )
    )


def _decrypt_plaid_config_blob(dek: bytes, rec: PlaidConfigRecord, ctx: ViewerContext) -> dict[str, Any]:
    try:
        return decrypt_connection_secret(
            dek, rec.id, "plaid_config", ctx.user_id, rec.encrypted_secret_blob, rec.nonce
        )
    except Exception:
        return decrypt_connection_secret(
            dek, rec.id, "plaid_config", ctx.household_id, rec.encrypted_secret_blob, rec.nonce
        )


def get_plaid_config(db: Session, ctx: ViewerContext, dek: bytes | None = None) -> dict[str, Any]:
    rec = _get_plaid_config_record(db, ctx)
    owner_display_name = db.scalar(select(User.display_name).where(User.id == ctx.user_id))
    item_count = int(
        db.scalar(
            select(func.count(InstitutionConnection.id)).where(
                and_(
                    InstitutionConnection.household_id == ctx.household_id,
                    InstitutionConnection.owner_user_id == ctx.user_id,
                    InstitutionConnection.connector_type == "plaid",
                    InstitutionConnection.status != "archived",
                )
            )
        )
        or 0
    )
    if rec is None:
        return {
            "configured": False,
            "env": "sandbox",
            "client_id_masked": "",
            "has_sandbox_secret": False,
            "has_production_secret": False,
            "item_count": item_count,
            "max_trial_items": MAX_TRIAL_ITEMS,
            "owner_display_name": owner_display_name,
        }
    has_sandbox = False
    has_prod = False
    if dek is not None:
        try:
            data = _decrypt_plaid_config_blob(dek, rec, ctx)
            secrets_map = dict(data.get("secrets") or {})
            if not secrets_map and data.get("secret"):
                secrets_map[str(data.get("env") or "sandbox")] = str(data["secret"])
            has_sandbox = bool(secrets_map.get("sandbox"))
            has_prod = bool(secrets_map.get("production"))
        except Exception:
            pass
    return {
        "configured": True,
        "env": rec.env,
        "client_id_masked": rec.client_id_masked,
        "has_sandbox_secret": has_sandbox,
        "has_production_secret": has_prod,
        "item_count": item_count,
        "max_trial_items": MAX_TRIAL_ITEMS,
        "owner_display_name": owner_display_name,
    }


def save_plaid_config(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    *,
    client_id: str | None = None,
    secret: str | None = None,
    env: str = "sandbox",
) -> dict[str, Any]:
    if env not in ("sandbox", "production"):
        raise ApiError("VALIDATION_ERROR", "env must be 'sandbox' or 'production'.", status_code=422)

    rec = _get_plaid_config_record(db, ctx)
    existing_data: dict[str, Any] = {}
    if rec is not None:
        try:
            existing_data = _decrypt_plaid_config_blob(dek, rec, ctx)
        except Exception:
            existing_data = {}

    secrets_map: dict[str, str] = {
        k: str(v) for k, v in dict(existing_data.get("secrets") or {}).items() if v
    }
    if not secrets_map and existing_data.get("secret"):
        secrets_map[str(existing_data.get("env") or "sandbox")] = str(existing_data["secret"])

    if secret and secret.strip():
        secrets_map[env] = secret.strip()

    active_secret = secrets_map.get(env, "")
    if not active_secret:
        raise ApiError("VALIDATION_ERROR", f"Secret is required for {env} environment.", status_code=422)

    cid = (client_id or "").strip() or str(existing_data.get("client_id") or "").strip()
    if not cid:
        raise ApiError("VALIDATION_ERROR", "client_id is required.", status_code=422)

    payload = {"client_id": cid, "env": env, "secrets": secrets_map, "secret": active_secret}
    if rec is None:
        rec_id = new_uuid()
        blob, nonce = encrypt_connection_secret(dek, rec_id, "plaid_config", ctx.user_id, payload)
        rec = PlaidConfigRecord(
            id=rec_id,
            household_id=ctx.household_id,
            owner_user_id=ctx.user_id,
            env=env,
            client_id_masked=_mask_client_id(cid),
            encrypted_secret_blob=blob,
            nonce=nonce,
        )
        db.add(rec)
    else:
        blob, nonce = encrypt_connection_secret(dek, rec.id, "plaid_config", ctx.user_id, payload)
        rec.env = env
        rec.client_id_masked = _mask_client_id(cid)
        rec.encrypted_secret_blob = blob
        rec.nonce = nonce
        rec.updated_at = datetime.now(timezone.utc).isoformat()

    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="plaid.config_update",
            target_type="plaid_config",
            target_id=rec.id,
            metadata_json=json.dumps({"env": env}),
        )
    )
    db.commit()
    return get_plaid_config(db, ctx, dek=dek)


def load_plaid_credentials(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    *,
    env_override: str | None = None,
) -> dict[str, str]:
    rec = _get_plaid_config_record(db, ctx)
    if rec is None:
        raise ApiError("VALIDATION_ERROR", "Plaid API credentials are not configured yet.", status_code=422)
    data = _decrypt_plaid_config_blob(dek, rec, ctx)
    target_env = env_override if env_override in ("sandbox", "production") else str(data.get("env") or rec.env)
    secrets_map = dict(data.get("secrets") or {})
    secret_val = str(secrets_map.get(target_env) or data.get("secret") or "")
    if not secret_val:
        raise ApiError("VALIDATION_ERROR", f"No Plaid secret saved for {target_env} environment.", status_code=422)
    return {"client_id": str(data["client_id"]), "secret": secret_val, "env": target_env}


def create_link_token(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    *,
    connection_id: str | None = None,
    products: list[str] | None = None,
) -> dict[str, Any]:
    creds = load_plaid_credentials(db, ctx, dek)
    payload: dict[str, Any] = {
        "client_id": creds["client_id"],
        "secret": creds["secret"],
        "user": {"client_user_id": ctx.user_id},
        "client_name": "Fin Personal Wealth",
        "country_codes": ["US"],
        "language": "en",
    }
    if connection_id:
        conn = get_owned_connection_or_404(db, ctx, connection_id)
        secret = decrypt_connection_secret(
            dek, conn.id, conn.connector_type, conn.owner_user_id, conn.encrypted_credentials_blob, conn.nonce
        )
        creds = load_plaid_credentials(db, ctx, dek, env_override=secret.get("env"))
        payload["client_id"] = creds["client_id"]
        payload["secret"] = creds["secret"]
        payload["access_token"] = str(secret["access_token"])
        explicit_prods = set(products or [])
        add_prods: list[str] = []
        if conn.status != "needs_reauth" or bool(explicit_prods):
            linked_accs = list(db.scalars(select(Account).where(Account.connection_id == conn.id)))
            has_inv = conn.institution_id in _BROKERAGE_INSTITUTION_IDS or any(
                a.account_class in ("investment", "retirement") for a in linked_accs
            )
            has_liab = any(a.account_class in ("credit", "liability") or a.is_liability for a in linked_accs)
            if has_inv or "investments" in explicit_prods:
                add_prods.append("investments")
            if has_liab or "liabilities" in explicit_prods:
                add_prods.append("liabilities")

            # Pre-flight capability intersection via /item/get and /institutions/get_by_id (non-fatal if mocked/unavailable)
            if add_prods:
                try:
                    item_res = transport.post_json(
                        creds["env"],
                        "/item/get",
                        {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": str(secret["access_token"])},
                    )
                    item_obj = item_res.get("item") or {}
                    avail = set(item_obj.get("available_products") or [])
                    billed = set(item_obj.get("billed_products") or [])
                    consented = set(item_obj.get("consented_products") or [])
                    supported = avail | billed | consented
                    raw_inst_id = item_obj.get("institution_id")
                    if raw_inst_id:
                        try:
                            inst_res = transport.post_json(
                                creds["env"],
                                "/institutions/get_by_id",
                                {
                                    "client_id": creds["client_id"],
                                    "secret": creds["secret"],
                                    "institution_id": str(raw_inst_id),
                                    "country_codes": ["US"],
                                },
                            )
                            inst_prods = set((inst_res.get("institution") or {}).get("products") or [])
                            if inst_prods:
                                supported = (supported & inst_prods) if supported else inst_prods
                        except Exception:
                            pass
                    if supported:
                        add_prods = [p for p in add_prods if p in supported]
                    if consented:
                        add_prods = [p for p in add_prods if p not in consented or p in explicit_prods]
                except PlaidItemLoginRequired as exc:
                    conn.status = "needs_reauth"
                    conn.status_message = str(exc) or "Plaid login required"
                    db.commit()
                    raise ApiError(
                        "ITEM_LOGIN_REQUIRED",
                        "This connection requires re-authentication via Plaid Link before upgrading products. Click Re-auth first.",
                        status_code=409,
                    )
                except Exception:
                    pass

        if add_prods:
            payload["additional_consented_products"] = add_prods
    else:
        prods = products or ["transactions"]
        invalid = [p for p in prods if p not in READ_ONLY_PLAID_PRODUCTS]
        if invalid:
            raise ApiError("VALIDATION_ERROR", f"Only read-only Plaid products are allowed: {sorted(READ_ONLY_PLAID_PRODUCTS)}", status_code=422)
        payload["products"] = prods
        opt_prods = [p for p in ("investments", "liabilities") if p not in prods]
        if opt_prods:
            payload["optional_products"] = opt_prods

    try:
        res = transport.post_json(creds["env"], "/link/token/create", payload)
    except ApiError as exc:
        if connection_id and payload.get("additional_consented_products"):
            msg_low = (exc.message or "").lower()
            if "invalid_field" in msg_low or "not supported" in msg_low:
                cur_add = list(payload["additional_consented_products"])
                offending = [p for p in cur_add if p in msg_low]
                if offending:
                    remaining = [p for p in cur_add if p not in offending]
                else:
                    remaining = []
                if remaining:
                    payload["additional_consented_products"] = remaining
                else:
                    payload.pop("additional_consented_products", None)
                res = transport.post_json(creds["env"], "/link/token/create", payload)
            else:
                raise
        else:
            raise
    return {"link_token": str(res["link_token"]), "expiration": res.get("expiration")}


def exchange_public_token(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    *,
    public_token: str,
    institution_name: str | None = None,
    institution_id: str | None = None,
) -> dict[str, Any]:
    creds = load_plaid_credentials(db, ctx, dek)
    try:
        ex_res = transport.post_json(
            creds["env"],
            "/item/public_token/exchange",
            {"client_id": creds["client_id"], "secret": creds["secret"], "public_token": public_token},
        )
    except PlaidItemLoginRequired as exc:
        raise ApiError(
            "ITEM_LOGIN_REQUIRED",
            str(exc) or "Plaid login required during token exchange.",
            status_code=409,
        )
    access_token = str(ex_res["access_token"])
    item_id = str(ex_res.get("item_id") or "")

    conn_id = new_uuid()
    blob, nonce = encrypt_connection_secret(
        dek,
        conn_id,
        "plaid",
        ctx.user_id,
        {"access_token": access_token, "item_id": item_id, "cursor": None, "env": creds["env"]},
    )
    norm_inst_id = normalize_institution_id(institution_id, institution_name)
    logo_data_url = _fetch_plaid_institution_logo(transport, creds, institution_id)
    conn = InstitutionConnection(
        id=conn_id,
        household_id=ctx.household_id,
        owner_user_id=ctx.user_id,
        institution_id=norm_inst_id[:64],
        connector_type="plaid",
        display_name=(institution_name or "Plaid Institution")[:160],
        external_item_id=item_id[:128] or None,
        encrypted_credentials_blob=blob,
        nonce=nonce,
        status="healthy",
        status_message="Connected via Plaid Link",
        logo_data_url=logo_data_url,
    )
    db.add(conn)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="plaid.item_exchange",
            target_type="institution_connection",
            target_id=conn.id,
            metadata_json=json.dumps({"institution_id": conn.institution_id, "display_name": conn.display_name}),
        )
    )
    db.commit()
    db.refresh(conn)

    acct_res = transport.post_json(
        creds["env"],
        "/accounts/get",
        {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
    )
    existing_accounts = list(
        db.scalars(
            select(Account).where(
                and_(
                    Account.household_id == ctx.household_id,
                    or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                    Account.is_active.is_(True),
                    Account.is_hidden.is_(False),
                )
            )
        )
    )

    discovered: list[dict[str, Any]] = []
    for pa in acct_res.get("accounts", []):
        p_acc_id = str(pa["account_id"])
        mask = str(pa.get("mask") or "").strip()[:4] or None
        acc_class, acc_sub, is_liab = _map_plaid_account_class(str(pa.get("type") or ""), pa.get("subtype"))
        balances = pa.get("balances") or {}
        bal_minor = _to_minor(balances.get("current") if balances.get("current") is not None else balances.get("available"))
        ccy = str(balances.get("iso_currency_code") or "USD")[:3].upper()

        match_acc: Account | None = None
        if mask:
            match_acc = next(
                (a for a in existing_accounts if (a.mask_last4 or "").strip() == mask and a.account_class == acc_class),
                None,
            ) or next((a for a in existing_accounts if (a.mask_last4 or "").strip() == mask), None)

        discovered.append(
            {
                "plaid_account_id": p_acc_id,
                "name": str(pa.get("name") or "Account"),
                "official_name": pa.get("official_name"),
                "mask_last4": mask,
                "account_class": acc_class,
                "subtype": acc_sub,
                "is_liability": is_liab,
                "balance_minor": bal_minor,
                "currency": ccy,
                "suggested_existing_account_id": match_acc.id if match_acc else None,
                "suggested_existing_account_name": match_acc.name if match_acc else None,
            }
        )

    return {
        "connection": {
            "id": conn.id,
            "institution_id": conn.institution_id,
            "connector_type": conn.connector_type,
            "display_name": conn.display_name,
            "status": conn.status,
            "status_message": conn.status_message,
            "last_synced_at": conn.last_synced_at,
            "consent_expires_at": conn.consent_expires_at,
            "logo_data_url": conn.logo_data_url,
            "account_count": 0,
        },
        "discovered_accounts": discovered,
    }


def _resolve_category(db: Session, household_id: str, cat_name: str, is_income: bool, cache: dict[str, Category]) -> Category:
    from app.services.category_normalizer import canonical_category_name

    canon = canonical_category_name(cat_name)
    key = canon.lower()
    if key in cache:
        return cache[key]
    cat = Category(household_id=household_id, name=canon[:80], group_type="income" if is_income else "expense")
    db.add(cat)
    db.flush()
    cache[key] = cat
    return cat


NON_OAUTH_2FA_INSTITUTIONS = frozenset({"my529"})


def _is_reauth_error_msg(msg: str | None) -> bool:
    low = (msg or "").lower()
    return any(tok in low for tok in ("item_login_required", "login details", "update mode", "mfa"))


def switch_connection_to_statement(
    db: Session,
    ctx: ViewerContext,
    connection_id: str,
) -> InstitutionConnection:
    """Convert a fragile Plaid/aggregator connection to statement-only tracking without losing linked accounts or history."""
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    conn.connector_type = "csv_upload"
    conn.status = "healthy"
    conn.encrypted_credentials_blob = b""
    conn.nonce = b""
    conn.status_message = "Tracked via statements & bank transfers (non-OAuth 2FA Plaid sync disabled)"
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="connection.switch_to_statement",
            target_type="institution_connection",
            target_id=conn.id,
            metadata_json=json.dumps({"institution_id": conn.institution_id}),
        )
    )
    db.commit()
    db.refresh(conn)
    return conn


def sync_plaid_connection(
    *,
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    conn: InstitutionConnection,
    is_batch_sync: bool = False,
) -> dict[str, Any]:
    """Execute incremental Plaid sync (accounts, transactions/sync, investments/holdings/get)."""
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

    _conn_label_low = f"{conn.institution_id or ''} {getattr(conn, 'institution_name', None) or ''} {conn.display_name or ''}".lower()
    is_my529_conn = any(tok in _conn_label_low for tok in ("my529", "utah educational", "uesp", "529"))
    is_non_oauth_2fa = (
        (conn.institution_id or "").lower() in NON_OAUTH_2FA_INSTITUTIONS
        or any(tok in _conn_label_low for tok in ("my529", "utah educational", "uesp"))
    )
    if is_batch_sync and is_non_oauth_2fa:
        recently_synced = False
        if conn.last_synced_at:
            try:
                last_dt = datetime.fromisoformat(conn.last_synced_at.replace("Z", "+00:00"))
                if (datetime.now(timezone.utc) - last_dt) < timedelta(days=7):
                    recently_synced = True
            except ValueError:
                pass
        if conn.status in ("needs_reauth", "error") or recently_synced:
            run.status = "skipped_cooldown"
            run.finished_at = now_iso
            db.commit()
            return {
                "sync_run_id": run.id,
                "status": "skipped_cooldown",
                "accounts_updated": 0,
                "txns_added": 0,
                "inv_txns_synced": 0,
                "inv_txns_raw": 0,
                "quarantined_txns": 0,
                "holdings_synced": 0,
                "liabilities_updated": 0,
                "recurring_streams_synced": 0,
                "investments_consent_needed": False,
            }

    secret = decrypt_connection_secret(
        dek, conn.id, conn.connector_type, conn.owner_user_id, conn.encrypted_credentials_blob, conn.nonce
    )
    creds = load_plaid_credentials(db, ctx, dek, env_override=secret.get("env"))
    access_token = str(secret["access_token"])
    cursor = secret.get("cursor")

    accounts_updated = 0
    txns_added = 0
    holdings_synced = 0
    inv_txns_raw = 0
    inv_txns_saved = 0
    inv_trades_skipped = 0
    inv_other_skipped = 0
    inv_txns_err: str | None = None
    liabilities_updated = 0
    recurring_streams_synced = 0
    investments_consent_needed = False
    investments_unsupported = False
    investments_checked_empty = False
    partial_mfa_notice = False

    try:
        # 1. Refresh account balances
        acct_res = transport.post_json(
            creds["env"],
            "/accounts/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
        )
        conn_accounts = list(
            db.scalars(
                select(Account).where(and_(Account.household_id == ctx.household_id, Account.connection_id == conn.id))
            )
        )
        linked_accounts = {a.external_account_id: a for a in conn_accounts if a.external_account_id}
        plaid_accts = list(acct_res.get("accounts", []))
        matched_acc_ids: set[str] = set()
        today_dt = date.today()
        for pa in plaid_accts:
            ext_id = f"plaid:{pa['account_id']}"
            acc = linked_accounts.get(ext_id)
            if acc is None:
                pa_mask = str(pa.get("mask") or "").strip()
                unmatched = [a for a in conn_accounts if a.id not in matched_acc_ids]
                if pa_mask:
                    acc = next((a for a in unmatched if (a.mask_last4 or "").strip() == pa_mask), None)
                if acc is None and len(plaid_accts) == 1 and len(conn_accounts) == 1 and len(unmatched) == 1:
                    acc = unmatched[0]
                if acc is not None:
                    if acc.external_account_id in linked_accounts:
                        del linked_accounts[acc.external_account_id]
                    acc.external_account_id = ext_id
                    linked_accounts[ext_id] = acc
            if acc is None:
                continue
            matched_acc_ids.add(acc.id)
            balances = pa.get("balances") or {}
            bal_minor = _to_minor(balances.get("current") if balances.get("current") is not None else balances.get("available"))
            acc.current_balance_minor = bal_minor
            acc.sync_health = "fresh"
            acc.last_synced_at = now_iso
            existing_snap = db.scalar(
                select(BalanceSnapshot).where(and_(BalanceSnapshot.account_id == acc.id, BalanceSnapshot.snapshot_date == today_dt))
            )
            if existing_snap:
                existing_snap.balance_minor = bal_minor
                existing_snap.source = "plaid"
            else:
                db.add(BalanceSnapshot(account_id=acc.id, snapshot_date=today_dt, balance_minor=bal_minor, source="plaid"))
            accounts_updated += 1

        # 2. Incremental /transactions/sync (best-effort for investment-only items that return PRODUCTS_NOT_SUPPORTED)
        cat_cache = {
            c.name.strip().lower(): c
            for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
        }
        try:
            has_more = True
            while has_more:
                sync_payload: dict[str, Any] = {
                    "client_id": creds["client_id"],
                    "secret": creds["secret"],
                    "access_token": access_token,
                }
                if cursor:
                    sync_payload["cursor"] = cursor
                tx_res = transport.post_json(creds["env"], "/transactions/sync", sync_payload)

                for ptx in list(tx_res.get("added", [])) + list(tx_res.get("modified", [])):
                    ext_acc_id = f"plaid:{ptx['account_id']}"
                    acc = linked_accounts.get(ext_acc_id)
                    if acc is None:
                        continue
                    ext_tx_id = f"plaid:{ptx['transaction_id']}"
                    # Plaid positive = debit/outflow, negative = credit/inflow -> negate for Fin
                    amt_minor = -_to_minor(ptx.get("amount"))
                    desc = str(ptx.get("name") or ptx.get("merchant_name") or "Transaction")[:160]
                    from app.services.statement_scanner import is_balance_or_summary_row

                    if is_balance_or_summary_row(desc):
                        continue
                    merch = str(ptx.get("merchant_name") or desc)[:160]
                    posted_dt = date.fromisoformat(str(ptx.get("date") or today_dt.isoformat()))
                    status_val = "pending" if ptx.get("pending") else "posted"

                    pfc = ptx.get("personal_finance_category") or {}
                    raw_cat = pfc.get("primary") or (ptx.get("category") or [None])[0]
                    cat_name = str(raw_cat).replace("_", " ").title() if raw_cat else suggest_category(desc, amt_minor)
                    cat = _resolve_category(db, ctx.household_id, cat_name, amt_minor > 0, cat_cache)

                    existing_tx = db.scalar(
                        select(Transaction).where(and_(Transaction.account_id == acc.id, Transaction.external_tx_id == ext_tx_id))
                    )
                    if existing_tx is not None:
                        existing_tx.amount_minor = amt_minor
                        existing_tx.posted_date = posted_dt
                        existing_tx.status = status_val
                        existing_tx.category_id = cat.id
                        existing_tx.merchant_normalized = merch
                    else:
                        # Adopt matching active non-Plaid statement/manual row in-place to avoid duplicates
                        non_plaid_cands = list(
                            db.scalars(
                                select(Transaction).where(
                                    and_(
                                        Transaction.account_id == acc.id,
                                        Transaction.external_tx_id.is_(None),
                                        Transaction.status.notin_(("removed", "split_parent")),
                                        Transaction.amount_minor == amt_minor,
                                    )
                                )
                            )
                        )
                        adopted = next(
                            (
                                cand
                                for cand in non_plaid_cands
                                if abs((posted_dt - cand.posted_date).days) <= 3
                                and tx_texts_match(
                                    merch or desc,
                                    cand.merchant_normalized or cand.description_raw or cand.merchant_raw,
                                )
                            ),
                            None,
                        )
                        if adopted is not None:
                            adopted.external_tx_id = ext_tx_id
                            adopted.idempotency_fingerprint = ext_tx_id
                            adopted.posted_date = posted_dt
                            adopted.status = status_val
                            adopted.category_id = cat.id
                            adopted.merchant_normalized = merch
                        else:
                            db.add(
                                Transaction(
                                    household_id=ctx.household_id,
                                    account_id=acc.id,
                                    external_tx_id=ext_tx_id,
                                    idempotency_fingerprint=ext_tx_id,
                                    posted_date=posted_dt,
                                    amount_minor=amt_minor,
                                    currency=acc.currency or "USD",
                                    status=status_val,
                                    merchant_raw=desc,
                                    merchant_normalized=merch,
                                    description_raw=desc,
                                    category_id=cat.id,
                                )
                            )
                            txns_added += 1

                for rem in tx_res.get("removed", []):
                    ext_tx_id = f"plaid:{rem.get('transaction_id')}"
                    rem_tx = db.scalar(
                        select(Transaction).where(
                            and_(Transaction.household_id == ctx.household_id, Transaction.external_tx_id == ext_tx_id)
                        )
                    )
                    if rem_tx is not None:
                        rem_tx.status = "removed"

                cursor = tx_res.get("next_cursor") or cursor
                has_more = bool(tx_res.get("has_more", False))
        except PlaidItemLoginRequired:
            if accounts_updated == 0:
                raise
            partial_mfa_notice = True
        except ApiError:
            pass

        # 3. Best-effort /investments/holdings/get when investment/retirement accounts or brokerages are linked
        is_inv_conn = conn.institution_id in _BROKERAGE_INSTITUTION_IDS
        if is_inv_conn or any(a.account_class in ("investment", "retirement") for a in linked_accounts.values()):
            _sec_subtype_map = {
                "etf": "etf",
                "mutual fund": "mutual_fund",
                "common stock": "us_equity",
                "equity": "us_equity",
                "money market": "cash",
                "bond": "fixed_income",
                "treasury": "fixed_income",
            }
            _sec_type_map = {
                "equity": "us_equity",
                "etf": "etf",
                "mutual fund": "mutual_fund",
                "fixed income": "fixed_income",
                "cash": "cash",
            }
            try:
                inv_res = transport.post_json(
                    creds["env"],
                    "/investments/holdings/get",
                    {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
                )
                sec_by_plaid_id = {str(s["security_id"]): s for s in inv_res.get("securities", [])}
                for ph in inv_res.get("holdings", []):
                    acc = linked_accounts.get(f"plaid:{ph['account_id']}")
                    p_sec = sec_by_plaid_id.get(str(ph.get("security_id") or ""))
                    if acc is None or p_sec is None:
                        continue
                    sym = str(p_sec.get("ticker_symbol") or p_sec.get("name") or "UNKNOWN")[:32].upper()
                    sub_key = str(p_sec.get("subtype") or "").strip().lower()
                    type_key = str(p_sec.get("type") or "").strip().lower()
                    asset_cls = _sec_subtype_map.get(sub_key) or _sec_type_map.get(type_key, "other")
                    sec_row = db.scalar(select(Security).where(Security.symbol == sym))
                    if sec_row is None:
                        sec_row = Security(
                            symbol=sym,
                            name=str(p_sec.get("name") or sym)[:160],
                            asset_class=asset_cls,
                            currency="USD",
                        )
                        db.add(sec_row)
                        db.flush()
                    elif sec_row.asset_class == "other" and asset_cls != "other":
                        sec_row.asset_class = asset_cls
                    qty_str = str(ph.get("quantity") or "0")
                    price_str = str(ph.get("institution_price") or "0")
                    mv_minor = _to_minor(ph.get("institution_value"))
                    if mv_minor <= 0:
                        try:
                            computed = _to_minor(Decimal(qty_str) * Decimal(price_str))
                            if computed > 0:
                                mv_minor = computed
                        except Exception:
                            pass
                    cb_minor = _to_minor(ph.get("cost_basis")) if ph.get("cost_basis") is not None else None
                    existing_h = db.scalar(
                        select(Holding).where(and_(Holding.account_id == acc.id, Holding.security_id == sec_row.id))
                    )
                    if existing_h is None:
                        db.add(
                            Holding(
                                account_id=acc.id,
                                security_id=sec_row.id,
                                quantity_decimal=qty_str,
                                unit_price_decimal=price_str,
                                market_value_minor=mv_minor,
                                cost_basis_minor=cb_minor,
                                as_of=today_dt.isoformat(),
                                quote_source="plaid",
                            )
                        )
                    else:
                        existing_h.quantity_decimal = qty_str
                        existing_h.unit_price_decimal = price_str
                        existing_h.market_value_minor = mv_minor
                        if cb_minor is not None:
                            existing_h.cost_basis_minor = cb_minor
                        existing_h.as_of = today_dt.isoformat()
                    holdings_synced += 1
                if holdings_synced == 0:
                    investments_checked_empty = True
            except PlaidItemLoginRequired:
                if accounts_updated == 0:
                    raise
                partial_mfa_notice = True
            except ApiError as exc:
                msg_up = (exc.message or "").upper()
                if "PRODUCTS_NOT_SUPPORTED" in msg_up or "NOT_SUPPORTED" in msg_up or "NO_INVESTMENT_ACCOUNTS" in msg_up:
                    investments_unsupported = True
                elif "ADDITIONAL_CONSENT_REQUIRED" in msg_up or "CONSENT" in msg_up:
                    investments_consent_needed = True

            # 3b. Best-effort /investments/transactions/get (paginated trailing 180d contributions/vests/deposits)
            if not is_my529_conn:
                try:
                    all_inv_txns: list[dict[str, Any]] = []
                    inv_sec_by_id: dict[str, dict[str, Any]] = {}
                    offset = 0
                    for _page in range(10):
                        inv_tx_res = transport.post_json(
                            creds["env"],
                            "/investments/transactions/get",
                            {
                                "client_id": creds["client_id"],
                                "secret": creds["secret"],
                                "access_token": access_token,
                                "start_date": (today_dt - timedelta(days=180)).isoformat(),
                                "end_date": today_dt.isoformat(),
                                "options": {"count": 100, "offset": offset},
                            },
                        )
                        for sec_obj in inv_tx_res.get("securities", []):
                            if sec_obj.get("security_id"):
                                inv_sec_by_id[str(sec_obj["security_id"])] = sec_obj
                        page_txns = list(inv_tx_res.get("investment_transactions", []))
                        if not page_txns:
                            break
                        all_inv_txns.extend(page_txns)
                        total_inv_txns = int(inv_tx_res.get("total_investment_transactions") or len(all_inv_txns))
                        if len(all_inv_txns) >= total_inv_txns or len(all_inv_txns) >= 1000:
                            break
                        offset += len(page_txns)

                    inv_txns_raw = len(all_inv_txns)
                    for itx in all_inv_txns:
                        acc = linked_accounts.get(f"plaid:{itx.get('account_id')}")
                        if acc is None:
                            inv_other_skipped += 1
                            continue
                        itype = str(itx.get("type") or "").lower()
                        isub = str(itx.get("subtype") or "").lower()
                        iname = str(itx.get("name") or "").lower()
                        sec_info = inv_sec_by_id.get(str(itx.get("security_id") or "")) or {}
                        from app.services.portfolio_math import _is_equity_trade_text, _is_rsu_vest_text

                        ext_inv_tx_id = f"plaid_inv:{itx.get('investment_transaction_id')}"
                        existing_itx = db.scalar(
                            select(Transaction).where(
                                and_(Transaction.account_id == acc.id, Transaction.external_tx_id == ext_inv_tx_id)
                            )
                        )
                        if (
                            itype in ("buy", "sell")
                            or isub in ("buy", "sell", "dividend reinvestment")
                            or _is_equity_trade_text(iname)
                        ):
                            if existing_itx is not None:
                                existing_itx.status = "removed"
                                existing_itx.is_excluded_from_cashflow = True
                            inv_trades_skipped += 1
                            continue

                        is_rsu_or_vest = _is_rsu_vest_text(iname) or isub == "stock distribution"
                        is_inflow = (
                            itype == "transfer"
                            or isub in ("stock distribution", "transfer", "deposit", "contribution")
                            or (itype == "cash" and isub in ("contribution", "deposit", "transfer"))
                            or any(
                                w in iname
                                for w in (
                                    "contribution",
                                    "deposit",
                                    "vest",
                                    "transfer in",
                                    "stock plan",
                                    "rsu",
                                    "gsu",
                                    "lapse",
                                    "equity award",
                                    "restricted stock",
                                    "journal",
                                    "share deposit",
                                )
                            )
                        )
                        raw_amt = Decimal(str(itx.get("amount") or "0"))
                        inflow_minor = abs(_to_minor(raw_amt))
                        if inflow_minor <= 0:
                            qty = abs(Decimal(str(itx.get("quantity") or "0")))
                            px = abs(Decimal(str(itx.get("price") or "0")))
                            if px <= 0:
                                px = abs(Decimal(str(sec_info.get("close_price") or "0")))
                            if qty > 0 and px > 0:
                                inflow_minor = _to_minor(qty * px)
                        if not is_inflow or inflow_minor <= 0:
                            inv_other_skipped += 1
                            continue
                        cat_name = "RSU / Equity Vesting" if is_rsu_or_vest else "Investment Contribution"
                        cat = _resolve_category(db, ctx.household_id, cat_name, True, cat_cache)
                        if existing_itx is not None:
                            if existing_itx.amount_minor <= 0:
                                existing_itx.amount_minor = inflow_minor
                            if is_rsu_or_vest:
                                existing_itx.category_id = cat.id
                            inv_txns_saved += 1
                        else:
                            desc = str(itx.get("name") or "Investment Contribution")[:160]
                            posted_dt = date.fromisoformat(str(itx.get("date") or today_dt.isoformat()))
                            db.add(
                                Transaction(
                                    household_id=ctx.household_id,
                                    account_id=acc.id,
                                    external_tx_id=ext_inv_tx_id,
                                    idempotency_fingerprint=ext_inv_tx_id,
                                    posted_date=posted_dt,
                                    amount_minor=inflow_minor,
                                    currency=acc.currency or "USD",
                                    status="posted",
                                    merchant_raw=desc,
                                    merchant_normalized=desc,
                                    description_raw=desc,
                                    category_id=cat.id,
                                    is_internal_transfer=True,
                                )
                            )
                            inv_txns_saved += 1
                    # Sum YTD dividends/distributions per account and upsert into current month's PortfolioStatement
                    div_by_acc: dict[str, int] = {}
                    for itx in all_inv_txns:
                        acc = linked_accounts.get(f"plaid:{itx.get('account_id')}")
                        if acc is None:
                            continue
                        itype = str(itx.get("type") or "").lower()
                        isub = str(itx.get("subtype") or "").lower()
                        iname = str(itx.get("name") or "").lower()
                        tx_dt_str = str(itx.get("date") or today_dt.isoformat())
                        if not tx_dt_str.startswith(str(today_dt.year)):
                            continue
                        if isub == "dividend" or (itype == "cash" and "dividend" in f"{isub} {iname}"):
                            div_amt = abs(_to_minor(itx.get("amount") or "0"))
                            if div_amt > 0:
                                div_by_acc[acc.id] = div_by_acc.get(acc.id, 0) + div_amt
                    if div_by_acc:
                        p_start = date(today_dt.year, today_dt.month, 1)
                        p_end = (
                            date(today_dt.year + 1, 1, 1) - timedelta(days=1)
                            if today_dt.month == 12
                            else date(today_dt.year, today_dt.month + 1, 1) - timedelta(days=1)
                        )
                        for acc_id, div_minor in div_by_acc.items():
                            acc_obj = next(a for a in linked_accounts.values() if a.id == acc_id)
                            st = db.scalar(
                                select(PortfolioStatement).where(
                                    and_(
                                        PortfolioStatement.account_id == acc_id,
                                        PortfolioStatement.period_start == p_start,
                                        PortfolioStatement.period_end == p_end,
                                    )
                                )
                            )
                            if st is None:
                                if acc_obj.current_balance_minor > 0:
                                    db.add(
                                        PortfolioStatement(
                                            household_id=ctx.household_id,
                                            account_id=acc_id,
                                            period_start=p_start,
                                            period_end=p_end,
                                            beginning_value_minor=acc_obj.current_balance_minor,
                                            ending_value_minor=acc_obj.current_balance_minor,
                                            net_contributions_minor=0,
                                            dividends_minor=div_minor,
                                            organic_growth_minor=0,
                                            growth_bps=0,
                                            source_type="plaid",
                                        )
                                    )
                            else:
                                st.dividends_minor = div_minor
                except PlaidItemLoginRequired:
                    if accounts_updated == 0:
                        raise
                    partial_mfa_notice = True
                except ApiError as exc:
                    inv_txns_err = (exc.message or exc.code or "API_ERROR")[:80]
                    if "ADDITIONAL_CONSENT_REQUIRED" in inv_txns_err.upper() or "CONSENT" in inv_txns_err.upper():
                        investments_consent_needed = True

        # 4. Best-effort /liabilities/get (credit APRs/due dates, mortgage/student loan details)
        if not is_my529_conn and any(a.account_class in ("credit", "liability") or a.is_liability for a in linked_accounts.values()):
            try:
                liab_res = transport.post_json(
                    creds["env"],
                    "/liabilities/get",
                    {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
                )
                liab_data = liab_res.get("liabilities") or {}

                def _pct_to_bps(pct_val: Any) -> int | None:
                    if pct_val is None:
                        return None
                    try:
                        return int((Decimal(str(pct_val)) * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
                    except Exception:
                        return None

                def _upsert_liab(acc_id: str, ltype: str, fields: dict[str, Any]) -> None:
                    nonlocal liabilities_updated
                    row = db.scalar(select(AccountLiabilityDetail).where(AccountLiabilityDetail.account_id == acc_id))
                    if row is None:
                        row = AccountLiabilityDetail(
                            household_id=ctx.household_id,
                            account_id=acc_id,
                            liability_type=ltype,
                        )
                        db.add(row)
                    else:
                        row.liability_type = ltype
                    for k, v in fields.items():
                        setattr(row, k, v)
                    row.updated_at = now_iso
                    liabilities_updated += 1

                for cr in liab_data.get("credit") or []:
                    acc = linked_accounts.get(f"plaid:{cr.get('account_id')}")
                    if acc is None:
                        continue
                    aprs = cr.get("aprs") or []
                    purchase_apr = next(
                        (a.get("apr_percentage") for a in aprs if str(a.get("apr_type") or "").lower() == "purchase_apr"),
                        aprs[0].get("apr_percentage") if aprs else None,
                    )
                    _upsert_liab(
                        acc.id,
                        "credit",
                        {
                            "apr_bps": _pct_to_bps(purchase_apr),
                            "minimum_payment_minor": _to_minor(cr.get("minimum_payment_amount")) if cr.get("minimum_payment_amount") is not None else None,
                            "last_statement_balance_minor": _to_minor(cr.get("last_statement_balance")) if cr.get("last_statement_balance") is not None else None,
                            "next_payment_due_date": str(cr.get("next_payment_due_date"))[:10] if cr.get("next_payment_due_date") else None,
                            "last_payment_amount_minor": _to_minor(cr.get("last_payment_amount")) if cr.get("last_payment_amount") is not None else None,
                            "is_overdue": bool(cr.get("is_overdue", False)),
                        },
                    )

                for mg in liab_data.get("mortgage") or []:
                    acc = linked_accounts.get(f"plaid:{mg.get('account_id')}")
                    if acc is None:
                        continue
                    ir = mg.get("interest_rate") or {}
                    _upsert_liab(
                        acc.id,
                        "mortgage",
                        {
                            "apr_bps": _pct_to_bps(ir.get("percentage")),
                            "minimum_payment_minor": _to_minor(mg.get("next_monthly_payment")) if mg.get("next_monthly_payment") is not None else None,
                            "next_payment_due_date": str(mg.get("next_payment_due_date"))[:10] if mg.get("next_payment_due_date") else None,
                            "last_payment_amount_minor": _to_minor(mg.get("last_payment_amount")) if mg.get("last_payment_amount") is not None else None,
                            "origination_principal_minor": _to_minor(mg.get("origination_principal_amount")) if mg.get("origination_principal_amount") is not None else None,
                            "ytd_interest_paid_minor": _to_minor(mg.get("ytd_interest_paid")) if mg.get("ytd_interest_paid") is not None else None,
                            "ytd_principal_paid_minor": _to_minor(mg.get("ytd_principal_paid")) if mg.get("ytd_principal_paid") is not None else None,
                            "maturity_date": str(mg.get("maturity_date"))[:10] if mg.get("maturity_date") else None,
                            "is_overdue": bool(mg.get("is_past_due", False)),
                        },
                    )

                for st_loan in liab_data.get("student") or []:
                    acc = linked_accounts.get(f"plaid:{st_loan.get('account_id')}")
                    if acc is None:
                        continue
                    _upsert_liab(
                        acc.id,
                        "student",
                        {
                            "apr_bps": _pct_to_bps(st_loan.get("interest_rate_percentage")),
                            "minimum_payment_minor": _to_minor(st_loan.get("minimum_payment_amount")) if st_loan.get("minimum_payment_amount") is not None else None,
                            "next_payment_due_date": str(st_loan.get("next_payment_due_date"))[:10] if st_loan.get("next_payment_due_date") else None,
                            "last_payment_amount_minor": _to_minor(st_loan.get("last_payment_amount")) if st_loan.get("last_payment_amount") is not None else None,
                            "origination_principal_minor": _to_minor(st_loan.get("origination_principal_amount")) if st_loan.get("origination_principal_amount") is not None else None,
                            "ytd_interest_paid_minor": _to_minor(st_loan.get("ytd_interest_paid")) if st_loan.get("ytd_interest_paid") is not None else None,
                            "ytd_principal_paid_minor": _to_minor(st_loan.get("ytd_principal_paid")) if st_loan.get("ytd_principal_paid") is not None else None,
                            "is_overdue": bool(st_loan.get("is_overdue", False)),
                        },
                    )
            except PlaidItemLoginRequired:
                if accounts_updated == 0:
                    raise
                partial_mfa_notice = True
            except ApiError:
                pass

        # 5. Best-effort /transactions/recurring/get (ML-detected recurring inflows & outflows)
        if not is_my529_conn:
            try:
                rec_res = transport.post_json(
                    creds["env"],
                    "/transactions/recurring/get",
                    {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": access_token},
                )
                for direction_key, direction_val in (("inflow_streams", "inflow"), ("outflow_streams", "outflow")):
                    for st in rec_res.get(direction_key) or []:
                        acc = linked_accounts.get(f"plaid:{st.get('account_id')}")
                        stream_id = str(st.get("stream_id") or "").strip()
                        if acc is None or not stream_id:
                            continue
                        avg_amt = st.get("average_amount") or {}
                        last_amt = st.get("last_amount") or {}
                        pfc = st.get("personal_finance_category") or {}
                        cat_lbl = str(pfc.get("primary") or (st.get("category") or ["Uncategorized"])[0]).replace("_", " ").title()[:80]
                        avg_minor = abs(_to_minor(avg_amt.get("amount") if isinstance(avg_amt, dict) else avg_amt))
                        last_minor = abs(_to_minor(last_amt.get("amount") if isinstance(last_amt, dict) else last_amt))

                        existing_rec = db.scalar(
                            select(PlaidRecurringStream).where(
                                and_(
                                    PlaidRecurringStream.household_id == ctx.household_id,
                                    PlaidRecurringStream.plaid_stream_id == stream_id,
                                )
                            )
                        )
                        if existing_rec is None:
                            existing_rec = PlaidRecurringStream(
                                household_id=ctx.household_id,
                                account_id=acc.id,
                                plaid_stream_id=stream_id,
                                direction=direction_val,
                            )
                            db.add(existing_rec)
                        existing_rec.account_id = acc.id
                        existing_rec.direction = direction_val
                        existing_rec.merchant_name = str(st.get("merchant_name") or st.get("description") or "Recurring")[:160]
                        existing_rec.description = str(st.get("description") or "")[:240]
                        existing_rec.category_name = cat_lbl
                        existing_rec.frequency = str(st.get("frequency") or "MONTHLY").upper()[:32]
                        existing_rec.average_amount_minor = avg_minor
                        existing_rec.last_amount_minor = last_minor
                        existing_rec.predicted_next_date = str(st.get("predicted_next_date"))[:10] if st.get("predicted_next_date") else None
                        existing_rec.is_active = bool(st.get("is_active", True))
                        existing_rec.status = str(st.get("status") or "MATURE")[:32]
                        existing_rec.updated_at = now_iso
                        recurring_streams_synced += 1
            except PlaidItemLoginRequired:
                if accounts_updated == 0:
                    raise
                partial_mfa_notice = True
            except ApiError:
                pass

        # Persist updated cursor
        new_blob, new_nonce = encrypt_connection_secret(
            dek,
            conn.id,
            conn.connector_type,
            conn.owner_user_id,
            {
                "access_token": access_token,
                "item_id": secret.get("item_id"),
                "cursor": cursor,
                "env": creds["env"],
            },
        )
        conn.encrypted_credentials_blob = new_blob
        conn.nonce = new_nonce
        conn.status = "healthy"
        if partial_mfa_notice and holdings_synced == 0:
            conn.status_message = "Synced balances via Plaid (institution requires MFA for additional data)"
        elif investments_consent_needed:
            conn.status_message = "Synced balances — click Grant Holdings to enable holdings"
        elif holdings_synced > 0:
            if inv_txns_saved > 0:
                conn.status_message = f"Synced via Plaid ({holdings_synced} holdings, {inv_txns_saved} inv txns)"
            elif inv_txns_err and not investments_consent_needed:
                conn.status_message = f"Synced via Plaid ({holdings_synced} holdings; inv txns: {inv_txns_err[:60]})"
            elif inv_txns_raw == 0:
                conn.status_message = f"Synced via Plaid ({holdings_synced} holdings, 0 inv txns)"
            else:
                conn.status_message = f"Synced via Plaid ({holdings_synced} holdings)"
        elif investments_unsupported:
            conn.status_message = "Synced via Plaid (holdings not supported by institution)"
        elif investments_checked_empty:
            conn.status_message = "Synced via Plaid (balance only — no holdings reported)"
        else:
            conn.status_message = "Synced via Plaid"
        conn.consecutive_failures = 0
        conn.last_synced_at = now_iso

        _heal_connection_institution(db, conn)
        # Enforce Plaid-first authority: mark any overlapping PDF-ingested txns on/after min Plaid date as removed.
        for linked_acc in db.scalars(select(Account).where(Account.connection_id == conn.id)):
            min_plaid_dt = db.scalar(
                select(func.min(Transaction.posted_date)).where(
                    and_(
                        Transaction.account_id == linked_acc.id,
                        Transaction.status.notin_(("removed", "split_parent")),
                        or_(
                            Transaction.external_tx_id.like("plaid:%"),
                            Transaction.external_tx_id.like("plaid_inv:%"),
                        ),
                    )
                )
            )
            if min_plaid_dt is None:
                continue
            for pdf_tx in db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id == linked_acc.id,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.external_tx_id.is_(None),
                        Transaction.posted_date >= min_plaid_dt,
                        or_(
                            Transaction.notes.like("Auto-fed from %"),
                            Transaction.notes.like("Statement PDF%"),
                        ),
                    )
                )
            ):
                pdf_tx.status = "removed"
                pdf_tx.is_excluded_from_cashflow = True
        deduplicate_transactions(db, ctx)
        match_internal_transfers(db, ctx)
        from app.services.rules_service import apply_rules

        apply_rules(db, ctx, dry_run=False)
        run.status = "success"
        run.accounts_updated = accounts_updated
        run.txns_added = txns_added
        run.finished_at = datetime.now(timezone.utc).isoformat()
        db.commit()
    except PlaidItemLoginRequired as exc:
        conn.status = "needs_reauth"
        if is_my529_conn:
            conn.status_message = (
                "Plaid MFA session expired — my529 uses non-OAuth 2FA that Plaid expires periodically. "
                "Click Switch to Statement Mode to track via quarterly statements without losing history, "
                "or Re-auth (Plaid) for a one-time balance refresh."
            )
        else:
            conn.status_message = str(exc) or "Plaid login required"
        run.status = "needs_reauth"
        run.error_code = "ITEM_LOGIN_REQUIRED"
        run.error_summary = str(exc)
        run.finished_at = datetime.now(timezone.utc).isoformat()
        db.commit()
    except ApiError as exc:
        if _is_reauth_error_msg(exc.message) or _is_reauth_error_msg(exc.code):
            conn.status = "needs_reauth"
            conn.status_message = exc.message or "Plaid login required"
            run.status = "needs_reauth"
            run.error_code = "ITEM_LOGIN_REQUIRED"
            run.error_summary = exc.message
            run.finished_at = datetime.now(timezone.utc).isoformat()
            db.commit()
        else:
            conn.status = "error"
            conn.status_message = exc.message
            run.status = "failed"
            run.error_code = exc.code
            run.error_summary = exc.message
            run.finished_at = datetime.now(timezone.utc).isoformat()
            db.commit()
            raise
    except Exception as exc:
        if _is_reauth_error_msg(str(exc)):
            conn.status = "needs_reauth"
            conn.status_message = str(exc) or "Plaid login required"
            run.status = "needs_reauth"
            run.error_code = "ITEM_LOGIN_REQUIRED"
            run.error_summary = str(exc)
            run.finished_at = datetime.now(timezone.utc).isoformat()
            db.commit()
        else:
            raise

    logger.info(
        "plaid.sync institution=%s accounts=%d txns_added=%d holdings=%d inv_txns_raw=%d inv_txns_saved=%d inv_trades_skipped=%d inv_other_skipped=%d inv_err=%s",
        conn.display_name or conn.institution_id,
        accounts_updated,
        txns_added,
        holdings_synced,
        inv_txns_raw,
        inv_txns_saved,
        inv_trades_skipped,
        inv_other_skipped,
        inv_txns_err or "none",
    )

    return {
        "sync_run_id": run.id,
        "status": run.status,
        "accounts_updated": run.accounts_updated,
        "txns_added": run.txns_added,
        "inv_txns_synced": inv_txns_saved,
        "inv_txns_raw": inv_txns_raw,
        "quarantined_txns": 0,
        "holdings_synced": holdings_synced,
        "liabilities_updated": liabilities_updated,
        "recurring_streams_synced": recurring_streams_synced,
        "investments_consent_needed": investments_consent_needed,
    }


def finalize_plaid_connection(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    *,
    connection_id: str,
    mappings: list[dict[str, Any]],
) -> dict[str, Any]:
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    secret = decrypt_connection_secret(
        dek, conn.id, conn.connector_type, conn.owner_user_id, conn.encrypted_credentials_blob, conn.nonce
    )
    creds = load_plaid_credentials(db, ctx, dek, env_override=secret.get("env"))
    try:
        acct_res = transport.post_json(
            creds["env"],
            "/accounts/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": str(secret["access_token"])},
        )
    except PlaidItemLoginRequired as exc:
        conn.status = "needs_reauth"
        _remap_label_low = (getattr(conn, "institution_name", None) or conn.display_name or "").lower()
        if conn.institution_id == "my529" or "my529" in _remap_label_low or "utah educational" in _remap_label_low:
            conn.status_message = (
                "Plaid MFA session expired — my529 uses non-OAuth 2FA that Plaid expires periodically. "
                "Click Switch to Statement Mode to track via quarterly statements without losing history, "
                "or Re-auth (Plaid) for a one-time balance refresh."
            )
        else:
            conn.status_message = str(exc) or "Plaid login required"
        db.commit()
        raise ApiError(
            "ITEM_LOGIN_REQUIRED",
            "This connection requires re-authentication via Plaid Link before re-mapping accounts. Click Re-auth first.",
            status_code=409,
        )
    plaid_by_id = {str(pa["account_id"]): pa for pa in acct_res.get("accounts", [])}

    linked_count = 0
    created_count = 0
    for m in mappings:
        action = m.get("action")
        if action == "skip":
            continue
        p_acc_id = str(m["plaid_account_id"])
        pa = plaid_by_id.get(p_acc_id)
        if pa is None:
            continue
        mask = str(pa.get("mask") or "").strip()[:4] or None
        acc_class, acc_sub, is_liab = _map_plaid_account_class(str(pa.get("type") or ""), pa.get("subtype"))
        balances = pa.get("balances") or {}
        bal_minor = _to_minor(balances.get("current") if balances.get("current") is not None else balances.get("available"))
        ccy = str(balances.get("iso_currency_code") or "USD")[:3].upper()
        ext_acc_id = f"plaid:{p_acc_id}"

        if action == "link_existing":
            ex_id = m.get("existing_account_id")
            acc = db.scalar(
                select(Account).where(
                    and_(
                        Account.id == ex_id,
                        Account.household_id == ctx.household_id,
                        or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                    )
                )
            )
            if acc is None:
                raise ApiError("NOT_FOUND", "Target existing account not found.", status_code=404)
            acc.connection_id = conn.id
            acc.external_account_id = ext_acc_id
            if not acc.mask_last4 and mask:
                acc.mask_last4 = mask
            if conn.logo_data_url:
                acc.logo_data_url = conn.logo_data_url
            acc.current_balance_minor = bal_minor
            linked_count += 1
        elif action == "create_new":
            vis = m.get("visibility") if m.get("visibility") in ("household", "private") else "household"
            norm_inst_id = normalize_institution_id(conn.institution_id, conn.display_name, acc_class)
            db.add(
                Account(
                    household_id=ctx.household_id,
                    owner_user_id=ctx.user_id,
                    connection_id=conn.id,
                    external_account_id=ext_acc_id,
                    institution_id=norm_inst_id,
                    custom_institution_name=conn.display_name if norm_inst_id == "custom" else None,
                    logo_data_url=conn.logo_data_url,
                    name=str(pa.get("name") or "Plaid Account")[:160],
                    mask_last4=mask,
                    account_class=acc_class,
                    account_subtype=acc_sub,
                    is_liability=is_liab,
                    ownership_scope="individual",
                    visibility=vis,
                    currency=ccy,
                    current_balance_minor=bal_minor,
                    sync_health="fresh",
                    is_active=True,
                    is_hidden=False,
                )
            )
            created_count += 1

    db.commit()
    sync_res = sync_plaid_connection(db=db, ctx=ctx, dek=dek, transport=transport, conn=conn)
    return {
        "linked_count": linked_count,
        "created_count": created_count,
        "sync_result": sync_res,
    }


def remap_plaid_connection(
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    *,
    connection_id: str,
) -> dict[str, Any]:
    """Restore an archived/active Plaid connection and re-discover accounts for reconciliation."""
    conn = get_owned_connection_or_404(db, ctx, connection_id)
    if conn.connector_type != "plaid":
        raise ApiError("VALIDATION_ERROR", "Only Plaid connections support remap.", status_code=422)

    secret = decrypt_connection_secret(
        dek, conn.id, conn.connector_type, conn.owner_user_id, conn.encrypted_credentials_blob, conn.nonce
    )
    creds = load_plaid_credentials(db, ctx, dek, env_override=secret.get("env"))

    if conn.status == "archived":
        conn.status = "healthy"
        conn.status_message = "Restored from archive"
    _heal_connection_institution(db, conn)
    db.commit()
    db.refresh(conn)

    try:
        acct_res = transport.post_json(
            creds["env"],
            "/accounts/get",
            {"client_id": creds["client_id"], "secret": creds["secret"], "access_token": str(secret["access_token"])},
        )
    except PlaidItemLoginRequired as exc:
        conn.status = "needs_reauth"
        _remap_label_low = (getattr(conn, "institution_name", None) or conn.display_name or "").lower()
        if conn.institution_id == "my529" or "my529" in _remap_label_low or "utah educational" in _remap_label_low:
            conn.status_message = (
                "Plaid MFA session expired — my529 uses non-OAuth 2FA that Plaid expires periodically. "
                "Click Switch to Statement Mode to track via quarterly statements without losing history, "
                "or Re-auth (Plaid) for a one-time balance refresh."
            )
        else:
            conn.status_message = str(exc) or "Plaid login required"
        db.commit()
        raise ApiError(
            "ITEM_LOGIN_REQUIRED",
            "This connection requires re-authentication via Plaid Link before re-mapping accounts. Click Re-auth first.",
            status_code=409,
        )
    existing_accounts = list(
        db.scalars(
            select(Account).where(
                and_(
                    Account.household_id == ctx.household_id,
                    or_(Account.owner_user_id == ctx.user_id, Account.visibility == "household"),
                    Account.is_active.is_(True),
                    Account.is_hidden.is_(False),
                )
            )
        )
    )

    discovered: list[dict[str, Any]] = []
    for pa in acct_res.get("accounts", []):
        p_acc_id = str(pa["account_id"])
        ext_acc_id = f"plaid:{p_acc_id}"
        mask = str(pa.get("mask") or "").strip()[:4] or None
        acc_class, acc_sub, is_liab = _map_plaid_account_class(str(pa.get("type") or ""), pa.get("subtype"))
        balances = pa.get("balances") or {}
        bal_minor = _to_minor(balances.get("current") if balances.get("current") is not None else balances.get("available"))
        ccy = str(balances.get("iso_currency_code") or "USD")[:3].upper()

        match_acc = next((a for a in existing_accounts if a.external_account_id == ext_acc_id), None)
        if match_acc is None and mask:
            match_acc = next(
                (a for a in existing_accounts if (a.mask_last4 or "").strip() == mask and a.account_class == acc_class),
                None,
            ) or next((a for a in existing_accounts if (a.mask_last4 or "").strip() == mask), None)

        discovered.append(
            {
                "plaid_account_id": p_acc_id,
                "name": str(pa.get("name") or "Account"),
                "official_name": pa.get("official_name"),
                "mask_last4": mask,
                "account_class": acc_class,
                "subtype": acc_sub,
                "is_liability": is_liab,
                "balance_minor": bal_minor,
                "currency": ccy,
                "suggested_existing_account_id": match_acc.id if match_acc else None,
                "suggested_existing_account_name": match_acc.name if match_acc else None,
            }
        )

    acc_count = int(
        db.scalar(select(func.count(Account.id)).where(Account.connection_id == conn.id)) or 0
    )
    return {
        "connection": {
            "id": conn.id,
            "institution_id": conn.institution_id,
            "connector_type": conn.connector_type,
            "display_name": conn.display_name,
            "status": conn.status,
            "status_message": conn.status_message,
            "last_synced_at": conn.last_synced_at,
            "consent_expires_at": conn.consent_expires_at,
            "logo_data_url": conn.logo_data_url,
            "account_count": acc_count,
        },
        "discovered_accounts": discovered,
    }
