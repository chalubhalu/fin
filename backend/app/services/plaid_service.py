"""Encrypted Plaid Link, Account Reconciliation, and Read-Only Sync Orchestrator (v3.8.0)."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta, UTC
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    Category,
    InstitutionConnection,
    SyncRun,
    new_uuid,
)
from app.db.repository import ViewerContext, get_owned_connection_or_404
from app.errors import ApiError
from app.security.crypto import decrypt_connection_secret, encrypt_connection_secret
from app.services.plaid import (
    purge_overlapping_pdf_transactions,
    sync_plaid_accounts,
    sync_plaid_holdings,
    sync_plaid_investment_txns,
    sync_plaid_liabilities,
    sync_plaid_recurring_streams,
    sync_plaid_transactions,
)
from app.services.plaid_config import (
    _BROKERAGE_INSTITUTION_IDS as _BROKERAGE_INSTITUTION_IDS,
    _CANONICAL_INSTITUTION_IDS as _CANONICAL_INSTITUTION_IDS,
    _INSTITUTION_KEYWORDS as _INSTITUTION_KEYWORDS,
    _MAX_LOGO_BYTES as _MAX_LOGO_BYTES,
    _PLAID_INS_ID_MAP as _PLAID_INS_ID_MAP,
    ALLOWED_PLAID_HOSTS as ALLOWED_PLAID_HOSTS,
    MAX_TRIAL_ITEMS as MAX_TRIAL_ITEMS,
    NON_OAUTH_2FA_INSTITUTIONS as NON_OAUTH_2FA_INSTITUTIONS,
    READ_ONLY_PLAID_PRODUCTS as READ_ONLY_PLAID_PRODUCTS,
    DefaultPlaidTransport as DefaultPlaidTransport,
    PlaidItemLoginRequired as PlaidItemLoginRequired,
    PlaidTransport as PlaidTransport,
    _decrypt_plaid_config_blob as _decrypt_plaid_config_blob,
    _fetch_plaid_institution_logo as _fetch_plaid_institution_logo,
    _get_plaid_config_record as _get_plaid_config_record,
    _heal_connection_institution as _heal_connection_institution,
    _is_reauth_error_msg as _is_reauth_error_msg,
    _map_plaid_account_class as _map_plaid_account_class,
    _mask_client_id as _mask_client_id,
    _resolve_category as _resolve_category,
    _to_minor as _to_minor,
    _validate_and_encode_plaid_logo as _validate_and_encode_plaid_logo,
    create_link_token as create_link_token,
    exchange_public_token as exchange_public_token,
    get_plaid_config as get_plaid_config,
    load_plaid_credentials as load_plaid_credentials,
    normalize_institution_id as normalize_institution_id,
    remap_plaid_connection as remap_plaid_connection,
    save_plaid_config as save_plaid_config,
    switch_connection_to_statement as switch_connection_to_statement,
)
from app.services.transfer_matcher import deduplicate_transactions, match_internal_transfers

logger = logging.getLogger(__name__)


def _my529_mfa_expired_message() -> str:
    return (
        "Plaid MFA session expired — my529 uses non-OAuth 2FA that Plaid expires periodically. "
        "Click Switch to Statement Mode to track via quarterly statements without losing history, "
        "or Re-auth (Plaid) for a one-time balance refresh."
    )


def sync_plaid_connection(
    *,
    db: Session,
    ctx: ViewerContext,
    dek: bytes,
    transport: PlaidTransport,
    conn: InstitutionConnection,
    is_batch_sync: bool = False,
) -> dict[str, Any]:
    """Execute incremental Plaid sync (accounts, transactions, investments, liabilities, recurring streams)."""
    now_iso = datetime.now(UTC).isoformat()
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
                if (datetime.now(UTC) - last_dt) < timedelta(days=7):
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
        today_dt = date.today()
        linked_accounts, accounts_updated = sync_plaid_accounts(
            db=db,
            ctx=ctx,
            transport=transport,
            creds=creds,
            access_token=access_token,
            conn=conn,
            now_iso=now_iso,
            today_dt=today_dt,
        )

        cat_cache = {
            c.name.strip().lower(): c
            for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
        }
        txns_added, cursor, tx_mfa_notice = sync_plaid_transactions(
            db=db,
            ctx=ctx,
            transport=transport,
            creds=creds,
            access_token=access_token,
            cursor=cursor,
            linked_accounts=linked_accounts,
            cat_cache=cat_cache,
            accounts_updated=accounts_updated,
            today_dt=today_dt,
        )
        partial_mfa_notice = partial_mfa_notice or tx_mfa_notice

        is_inv_conn = conn.institution_id in _BROKERAGE_INSTITUTION_IDS
        if is_inv_conn or any(a.account_class in ("investment", "retirement") for a in linked_accounts.values()):
            h_res = sync_plaid_holdings(
                db=db,
                transport=transport,
                creds=creds,
                access_token=access_token,
                linked_accounts=linked_accounts,
                accounts_updated=accounts_updated,
                today_dt=today_dt,
            )
            holdings_synced = h_res["holdings_synced"]
            investments_checked_empty = h_res["investments_checked_empty"]
            investments_unsupported = h_res["investments_unsupported"]
            investments_consent_needed = h_res["investments_consent_needed"]
            partial_mfa_notice = partial_mfa_notice or h_res["partial_mfa_notice"]

            if not is_my529_conn:
                itx_res = sync_plaid_investment_txns(
                    db=db,
                    ctx=ctx,
                    transport=transport,
                    creds=creds,
                    access_token=access_token,
                    linked_accounts=linked_accounts,
                    cat_cache=cat_cache,
                    accounts_updated=accounts_updated,
                    today_dt=today_dt,
                )
                inv_txns_raw = itx_res["inv_txns_raw"]
                inv_txns_saved = itx_res["inv_txns_saved"]
                inv_trades_skipped = itx_res["inv_trades_skipped"]
                inv_other_skipped = itx_res["inv_other_skipped"]
                inv_txns_err = itx_res["inv_txns_err"]
                investments_consent_needed = investments_consent_needed or itx_res["investments_consent_needed"]
                partial_mfa_notice = partial_mfa_notice or itx_res["partial_mfa_notice"]

        if not is_my529_conn and any(
            a.account_class in ("credit", "liability") or a.is_liability for a in linked_accounts.values()
        ):
            liabilities_updated, liab_mfa_notice = sync_plaid_liabilities(
                db=db,
                ctx=ctx,
                transport=transport,
                creds=creds,
                access_token=access_token,
                linked_accounts=linked_accounts,
                accounts_updated=accounts_updated,
                now_iso=now_iso,
            )
            partial_mfa_notice = partial_mfa_notice or liab_mfa_notice

        if not is_my529_conn:
            recurring_streams_synced, rec_mfa_notice = sync_plaid_recurring_streams(
                db=db,
                ctx=ctx,
                transport=transport,
                creds=creds,
                access_token=access_token,
                linked_accounts=linked_accounts,
                accounts_updated=accounts_updated,
                now_iso=now_iso,
            )
            partial_mfa_notice = partial_mfa_notice or rec_mfa_notice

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
        purge_overlapping_pdf_transactions(db, conn.id)
        deduplicate_transactions(db, ctx)
        match_internal_transfers(db, ctx)
        from app.services.rules_service import apply_rules

        apply_rules(db, ctx, dry_run=False)
        run.status = "success"
        run.accounts_updated = accounts_updated
        run.txns_added = txns_added
        run.finished_at = datetime.now(UTC).isoformat()
        db.commit()
    except PlaidItemLoginRequired as exc:
        conn.status = "needs_reauth"
        conn.status_message = _my529_mfa_expired_message() if is_my529_conn else (str(exc) or "Plaid login required")
        run.status = "needs_reauth"
        run.error_code = "ITEM_LOGIN_REQUIRED"
        run.error_summary = str(exc)
        run.finished_at = datetime.now(UTC).isoformat()
        db.commit()
    except ApiError as exc:
        if _is_reauth_error_msg(exc.message) or _is_reauth_error_msg(exc.code):
            conn.status = "needs_reauth"
            conn.status_message = exc.message or "Plaid login required"
            run.status = "needs_reauth"
            run.error_code = "ITEM_LOGIN_REQUIRED"
            run.error_summary = exc.message
            run.finished_at = datetime.now(UTC).isoformat()
            db.commit()
        else:
            conn.status = "error"
            conn.status_message = exc.message
            run.status = "failed"
            run.error_code = exc.code
            run.error_summary = exc.message
            run.finished_at = datetime.now(UTC).isoformat()
            db.commit()
            raise
    except Exception as exc:
        if _is_reauth_error_msg(str(exc)):
            conn.status = "needs_reauth"
            conn.status_message = str(exc) or "Plaid login required"
            run.status = "needs_reauth"
            run.error_code = "ITEM_LOGIN_REQUIRED"
            run.error_summary = str(exc)
            run.finished_at = datetime.now(UTC).isoformat()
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
            conn.status_message = _my529_mfa_expired_message()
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
