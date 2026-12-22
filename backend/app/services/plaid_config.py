"""Plaid encrypted configuration, Link token exchange, transport & institution helpers."""

from __future__ import annotations

import base64
import json
import logging
import re
from datetime import datetime, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any, Protocol
from urllib.parse import urlparse

import httpx
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    AuditLog,
    Category,
    InstitutionConnection,
    PlaidConfigRecord,
    User,
    new_uuid,
)
from app.db.repository import ViewerContext, get_owned_connection_or_404
from app.errors import ApiError
from app.security.crypto import decrypt_connection_secret, encrypt_connection_secret

logger = logging.getLogger(__name__)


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
        rec.updated_at = datetime.now(UTC).isoformat()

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

    if "transactions" in (payload.get("products") or []) or "transactions" in (
        payload.get("additional_consented_products") or []
    ):
        payload["transactions"] = {"days_requested": 730}

    try:
        res = transport.post_json(creds["env"], "/link/token/create", payload)
    except ApiError as exc:
        msg_low = (exc.message or "").lower()
        is_field_err = "invalid_field" in msg_low or "not supported" in msg_low
        if is_field_err and payload.get("transactions") and ("transactions" in msg_low or "days_requested" in msg_low):
            payload.pop("transactions", None)
            res = transport.post_json(creds["env"], "/link/token/create", payload)
        elif connection_id and payload.get("additional_consented_products") and is_field_err:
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
