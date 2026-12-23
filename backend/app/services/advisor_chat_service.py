"""Strictly local-only, read-only Multi-Turn Advisor Chat Service grounded in encrypted SQLCipher data (v3.9.0)."""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterator
from datetime import date
from typing import Any

from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session

from app.db.models import AdvisorMessage, AdvisorThread, AuditLog, utc_now_iso
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt, validate_scope
from app.errors import ApiError
from app.services.advisor_service import generate_recommendations
from app.services.analytics.cashflow_sankey import compute_cashflow_summary
from app.services.analytics.net_worth_guards import compute_realtime_net_worth
from app.services.cashflow.flex_budget import get_cashflow_model
from app.services.llm_provider import llm_manager
from app.services.portfolio_math import compute_net_worth_summary, compute_portfolio
from app.services.projection_service import simulate_forecast
from app.services.rag_documents import _scoped_documents_stmt, search_documents
from app.services.tax_service import compute_tax_estimate

logger = logging.getLogger(__name__)

VALID_CONTEXT_PRESETS: tuple[str, ...] = ("all", "portfolio", "tax", "cashflow", "retirement", "documents")
DEFAULT_THREAD_TITLE = "New Conversation"


def validate_context_preset(preset: str | None) -> str:
    clean = (preset or "all").strip().lower()
    if clean not in VALID_CONTEXT_PRESETS:
        raise ApiError(
            "VALIDATION_ERROR",
            f"Invalid context_preset {preset!r}. Must be one of: {', '.join(VALID_CONTEXT_PRESETS)}.",
            status_code=422,
        )
    return clean


def _fmt_usd(minor: int | float | None) -> str:
    if minor is None:
        return "$0"
    dollars = int(round(int(minor) / 100))
    return f"-${abs(dollars):,}" if dollars < 0 else f"${dollars:,}"


def _auto_title_from_prompt(content: str) -> str:
    cleaned = re.sub(r"\s+", " ", (content or "").strip())
    if not cleaned:
        return DEFAULT_THREAD_TITLE
    if len(cleaned) <= 58:
        return cleaned
    return cleaned[:55].rstrip() + "..."


def _message_dto(msg: AdvisorMessage) -> dict[str, Any]:
    try:
        context_tags = json.loads(msg.context_tags_json or "[]")
        if not isinstance(context_tags, list):
            context_tags = []
    except Exception:
        context_tags = []
    try:
        citations = json.loads(msg.citations_json or "[]")
        if not isinstance(citations, list):
            citations = []
    except Exception:
        citations = []
    try:
        meta = json.loads(getattr(msg, "structured_meta_json", None) or "{}")
        if not isinstance(meta, dict):
            meta = {}
    except Exception:
        meta = {}
    key_metrics = meta.get("key_metrics") if isinstance(meta.get("key_metrics"), list) else []
    suggested_actions = meta.get("suggested_actions") if isinstance(meta.get("suggested_actions"), list) else []
    follow_ups = meta.get("follow_ups") if isinstance(meta.get("follow_ups"), list) else []
    grounding_steps = meta.get("grounding_steps") if isinstance(meta.get("grounding_steps"), list) else []
    return {
        "id": msg.id,
        "thread_id": msg.thread_id,
        "role": msg.role,
        "content": msg.content,
        "model_used": msg.model_used,
        "provider_used": msg.provider_used,
        "context_tags": context_tags,
        "citations": citations,
        "key_metrics": key_metrics,
        "suggested_actions": suggested_actions,
        "follow_ups": follow_ups,
        "grounding_steps": grounding_steps,
        "created_at": msg.created_at,
    }


def _thread_dto(
    db: Session,
    thread: AdvisorThread,
    *,
    message_count: int | None = None,
    last_message_preview: str | None = None,
) -> dict[str, Any]:
    if message_count is None:
        message_count = int(
            db.scalar(select(func.count(AdvisorMessage.id)).where(AdvisorMessage.thread_id == thread.id)) or 0
        )
    if last_message_preview is None:
        last_msg = db.scalar(
            select(AdvisorMessage)
            .where(AdvisorMessage.thread_id == thread.id)
            .order_by(desc(AdvisorMessage.created_at), desc(AdvisorMessage.id))
            .limit(1)
        )
        raw_preview = re.sub(r"\s+", " ", (last_msg.content if last_msg else "")).strip()
        last_message_preview = raw_preview[:120] + ("..." if len(raw_preview) > 120 else "")
    return {
        "id": thread.id,
        "title": thread.title,
        "scope": thread.scope,
        "context_preset": thread.context_preset,
        "message_count": message_count,
        "last_message_preview": last_message_preview,
        "created_at": thread.created_at,
        "updated_at": thread.updated_at,
    }


def _get_owned_thread_or_404(db: Session, ctx: ViewerContext, thread_id: str) -> AdvisorThread:
    thread = db.scalar(
        select(AdvisorThread).where(
            and_(
                AdvisorThread.id == thread_id,
                AdvisorThread.household_id == ctx.household_id,
                AdvisorThread.user_id == ctx.user_id,
            )
        )
    )
    if thread is None:
        raise ApiError("NOT_FOUND", "Advisor conversation thread not found.", status_code=404)
    return thread


def get_starter_prompts(db: Session, ctx: ViewerContext, scope: ScopeType = "household") -> dict[str, Any]:
    """Return 6 practical starter prompts lightly contextualized to live encrypted vault data."""
    valid_scope = validate_scope(scope)
    nw_minor: int | None = None
    top_symbol: str | None = None
    doc_count = 0
    tax_year = date.today().year

    try:
        nw = compute_net_worth_summary(db, ctx, valid_scope)
        nw_minor = int(nw.get("net_worth_minor") or 0)
    except Exception:
        nw_minor = None

    try:
        _p_sum, holdings = compute_portfolio(db, ctx, valid_scope)
        if holdings:
            top_h = max(holdings, key=lambda h: int(h.get("market_value_minor") or 0))
            sym = str(top_h.get("symbol") or "").strip()
            if sym:
                top_symbol = sym
    except Exception:
        top_symbol = None

    try:
        doc_count = len(list(db.scalars(_scoped_documents_stmt(ctx, valid_scope))))
    except Exception:
        doc_count = 0

    nw_hint = f" (currently {_fmt_usd(nw_minor)})" if nw_minor else ""
    holding_hint = f" — especially around my largest position ({top_symbol})" if top_symbol else ""
    doc_hint = f" across my {doc_count} uploaded vault document(s)" if doc_count > 0 else ""

    prompts = [
        {
            "id": "starter-health-overview",
            "title": "Financial Health Checkup",
            "prompt": f"Give me a concise executive summary of my net worth{nw_hint}, cashflow health, and top 3 priorities to act on this month.",
            "context_preset": "all",
            "category": "overview",
        },
        {
            "id": "starter-portfolio-risk",
            "title": "Portfolio Concentration & Allocation",
            "prompt": f"Review my portfolio allocation, diversification, and concentration risk{holding_hint}. What adjustments should I consider?",
            "context_preset": "portfolio",
            "category": "portfolio",
        },
        {
            "id": "starter-tax-strategy",
            "title": f"{tax_year} Tax Optimization",
            "prompt": f"Analyze my {tax_year} estimated federal and state tax picture. Am I on track for safe-harbor withholding, and what tax-advantaged moves are still open?",
            "context_preset": "tax",
            "category": "tax",
        },
        {
            "id": "starter-cashflow-savings",
            "title": "Cashflow & Savings Rate Audit",
            "prompt": "Break down my monthly income, expenses, and savings rate. Where are the biggest opportunities to improve free cashflow?",
            "context_preset": "cashflow",
            "category": "cashflow",
        },
        {
            "id": "starter-retirement-path",
            "title": "Retirement & FI Trajectory",
            "prompt": "How is my long-term retirement and net worth trajectory looking based on my current savings rate and invested assets?",
            "context_preset": "retirement",
            "category": "retirement",
        },
        {
            "id": "starter-vault-documents",
            "title": "Search My Vault Documents",
            "prompt": f"Summarize the key numbers, tax hints, and directives found{doc_hint}, and flag anything I should double-check.",
            "context_preset": "documents",
            "category": "documents",
        },
    ]
    return {"scope": valid_scope, "prompts": prompts}


def list_threads(db: Session, ctx: ViewerContext) -> dict[str, Any]:
    threads = list(
        db.scalars(
            select(AdvisorThread)
            .where(
                and_(
                    AdvisorThread.household_id == ctx.household_id,
                    AdvisorThread.user_id == ctx.user_id,
                )
            )
            .order_by(desc(AdvisorThread.updated_at), desc(AdvisorThread.created_at))
        )
    )
    return {"threads": [_thread_dto(db, t) for t in threads]}


def create_thread(
    db: Session,
    ctx: ViewerContext,
    *,
    title: str | None = None,
    scope: str = "household",
    context_preset: str = "all",
) -> dict[str, Any]:
    valid_scope = validate_scope(scope)
    valid_preset = validate_context_preset(context_preset)
    clean_title = (title or "").strip()[:200] or DEFAULT_THREAD_TITLE
    now_iso = utc_now_iso()
    thread = AdvisorThread(
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        title=clean_title,
        scope=valid_scope,
        context_preset=valid_preset,
        created_at=now_iso,
        updated_at=now_iso,
    )
    db.add(thread)
    db.flush()
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.thread_create",
            target_type="advisor_thread",
            target_id=thread.id,
            metadata_json=json.dumps({"scope": valid_scope, "context_preset": valid_preset}),
        )
    )
    db.commit()
    return {"thread": _thread_dto(db, thread, message_count=0, last_message_preview="")}


def get_thread_detail(db: Session, ctx: ViewerContext, thread_id: str) -> dict[str, Any]:
    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    msgs = list(
        db.scalars(
            select(AdvisorMessage)
            .where(AdvisorMessage.thread_id == thread.id)
            .order_by(AdvisorMessage.created_at.asc(), AdvisorMessage.id.asc())
        )
    )
    return {
        "thread": _thread_dto(db, thread, message_count=len(msgs)),
        "messages": [_message_dto(m) for m in msgs],
    }


def update_thread(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    title: str | None = None,
    scope: str | None = None,
    context_preset: str | None = None,
) -> dict[str, Any]:
    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    if title is not None:
        clean_title = title.strip()[:200]
        if not clean_title:
            raise ApiError("VALIDATION_ERROR", "Thread title cannot be empty.", status_code=422)
        thread.title = clean_title
    if scope is not None:
        thread.scope = validate_scope(scope)
    if context_preset is not None:
        thread.context_preset = validate_context_preset(context_preset)
    thread.updated_at = utc_now_iso()
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.thread_update",
            target_type="advisor_thread",
            target_id=thread.id,
            metadata_json=json.dumps(
                {"title": thread.title, "scope": thread.scope, "context_preset": thread.context_preset}
            ),
        )
    )
    db.commit()
    return {"thread": _thread_dto(db, thread)}


def delete_thread(db: Session, ctx: ViewerContext, thread_id: str) -> dict[str, Any]:
    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    db.delete(thread)
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.thread_delete",
            target_type="advisor_thread",
            target_id=thread_id,
            metadata_json="{}",
        )
    )
    db.commit()
    return {"deleted": True, "id": thread_id}


_FOLLOWUP_TRIGGER_WORDS = frozenset(
    {"why", "how", "that", "this", "it", "those", "them", "more", "details", "breakdown", "taxes", "compare", "explain"}
)
_FOLLOWUPS_LINE_RE = re.compile(r"(?:\r?\n)?[ \t]*FOLLOWUPS:\s*(.+?)\s*$", re.IGNORECASE | re.MULTILINE)


def _augment_search_query(query: str, prior_user_query: str | None) -> str:
    """Augment short or pronoun-heavy follow-up queries with the previous user turn for better BM25 recall."""
    clean = (query or "").strip()
    if not prior_user_query:
        return clean
    words = re.findall(r"[a-zA-Z0-9]+", clean.lower())
    if len(words) < 6 or any(w in _FOLLOWUP_TRIGGER_WORDS for w in words[:4]):
        return f"{prior_user_query.strip()[:160]} {clean}"
    return clean


def _parse_and_strip_followups(raw_text: str) -> tuple[str, list[str]]:
    """Strip any trailing `FOLLOWUPS: q1 | q2 | q3` line from prose and return (clean_text, follow_ups)."""
    matches = list(_FOLLOWUPS_LINE_RE.finditer(raw_text or ""))
    if not matches:
        return (raw_text or "").strip(), []
    last = matches[-1]
    parsed = [
        q.strip().strip("-•*\"' ")[:64]
        for q in last.group(1).split("|")
        if q.strip()
    ]
    clean = (raw_text[: last.start()] + raw_text[last.end() :]).strip()
    return clean, [q for q in parsed if len(q) >= 4][:3]


def _build_compact_history(history_messages: list[AdvisorMessage]) -> list[dict[str, str]]:
    """Keep up to 8 prior turns; truncate older assistant replies (>2 turns ago) to ~600 chars."""
    recent = history_messages[-8:]
    cutoff = max(0, len(recent) - 2)
    out: list[dict[str, str]] = []
    for idx, m in enumerate(recent):
        content = m.content or ""
        if m.role == "assistant" and idx < cutoff and len(content) > 600:
            content = content[:597].rstrip() + "..."
        out.append({"role": m.role, "content": content})
    return out


def build_financial_context_snapshot(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType,
    context_preset: str,
    query: str,
    prior_user_query: str | None = None,
) -> tuple[str, list[str], list[dict[str, Any]], dict[str, Any]]:
    """Assemble ALL integrated local financial pillars and unified 1-based numbered sources (focused pillar first)."""
    tags: list[str] = []
    metrics: dict[str, Any] = {}
    preset = (context_preset or "all").strip().lower()
    raw_ledger_slices: dict[str, dict[str, Any]] = {}

    def _make_ledger_slice(
        key: str,
        title: str,
        section_label: str,
        snippet: str,
        llm_detail: str,
        route: str,
    ) -> None:
        raw_ledger_slices[key] = {
            "source_kind": "ledger",
            "document_id": None,
            "title": title,
            "section_label": section_label,
            "snippet": snippet[:240],
            "llm_detail": llm_detail[:4500],
            "citation_label": f"{title} ({section_label})",
            "score": 1.0,
            "route": route,
            "is_user_note": False,
        }

    # 1. Net Worth & Accounts (prefer live repriced realtime NW)
    try:
        try:
            nw = compute_realtime_net_worth(db, ctx, scope)
        except Exception:
            nw = compute_net_worth_summary(db, ctx, scope)
        accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
        metrics["net_worth"] = nw
        metrics["account_count"] = len(accs)
        assets_minor = int(nw.get("assets_minor") or 0)
        liabilities_minor = int(nw.get("liabilities_minor") or 0)
        rt_bal_map = {row["account_id"]: int(row["value_minor"]) for row in nw.get("accounts", []) if row.get("account_id")}
        top_accs = sorted(
            accs,
            key=lambda x: abs(rt_bal_map.get(x.id, int(x.current_balance_minor or 0))),
            reverse=True,
        )[:6]
        top_str = ", ".join(
            f"{a.name} ({a.account_class}): {_fmt_usd(rt_bal_map.get(a.id, a.current_balance_minor))}"
            for a in top_accs
        )
        snippet = (
            f"Net Worth {_fmt_usd(nw.get('net_worth_minor'))} "
            f"(Assets {_fmt_usd(assets_minor)}, Liabilities {_fmt_usd(liabilities_minor)})"
            + (f". Top: {top_str}" if top_str else "")
        )
        _make_ledger_slice("net_worth", "Net Worth & Accounts", f"{len(accs)} active accounts", snippet, snippet, "/accounts")
        tags.append("Net Worth")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "net_worth", exc, exc_info=True)

    # 2. Portfolio Holdings
    try:
        p_sum, holdings = compute_portfolio(db, ctx, scope)
        metrics["portfolio"] = p_sum
        top_holdings = sorted(holdings, key=lambda h: int(h.get("market_value_minor") or 0), reverse=True)[:6]
        if top_holdings and top_holdings[0].get("symbol"):
            metrics["top_symbol"] = str(top_holdings[0]["symbol"])
        h_str = ", ".join(f"{h.get('symbol')}: {_fmt_usd(h.get('market_value_minor'))}" for h in top_holdings)
        p_val = p_sum.get("total_value_minor") or p_sum.get("total_market_value_minor")
        gain_minor = p_sum.get("total_unrealized_gain_minor")
        gain_str = f", Unrealized G/L {_fmt_usd(gain_minor)}" if gain_minor is not None else ""
        snippet = f"Total Market Value {_fmt_usd(p_val)}{gain_str} across {len(holdings)} holdings" + (f" ({h_str})" if h_str else "")
        _make_ledger_slice("portfolio", "Portfolio Holdings", f"{len(holdings)} holdings", snippet, snippet, "/portfolio")
        tags.append("Portfolio")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "portfolio", exc, exc_info=True)

    # 3. Cashflow Actuals
    try:
        month_str = date.today().strftime("%Y-%m")
        cf = compute_cashflow_summary(db, ctx, scope, month_str)
        metrics["cashflow"] = cf
        sr_pct = round(int(cf.get("savings_rate_bps") or 0) / 100.0, 1)
        snippet = (
            f"Income {_fmt_usd(cf.get('income_minor'))}, Expenses {_fmt_usd(cf.get('expense_minor'))}, "
            f"Net {_fmt_usd(cf.get('net_cashflow_minor'))} ({sr_pct}% savings rate)"
        )
        _make_ledger_slice("cashflow", f"Cashflow ({month_str})", str(cf.get("data_source", "actuals")), snippet, snippet, "/cashflow")
        tags.append("Cashflow")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "cashflow", exc, exc_info=True)

    # 4. Cashflow Model (Structured Monthly Plan)
    try:
        cf_model = get_cashflow_model(db, ctx, scope=scope)
        metrics["cashflow_model"] = cf_model
        cm_sum = cf_model.get("summary") or {}
        inc_streams = [
            f"{s.get('name')}: {_fmt_usd(s.get('monthly_amount_minor') or s.get('amount_minor'))}/mo"
            for s in (cf_model.get("income_streams") or [])[:4]
            if s.get("name")
        ]
        cm_snippet = (
            f"Plan Net Income {_fmt_usd(cm_sum.get('monthly_net_income_minor'))}/mo, "
            f"Expenses {_fmt_usd(cm_sum.get('monthly_expenses_typical_minor'))}/mo, "
            f"Projected Savings {_fmt_usd(cm_sum.get('projected_monthly_savings_typical_minor'))}/mo"
        )
        cm_detail = cm_snippet + (f" | Streams: {', '.join(inc_streams)}" if inc_streams else "")
        _make_ledger_slice("cashflow_model", "Cashflow Model", "monthly plan", cm_snippet, cm_detail, "/cashflow")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "cashflow_model", exc, exc_info=True)

    # 5. Tax Estimate (fixed keyword call & exact keys)
    try:
        tax_year = date.today().year
        tx = compute_tax_estimate(db, ctx, tax_year=tax_year, scope=scope)
        metrics["tax"] = tx
        fs_label = str(tx.get("filing_status_label") or str(tx.get("filing_status") or "mfj").upper())
        state_code = str(tx.get("state_code") or "CA")
        st_lbl = f"{state_code} {fs_label}"
        fed_eff = round(int((tx.get("federal") or {}).get("effective_rate_bps") or 0) / 100.0, 1)
        st_eff = round(int((tx.get("state") or {}).get("effective_rate_bps") or 0) / 100.0, 1)

        net_bal = int(tx.get("net_balance_due_minor") or 0)
        if net_bal < 0:
            net_bal_str = f"Estimated Net Refund {_fmt_usd(abs(net_bal))} (overpaid; NOT balance due)"
        elif net_bal > 0:
            net_bal_str = f"Estimated Net Balance Due {_fmt_usd(net_bal)}"
        else:
            net_bal_str = "Estimated Net Balance $0 (even)"

        tx_snippet = (
            f"Pre-Tax Gross {_fmt_usd(tx.get('annualized_gross_minor'))}, AGI {_fmt_usd(tx.get('agi_minor'))}, "
            f"Combined Tax {_fmt_usd(tx.get('total_liability_minor'))}, "
            f"Withheld {_fmt_usd(tx.get('projected_total_withheld_minor'))}, "
            f"{net_bal_str}"
        )
        tx_detail = (
            f"{tax_year} {st_lbl} (source: {tx.get('data_source', 'estimate')}): "
            f"Annualized Pre-Tax Gross {_fmt_usd(tx.get('annualized_gross_minor'))}, "
            f"Pre-Tax Deductions (401k + HSA) {_fmt_usd(tx.get('pretax_deductions_minor'))}, "
            f"Employer 401k Match {_fmt_usd(tx.get('employer_401k_match_minor'))}, "
            f"After-tax 401k {_fmt_usd(tx.get('aftertax_401k_minor'))}, "
            f"Federal AGI (apples-to-apples with prior-year Form 1040 Line 11 AGI) {_fmt_usd(tx.get('agi_minor'))}, "
            f"Fed Taxable {_fmt_usd(tx.get('fed_taxable_income_minor'))}, "
            f"State Taxable {_fmt_usd(tx.get('state_taxable_income_minor'))}, "
            f"Fed Tax {_fmt_usd(tx.get('fed_liability_minor'))} ({fed_eff}% eff), "
            f"State Tax {_fmt_usd(tx.get('state_liability_minor'))} ({st_eff}% eff), "
            f"FICA {_fmt_usd(tx.get('fica_total_liability_minor'))}, "
            f"Combined Total Tax Liability (Fed + State) {_fmt_usd(tx.get('total_liability_minor'))}, "
            f"Projected Withheld {_fmt_usd(tx.get('projected_total_withheld_minor'))} "
            f"(Fed {_fmt_usd(tx.get('projected_fed_withheld_minor'))}, State {_fmt_usd(tx.get('projected_state_withheld_minor'))}), "
            f"{net_bal_str}, "
            f"Safe Harbor Target {_fmt_usd(tx.get('safe_harbor_target_minor'))}, "
            f"Safe Harbor Gap {_fmt_usd(tx.get('safe_harbor_gap_minor'))}"
            + (", HSA State Non-Conforming" if tx.get("hsa_state_nonconforming") else "")
        )
        mr = tx.get("marginal_rates")
        if isinstance(mr, dict) and int(mr.get("combined_ordinary_marginal_bps") or 0) > 0:
            tx_detail += (
                f" | Marginal Rates: Fed Ordinary {int(mr.get('fed_ordinary_marginal_bps') or 0) / 100:.1f}%, "
                f"Fed LTCG {int(mr.get('fed_ltcg_marginal_bps') or 0) / 100:.1f}%, "
                f"State {int(mr.get('state_marginal_bps') or 0) / 100:.1f}%, "
                f"Combined Ordinary {int(mr.get('combined_ordinary_marginal_bps') or 0) / 100:.1f}%, "
                f"Combined LTCG {int(mr.get('combined_ltcg_marginal_bps') or 0) / 100:.1f}%"
            )
        if int(tx.get("schedule_2_total_minor") or 0) > 0:
            tx_detail += (
                f" | Schedule 2 Surtaxes: {_fmt_usd(tx.get('schedule_2_total_minor'))} "
                f"(NIIT {_fmt_usd(tx.get('niit_minor'))} + Addl Medicare {_fmt_usd(tx.get('additional_medicare_minor'))})"
            )
        ded_s = tx.get("deduction_summary")
        if isinstance(ded_s, dict) and int(ded_s.get("fed_deduction_minor") or 0) > 0:
            tx_detail += (
                f" | Deduction: {str(ded_s.get('fed_chosen_type') or 'standard').title()} {_fmt_usd(ded_s.get('fed_deduction_minor'))} "
                f"(Std {_fmt_usd(ded_s.get('fed_standard_minor'))} vs Itemized {_fmt_usd(ded_s.get('fed_itemized_minor'))})"
            )
        f_sh = tx.get("federal_safe_harbor")
        s_sh = tx.get("state_safe_harbor")
        if isinstance(f_sh, dict) and isinstance(s_sh, dict):
            ca_1m_note = " [CA $1M Rule: 110% PY Disallowed]" if s_sh.get("ca_high_income_disallowed") else ""
            tx_detail += (
                f" | Split Safe Harbor: Fed {_fmt_usd(f_sh.get('target_minor'))} (gap {_fmt_usd(f_sh.get('gap_minor'))}, {f_sh.get('rule_used')}), "
                f"{state_code} {_fmt_usd(s_sh.get('target_minor'))} (gap {_fmt_usd(s_sh.get('gap_minor'))}, {s_sh.get('rule_used')}){ca_1m_note}"
            )
        diags = tx.get("diagnostics") or []
        if diags:
            tx_detail += " | Top Diagnostics: " + "; ".join(str(d.get("title") or "") for d in diags[:3])
        cur_fr = tx.get("filed_return")
        if isinstance(cur_fr, dict) and isinstance(cur_fr.get("actuals"), dict):
            fr_a = cur_fr["actuals"]
            tx_detail += (
                f" | Filed Return ({cur_fr.get('document_title')}): "
                f"Fed Wages {_fmt_usd(fr_a.get('fed_wages_minor'))}, "
                f"Fed AGI {_fmt_usd(fr_a.get('fed_agi_minor'))}, "
                f"Fed Tax {_fmt_usd(fr_a.get('fed_total_tax_minor'))}, "
                f"State Tax {_fmt_usd(fr_a.get('ca_total_tax_minor'))}, "
                f"Fed Refund {_fmt_usd(fr_a.get('fed_refund_minor'))}, "
                f"Fed Owed {_fmt_usd(fr_a.get('fed_owed_minor'))}"
            )
        rec_info = tx.get("income_reconciliation")
        if isinstance(rec_info, dict) and rec_info.get("status") not in ("reconciled", "no_data", None):
            tx_detail += f" | Income Reconciliation ({rec_info.get('status')}): {rec_info.get('summary')}"
        _make_ledger_slice("tax", f"Tax Estimate ({tax_year})", st_lbl, tx_snippet, tx_detail, "/tax")

        # 5b. Multi-Year Filed Tax Return History + YoY Delta Comparison
        try:
            from app.services.tax_service import list_filed_tax_returns

            filed_hist = list_filed_tax_returns(db, ctx, scope=scope)
            if filed_hist:
                hist_lines: list[str] = []
                cur_agi = int(tx.get("agi_minor") or 0)
                cur_fed_tax = int(tx.get("fed_liability_minor") or 0)
                cur_st_tax = int(tx.get("state_liability_minor") or 0)
                cur_tot_tax = int(tx.get("total_liability_minor") or 0)
                for fr in filed_hist:
                    yr = int(fr["tax_year"])
                    act = fr.get("actuals") or {}
                    f_wages = int(act.get("fed_wages_minor") or 0)
                    f_agi = int(act.get("fed_agi_minor") or 0)
                    f_taxable = int(act.get("fed_taxable_income_minor") or 0)
                    f_tax = int(act.get("fed_total_tax_minor") or 0)
                    f_wh = int(act.get("fed_withheld_minor") or 0)
                    f_ref = int(act.get("fed_refund_minor") or 0)
                    f_owed = int(act.get("fed_owed_minor") or 0)
                    c_agi = int(act.get("ca_agi_minor") or f_agi)
                    c_taxable = int(act.get("ca_taxable_income_minor") or 0)
                    c_tax = int(act.get("ca_total_tax_minor") or 0)
                    c_ref = int(act.get("ca_refund_minor") or 0)
                    c_owed = int(act.get("ca_owed_minor") or 0)
                    w2_401k = int(act.get("w2_pretax_401k_minor") or 0)
                    w2_hsa = int(act.get("w2_pretax_hsa_minor") or 0)
                    comb_tax = f_tax + c_tax
                    f_eff = round(f_tax * 100.0 / f_agi, 1) if f_agi > 0 else 0.0
                    c_eff = round(c_tax * 100.0 / c_agi, 1) if c_agi > 0 else 0.0
                    sh_110_fed = int(round(f_tax * 1.10))
                    sh_110_st = int(round(c_tax * 1.10))

                    fed_parts = [
                        f"Fed W-2 Box 1 Wages (Form 1040 Line 1z, post-pretax) {_fmt_usd(f_wages)}",
                        f"Fed AGI (post-pretax) {_fmt_usd(f_agi)}",
                        f"Fed Taxable {_fmt_usd(f_taxable)}" if f_taxable > 0 else "Fed Taxable Not extracted",
                        f"Fed Total Tax {_fmt_usd(f_tax)} ({f_eff}% eff)",
                    ]
                    if f_wh > 0:
                        fed_parts.append(f"Fed Withheld {_fmt_usd(f_wh)}")
                    if f_ref > 0:
                        fed_parts.append(f"Fed Refund {_fmt_usd(f_ref)}")
                    elif f_owed > 0:
                        fed_parts.append(f"Fed Owed {_fmt_usd(f_owed)}")
                    if w2_401k > 0:
                        fed_parts.append(f"W-2 Pre-Tax 401(k) (Box 12 Code D) {_fmt_usd(w2_401k)}")
                    if w2_hsa > 0:
                        fed_parts.append(f"W-2 Pre-Tax HSA (Box 12 Code W) {_fmt_usd(w2_hsa)}")

                    st_parts = [
                        f"State AGI {_fmt_usd(c_agi)}",
                        f"State Taxable {_fmt_usd(c_taxable)}" if c_taxable > 0 else "State Taxable Not extracted",
                        f"State Total Tax {_fmt_usd(c_tax)} ({c_eff}% eff)",
                    ]
                    if c_ref > 0:
                        st_parts.append(f"State Refund {_fmt_usd(c_ref)}")
                    elif c_owed > 0:
                        st_parts.append(f"State Owed {_fmt_usd(c_owed)}")

                    yr_line = (
                        f"TY {yr} ({fr.get('document_title')}, {fs_label}): "
                        f"Combined Total Tax (Fed + State) {_fmt_usd(comb_tax)} (Fed {_fmt_usd(f_tax)} + State {_fmt_usd(c_tax)}); "
                        + ", ".join(fed_parts)
                        + "; "
                        + ", ".join(st_parts)
                        + f"; 110% Safe Harbor Target for {yr + 1}: Fed {_fmt_usd(sh_110_fed)}, State {_fmt_usd(sh_110_st)}"
                    )
                    val_warns = fr.get("validation_warnings") or []
                    if val_warns:
                        warn_txt = "; ".join(f"{w.get('code')}: {w.get('message')}" for w in val_warns[:3])
                        yr_line += f" [VALIDATION WARNING: {warn_txt}]"
                    if yr < tax_year and (cur_agi > 0 or cur_tot_tax > 0):
                        agi_delta = cur_agi - f_agi
                        fed_tax_delta = cur_fed_tax - f_tax
                        st_tax_delta = cur_st_tax - c_tax
                        comb_tax_delta = cur_tot_tax - comb_tax
                        yr_line += (
                            f" | YoY ({tax_year} est vs {yr} filed): "
                            f"AGI delta {'+' if agi_delta >= 0 else ''}{_fmt_usd(agi_delta)}, "
                            f"Fed Tax delta {'+' if fed_tax_delta >= 0 else ''}{_fmt_usd(fed_tax_delta)}, "
                            f"State Tax delta {'+' if st_tax_delta >= 0 else ''}{_fmt_usd(st_tax_delta)}, "
                            f"Combined Tax delta {'+' if comb_tax_delta >= 0 else ''}{_fmt_usd(comb_tax_delta)}"
                        )
                    hist_lines.append(yr_line)
                yrs_str = ", ".join(str(r["tax_year"]) for r in filed_hist)
                _make_ledger_slice(
                    "filed_tax_history",
                    f"Filed Tax Returns ({yrs_str})",
                    "multi-year actuals",
                    f"Filed returns on file for {yrs_str} ({len(filed_hist)} years)",
                    " || ".join(hist_lines),
                    "/tax",
                )
        except Exception as exc:
            logger.warning("Advisor context slice '%s' failed: %s", "filed_tax_history", exc, exc_info=True)
        util = tx.get("tax_advantaged_utilization")
        if isinstance(util, dict):
            util_parts: list[str] = []
            for pu in util.get("per_partner") or []:
                pname = str(pu.get("partner_name") or "Partner")
                ee_status = (
                    "MAXED"
                    if pu.get("ee_401k_maxed")
                    else f"{_fmt_usd(pu.get('ee_401k_remaining_minor'))} remaining"
                )
                c415_status = (
                    "MAXED"
                    if pu.get("maxed_415c")
                    else f"{_fmt_usd(pu.get('remaining_415c_minor'))} remaining"
                )
                util_parts.append(
                    f"{pname}: 401(k) EE {_fmt_usd(pu.get('ee_401k_minor'))} / "
                    f"{_fmt_usd(pu.get('ee_401k_limit_minor'))} ({ee_status}); "
                    f"415(c) Total (EE+ER+After-tax) {_fmt_usd(pu.get('total_415c_minor'))} / "
                    f"{_fmt_usd(pu.get('limit_415c_minor'))} ({c415_status}; "
                    f"ER Match {_fmt_usd(pu.get('er_401k_match_minor'))}, "
                    f"Mega Backdoor After-tax {_fmt_usd(pu.get('aftertax_401k_minor'))})"
                )
            hh_hsa = util.get("household_hsa") or {}
            hsa_status = (
                "MAXED"
                if hh_hsa.get("hsa_maxed")
                else f"{_fmt_usd(hh_hsa.get('hsa_remaining_minor'))} remaining"
            )
            util_parts.append(
                f"Household HSA: {_fmt_usd(hh_hsa.get('total_hsa_minor'))} / "
                f"{_fmt_usd(hh_hsa.get('hsa_limit_minor'))} ({hsa_status}; "
                f"EE {_fmt_usd(hh_hsa.get('hsa_ee_minor'))} + ER Seed {_fmt_usd(hh_hsa.get('hsa_er_seed_minor'))})"
            )
            fsa_minor = int(util.get("health_fsa_minor") or 0)
            if fsa_minor > 0:
                util_parts.append(f"Health FSA: {_fmt_usd(fsa_minor)}")
            util_text = " | ".join(util_parts)
            _make_ledger_slice(
                "tax_advantaged",
                f"Tax-Advantaged Contributions ({tax_year})",
                "IRS limits",
                util_text[:240],
                util_text,
                "/tax",
            )
        tags.append("Taxes")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "tax", exc, exc_info=True)

    # 6. Retirement / Net Worth Forecast
    try:
        fc = simulate_forecast(db, ctx, scope)
        metrics["forecast"] = fc
        hz = int(fc.get("horizon_years") or 30)
        fc_assump = fc.get("assumptions_summary") or {}
        fc_snippet = (
            f"{hz}y Forecast: Starting {_fmt_usd(fc.get('starting_net_worth_minor'))} -> "
            f"Ending Nominal {_fmt_usd(fc.get('ending_nominal_net_worth_minor'))} "
            f"(Real {_fmt_usd(fc.get('ending_real_net_worth_minor'))}), "
            f"Monthly Savings {_fmt_usd(fc_assump.get('effective_monthly_savings_minor'))}"
        )
        _make_ledger_slice("forecast", "Retirement Forecast", f"{hz}-year horizon", fc_snippet, fc_snippet, "/forecast")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "forecast", exc, exc_info=True)

    # 7. 4-Pillar Insights (uses rationale, not summary)
    try:
        adv = generate_recommendations(db, ctx, scope)
        metrics["advisor"] = adv
        recs = (adv.get("recommendations") or [])[:4]
        rec_short = "; ".join(f"{r.get('title')}" for r in recs if r.get("title"))
        rec_rich = "; ".join(
            f"[{r.get('pillar')}] {r.get('title')}: {str(r.get('rationale') or '')[:110]}"
            for r in recs
            if r.get("title")
        )
        adv_snippet = f"Health Score {adv.get('health_score', 'N/A')}/100" + (f". Top alerts: {rec_short}" if rec_short else "")
        adv_detail = f"Health Score {adv.get('health_score', 'N/A')}/100" + (f". Alerts: {rec_rich}" if rec_rich else "")
        _make_ledger_slice("advisor", "4-Pillar Insights", f"Score {adv.get('health_score', 'N/A')}/100", adv_snippet, adv_detail, "/advisor")
        tags.append("4-Pillar Insights")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "advisor", exc, exc_info=True)

    # 7b. Proactive Vault Intelligence summary
    try:
        from app.services.vault_intelligence import compute_vault_insights

        vi = compute_vault_insights(db, ctx, scope=scope)
        vi_sum = vi.get("summary") or {}
        vi_items = (vi.get("insights") or [])[:3]
        vi_gaps = "; ".join(f"[{it.get('severity')}] {it.get('title')}" for it in vi_items if it.get("title"))
        vi_snippet = (
            f"Vault: {vi_sum.get('total_docs', 0)} docs "
            f"(OCR: {vi_sum.get('ocr_count', 0)}, Unrouted: {vi_sum.get('unrouted_count', 0)})"
            + (f". Alerts: {vi_gaps}" if vi_gaps else "")
        )
        _make_ledger_slice("vault_intelligence", "Vault Intelligence", "document coverage", vi_snippet, vi_snippet, "/documents")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "vault_intelligence", exc, exc_info=True)

    # 7c. Full Vault Catalog (every visible latest document + structured metrics + verbatim user notes)
    visible_latest_docs: list[Any] = []
    notes_by_doc_id: dict[str, list[Any]] = {}
    try:
        from app.db.models import DocumentChunk, DocumentNote, VaultDocument
        from app.services.rag_documents import _scoped_documents_stmt

        all_vdocs = list(
            db.scalars(
                _scoped_documents_stmt(ctx, scope).order_by(
                    VaultDocument.document_date.desc(),
                    VaultDocument.version_number.desc(),
                    VaultDocument.created_at.desc(),
                )
            )
        )
        seen_series: set[str] = set()
        for vd in all_vdocs:
            if vd.series_key not in seen_series:
                seen_series.add(vd.series_key)
                visible_latest_docs.append(vd)
        if visible_latest_docs:
            vdoc_ids = [d.id for d in visible_latest_docs]
            for n in db.scalars(
                select(DocumentNote).where(DocumentNote.document_id.in_(vdoc_ids)).order_by(DocumentNote.created_at.asc())
            ):
                notes_by_doc_id.setdefault(n.document_id, []).append(n)
            cat_entries: list[str] = []
            for vd in visible_latest_docs:
                summ_obj = json.loads(vd.structured_summary_json) if vd.structured_summary_json else {}
                if not isinstance(summ_obj, dict):
                    summ_obj = {}
                ocr_tag = ", OCR" if summ_obj.get("ocr_applied") else ""
                note_strs = [
                    f"[{n.directive_tag}] {n.note_text}" for n in notes_by_doc_id.get(vd.id, [])
                ]
                note_part = f" Notes: {'; '.join(note_strs)}" if note_strs else ""
                cat_entries.append(
                    f"{vd.title} ({vd.category}, {vd.document_date}, {vd.file_ext}, {vd.raw_text_char_count} chars{ocr_tag}){note_part}"
                )
            cat_detail = " | ".join(cat_entries)
            _make_ledger_slice(
                "vault_catalog",
                f"Vault Document Catalog ({len(visible_latest_docs)} files)",
                "all visible docs",
                f"{len(visible_latest_docs)} visible vault documents indexed",
                cat_detail,
                "/documents",
            )
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "vault_catalog", exc, exc_info=True)

    # 8. Full Raw Vault Document Access (BM25 top_k=24 + deterministic year/category/title matching, up to 8 docs / 28,000 chars)
    dedup_doc_slices: list[dict[str, Any]] = []
    try:
        from app.db.models import DocumentChunk

        eff_query = _augment_search_query(query, prior_user_query)
        doc_hits = search_documents(db, ctx, query=eff_query, scope=scope, top_k=24)
        grouped: dict[str, dict[str, Any]] = {}
        doc_order: list[str] = []

        for hit in doc_hits:
            doc_key = str(hit.get("document_id") or hit.get("title") or "")
            if not doc_key:
                continue
            sec_lbl = str(hit.get("section_label") or "").strip()
            hit_snip = str(hit.get("snippet") or "").strip()
            if doc_key not in grouped:
                grouped[doc_key] = {
                    **hit,
                    "source_kind": "document",
                    "route": "/documents",
                    "_sections": [sec_lbl] if sec_lbl else [],
                    "_snippets": [hit_snip] if hit_snip else [],
                }
                doc_order.append(doc_key)
            else:
                entry = grouped[doc_key]
                if sec_lbl and sec_lbl not in entry["_sections"] and len(entry["_sections"]) < 4:
                    entry["_sections"].append(sec_lbl)
                if hit_snip and hit_snip not in entry["_snippets"] and len(entry["_snippets"]) < 3:
                    entry["_snippets"].append(hit_snip)
                if float(hit.get("score") or 0) > float(entry.get("score") or 0):
                    entry["score"] = hit.get("score")
                    if hit_snip:
                        entry["snippet"] = hit_snip

        # Deterministic matching by year, category keyword, or title tokens
        q_low = eff_query.lower()
        q_years = set(re.findall(r"\b(20\d{2})\b", q_low))
        q_tokens = {tok for tok in re.findall(r"[a-z0-9]{3,}", q_low) if tok not in {"the", "and", "for", "with", "how", "what", "are", "from"}}
        cat_kw_map: dict[str, tuple[str, ...]] = {
            "tax_returns": ("tax", "1040", "540", "return", "agi", "refund", "safe harbor"),
            "paystubs_w2": ("paystub", "w-2", "w2", "salary", "payroll", "401k", "hsa", "withhold"),
            "portfolio_statements": ("portfolio", "investment", "brokerage", "holdings", "xlsx", "spreadsheet", "statement"),
            "bank_credit_statements": ("bank", "checking", "credit", "statement", "spending"),
            "insurance_benefits": ("insurance", "policy", "benefits", "coverage", "deductible"),
        }
        vdoc_by_id = {vd.id: vd for vd in visible_latest_docs}
        for vd in visible_latest_docs:
            if vd.id in grouped:
                continue
            hay = f"{vd.title} {vd.filename} {vd.document_date} {vd.category}".lower()
            year_hit = any(yr in hay for yr in q_years)
            cat_hit = any(kw in q_low for kw in cat_kw_map.get(vd.category, ()))
            title_hit = any(tok in vd.title.lower() or tok in vd.filename.lower() for tok in q_tokens)
            note_hit = "note" in q_low and bool(notes_by_doc_id.get(vd.id))
            if year_hit or cat_hit or title_hit or note_hit:
                grouped[vd.id] = {
                    "document_id": vd.id,
                    "title": vd.title,
                    "category": vd.category,
                    "document_date": vd.document_date,
                    "version_number": vd.version_number,
                    "section_label": "Full Document",
                    "snippet": f"{vd.title} ({vd.document_date})",
                    "score": 0.9 if year_hit else 0.75,
                    "is_user_note": False,
                    "source_kind": "document",
                    "route": "/documents",
                    "_sections": ["Full Document"],
                    "_snippets": [],
                }
                doc_order.append(vd.id)

        selected_ids = doc_order[:5]
        chunks_by_doc: dict[str, list[Any]] = {}
        if selected_ids:
            for ch in db.scalars(
                select(DocumentChunk)
                .where(DocumentChunk.document_id.in_(selected_ids))
                .order_by(DocumentChunk.document_id.asc(), DocumentChunk.chunk_index.asc())
            ):
                chunks_by_doc.setdefault(ch.document_id, []).append(ch)

        total_budget = 14_000
        used_chars = 0
        for dk in selected_ids:
            if used_chars >= total_budget:
                break
            entry = grouped[dk]
            secs = entry.pop("_sections", [])
            snips = entry.pop("_snippets", [])
            combined_sec = ", ".join(secs) if secs else str(entry.get("section_label") or "Document")
            primary_snip = str(entry.get("snippet") or (snips[0] if snips else ""))[:240]

            parts: list[str] = []
            vd = vdoc_by_id.get(dk)
            if vd is not None:
                doc_notes = notes_by_doc_id.get(dk, [])
                if doc_notes:
                    parts.append("USER NOTES: " + " | ".join(f"[{n.directive_tag}] {n.note_text}" for n in doc_notes))
                doc_chunks = chunks_by_doc.get(dk, [])
                raw_text_body = "\n".join(
                    ch.content.strip() for ch in doc_chunks if ch.source_type != "user_note" and ch.content
                ).strip()
                if raw_text_body:
                    parts.append(raw_text_body)
            elif snips:
                parts.append(" | ".join(snips))

            remaining = min(3_500, total_budget - used_chars)
            rich_text = "\n".join(parts)[:remaining] if parts else primary_snip[:remaining]
            used_chars += len(rich_text)
            entry["section_label"] = combined_sec
            entry["snippet"] = primary_snip
            entry["llm_detail"] = rich_text
            dedup_doc_slices.append(entry)
        if dedup_doc_slices:
            tags.append("Vault Docs")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "documents", exc, exc_info=True)

    # 9. Runtime RSI Invariant Guardrails (included in ALL presets)
    try:
        from app.services.finance_invariants import collect_runtime_rsi_warnings

        rsi_warnings = collect_runtime_rsi_warnings(
            db,
            ctx,
            scope,
            tax_est=metrics.get("tax"),
            filed_hist=metrics.get("filed_tax_history"),
            forecast=metrics.get("forecast"),
        )
        metrics["rsi_warnings"] = rsi_warnings
        if rsi_warnings:
            warn_lines = [
                f"[{w.get('pillar')}/{w.get('code')}] {w.get('message')}"
                for w in rsi_warnings[:10]
            ]
            rsi_detail = (
                "CRITICAL RSI GUARDRAIL — Flag these active invariant warnings to the user BEFORE citing affected numbers: "
                + " | ".join(warn_lines)
            )
            rsi_snippet = f"{len(rsi_warnings)} active RSI warning(s): " + "; ".join(
                f"[{w.get('pillar')}/{w.get('code')}]" for w in rsi_warnings[:4]
            )
        else:
            rsi_snippet = "All runtime RSI checks passed (0 active invariant violations)."
            rsi_detail = "All runtime RSI checks passed across Past, Vault, Present, and Future."
        _make_ledger_slice("rsi_guardrails", "RSI Guardrails", "runtime verification", rsi_snippet, rsi_detail, "/settings")
    except Exception as exc:
        logger.warning("Advisor context slice '%s' failed: %s", "rsi_guardrails", exc, exc_info=True)

    # Order sources so the focused pillar is ALWAYS Source [1]
    order_by_preset: dict[str, list[str]] = {
        "tax": ["tax", "filed_tax_history", "tax_advantaged", "rsi_guardrails", "cashflow_model", "net_worth", "portfolio", "cashflow", "forecast", "vault_catalog", "vault_intelligence", "advisor"],
        "portfolio": ["portfolio", "net_worth", "rsi_guardrails", "tax", "filed_tax_history", "tax_advantaged", "cashflow_model", "cashflow", "forecast", "vault_catalog", "vault_intelligence", "advisor"],
        "cashflow": ["cashflow", "cashflow_model", "rsi_guardrails", "net_worth", "tax", "filed_tax_history", "tax_advantaged", "portfolio", "forecast", "vault_catalog", "vault_intelligence", "advisor"],
        "retirement": ["forecast", "portfolio", "rsi_guardrails", "net_worth", "cashflow_model", "cashflow", "tax", "filed_tax_history", "tax_advantaged", "vault_catalog", "vault_intelligence", "advisor"],
        "documents": ["vault_catalog", "vault_intelligence", "rsi_guardrails", "tax", "filed_tax_history", "net_worth", "tax_advantaged", "portfolio", "cashflow", "cashflow_model", "forecast", "advisor"],
        "all": ["net_worth", "portfolio", "cashflow", "cashflow_model", "tax", "filed_tax_history", "tax_advantaged", "forecast", "vault_catalog", "vault_intelligence", "advisor", "rsi_guardrails"],
    }
    ordered_keys = order_by_preset.get(preset, order_by_preset["all"])

    combined_raw: list[dict[str, Any]] = []
    if preset == "documents":
        combined_raw.extend(dedup_doc_slices)
        for k in ordered_keys:
            if k in raw_ledger_slices:
                combined_raw.append(raw_ledger_slices[k])
    else:
        for k in ordered_keys:
            if k in raw_ledger_slices:
                combined_raw.append(raw_ledger_slices[k])
        combined_raw.extend(dedup_doc_slices)

    sources: list[dict[str, Any]] = []
    prompt_lines: list[str] = []
    for idx, item in enumerate(combined_raw, start=1):
        llm_detail = str(item.pop("llm_detail", item.get("snippet") or ""))
        item["index"] = idx
        sources.append(item)
        prompt_lines.append(
            f"[{idx}] {item['title']} ({item.get('section_label') or item['source_kind']}): {llm_detail}"
        )

    context_text = (
        "SOURCES:\n" + "\n".join(prompt_lines)
        if prompt_lines
        else "SOURCES:\n(No financial records are currently populated in this vault.)"
    )
    return context_text, tags, sources, metrics


def _contextual_fallback_followups(
    preset: str,
    metrics: dict[str, Any],
    citations: list[dict[str, Any]],
) -> list[str]:
    """Generate concise, data-specific follow-up questions when the model omits FOLLOWUPS:."""
    out: list[str] = []
    tx = metrics.get("tax") if isinstance(metrics.get("tax"), dict) else None
    if preset == "tax" and tx is not None:
        gap = int(tx.get("safe_harbor_gap_minor") or 0)
        due = int(tx.get("net_balance_due_minor") or 0)
        if gap > 0:
            out.append(f"How do I close my {_fmt_usd(gap)} safe-harbor gap?")
        elif due > 0:
            out.append(f"How can I cover my {_fmt_usd(due)} est. tax balance?")
        else:
            out.append(f"Compare my {tx.get('tax_year', date.today().year)} fed vs. state tax rates")
    top_sym = metrics.get("top_symbol")
    if top_sym and len(out) < 3:
        out.append(f"How concentrated am I in {top_sym}?")
    doc_cits = [c for c in citations if c.get("source_kind") == "document"]
    if doc_cits and len(out) < 3:
        doc_title = str(doc_cits[0].get("title") or "my document")[:32]
        out.append(f"Key figures in {doc_title}?")
    if tx is not None and preset != "tax" and len(out) < 3:
        due = int(tx.get("net_balance_due_minor") or 0)
        if due > 0:
            out.append(f"How can I cover my {_fmt_usd(due)} tax gap?")
        else:
            out.append(f"Check my {tx.get('tax_year', date.today().year)} withholding safe harbor")
    cf = metrics.get("cashflow") if isinstance(metrics.get("cashflow"), dict) else None
    if cf is not None and len(out) < 3:
        sr_pct = round(int(cf.get("savings_rate_bps") or 0) / 100.0, 1)
        out.append(f"How do I raise my {sr_pct}% savings rate?")
    if len(out) < 3:
        out.append("What is my highest-impact move this month?")
    if len(out) < 3:
        out.append("Break down my largest accounts")
    return out[:3]


def _build_structured_meta(
    *,
    query: str,
    preset: str,
    scope: ScopeType,
    metrics: dict[str, Any],
    citations: list[dict[str, Any]],
    model_used: str | None,
    provider_used: str | None,
    fallback_reason: str | None = None,
    parsed_followups: list[str] | None = None,
) -> dict[str, Any]:
    """Build grounded KPI pills, interactive actions, follow-up chips, and transparent local grounding trace."""
    key_metrics: list[dict[str, str]] = []
    grounding_steps: list[dict[str, str]] = []

    nw = metrics.get("net_worth") if isinstance(metrics.get("net_worth"), dict) else None
    port = metrics.get("portfolio") if isinstance(metrics.get("portfolio"), dict) else None
    cf = metrics.get("cashflow") if isinstance(metrics.get("cashflow"), dict) else None
    tx = metrics.get("tax") if isinstance(metrics.get("tax"), dict) else None
    adv = metrics.get("advisor") if isinstance(metrics.get("advisor"), dict) else None

    if nw is not None:
        nw_minor = int(nw.get("net_worth_minor") or 0)
        nw_tone = "positive" if nw_minor > 0 else ("warning" if nw_minor < 0 else "neutral")
        key_metrics.append({"label": "Net Worth", "value": _fmt_usd(nw_minor), "tone": nw_tone})
        grounding_steps.append(
            {
                "label": "Net Worth & Accounts",
                "detail": f"{_fmt_usd(nw_minor)} across {int(metrics.get('account_count') or 0)} active account(s) ({scope})",
            }
        )

    if port is not None:
        p_val = int(port.get("total_value_minor") or port.get("total_market_value_minor") or 0)
        if preset in ("portfolio", "retirement", "all"):
            key_metrics.append({"label": "Portfolio", "value": _fmt_usd(p_val), "tone": "neutral"})
        grounding_steps.append(
            {
                "label": "Portfolio Holdings",
                "detail": f"Total market value {_fmt_usd(p_val)} ({scope})",
            }
        )

    if cf is not None:
        sr_bps = int(cf.get("savings_rate_bps") or 0)
        sr_pct = round(sr_bps / 100.0, 1)
        sr_tone = "positive" if sr_pct >= 20.0 else ("warning" if sr_pct < 10.0 else "neutral")
        if preset in ("cashflow", "retirement", "all"):
            key_metrics.append({"label": "Savings Rate", "value": f"{sr_pct}%", "tone": sr_tone})
        if preset == "cashflow":
            net_cf = int(cf.get("net_cashflow_minor") or 0)
            key_metrics.append(
                {
                    "label": "Monthly Surplus",
                    "value": _fmt_usd(net_cf),
                    "tone": "positive" if net_cf >= 0 else "warning",
                }
            )
        grounding_steps.append(
            {
                "label": "Cashflow Ledger",
                "detail": f"Income {_fmt_usd(cf.get('income_minor'))}, Expenses {_fmt_usd(cf.get('expense_minor'))} ({sr_pct}% savings)",
            }
        )

    if tx is not None:
        due_minor = int(tx.get("net_balance_due_minor") or 0)
        if preset in ("tax", "all"):
            key_metrics.append(
                {
                    "label": "Est. Tax Balance",
                    "value": _fmt_usd(due_minor),
                    "tone": "warning" if due_minor > 0 else "positive",
                }
            )
        grounding_steps.append(
            {
                "label": "Tax Estimate",
                "detail": f"{tx.get('tax_year', date.today().year)} {str(tx.get('filing_status') or 'mfj').upper()} / {tx.get('state_code', 'CA')} — Total tax {_fmt_usd(tx.get('total_liability_minor'))}",
            }
        )

    if adv is not None:
        score = adv.get("health_score")
        if isinstance(score, (int, float)):
            sc_int = int(round(score))
            sc_tone = "positive" if sc_int >= 75 else ("warning" if sc_int < 55 else "neutral")
            key_metrics.append({"label": "Health Score", "value": f"{sc_int}/100", "tone": sc_tone})
        recs_count = len(adv.get("recommendations") or [])
        grounding_steps.append(
            {
                "label": "4-Pillar Advisor Engine",
                "detail": f"Health score {score if score is not None else 'N/A'}/100 with {recs_count} active recommendation(s)",
            }
        )

    if citations:
        grounding_steps.append(
            {
                "label": "Encrypted Vault Search (BM25)",
                "detail": f"Matched {len(citations)} passage(s) across visible vault documents",
            }
        )
        if preset == "documents":
            key_metrics.append({"label": "Vault Matches", "value": str(len(citations)), "tone": "positive"})
    else:
        grounding_steps.append(
            {
                "label": "Encrypted Vault Search (BM25)",
                "detail": "0 document passages matched this query",
            }
        )

    if model_used and provider_used:
        grounding_steps.append(
            {
                "label": "Local Inference Engine",
                "detail": f"Synthesized locally with {model_used} via {provider_used} (loopback-only)",
            }
        )
    else:
        grounding_steps.append(
            {
                "label": "Local Inference Engine",
                "detail": "Offline deterministic local summary (zero external calls)",
            }
        )
        if fallback_reason:
            grounding_steps.append(
                {
                    "label": "Inference Fallback",
                    "detail": fallback_reason,
                }
            )

    # Cap KPI strip cleanly at 4 items
    key_metrics = key_metrics[:4]

    # Minimal, non-slop suggested_actions (max 2: 1 contextual navigate + at most 1 concrete top-rec task)
    suggested_actions: list[dict[str, str]] = []
    nav_map = {
        "portfolio": ("Open Portfolio", "/portfolio"),
        "tax": ("Open Tax Center", "/tax"),
        "cashflow": ("Open Cashflow", "/cashflow"),
        "retirement": ("Open Forecast", "/forecast"),
        "documents": ("Open Vault Docs", "/documents"),
        "all": ("Open Accounts", "/accounts"),
    }
    nav_label, nav_route = nav_map.get(preset, nav_map["all"])
    suggested_actions.append(
        {
            "id": f"action-nav-{preset}",
            "label": nav_label,
            "kind": "navigate",
            "route": nav_route,
        }
    )

    top_recs = (adv.get("recommendations") or []) if adv else []
    if top_recs:
        pillar_by_preset = {
            "portfolio": "portfolio",
            "tax": "tax",
            "cashflow": "cashflow",
            "retirement": "forecast",
        }
        wanted_pillar = pillar_by_preset.get(preset)
        matched_rec = next(
            (r for r in top_recs if wanted_pillar and str(r.get("pillar") or "").lower() == wanted_pillar),
            top_recs[0],
        )
        rec_title = str(matched_rec.get("title") or "").strip()[:120]
        if rec_title:
            rec_pillar = str(matched_rec.get("pillar") or "general")[:32]
            suggested_actions.append(
                {
                    "id": "action-task-top-rec",
                    "label": f"Add task: {rec_title[:38]}",
                    "kind": "create_task",
                    "task_title": rec_title,
                    "task_category": rec_pillar,
                }
            )

    follow_ups = parsed_followups if parsed_followups else _contextual_fallback_followups(preset, metrics, citations)

    return {
        "key_metrics": key_metrics,
        "suggested_actions": suggested_actions[:2],
        "follow_ups": follow_ups[:3],
        "grounding_steps": grounding_steps,
    }


def _build_deterministic_fallback_answer(
    *,
    query: str,
    metrics: dict[str, Any],
    citations: list[dict[str, Any]],
) -> str:
    """Concise, zero-filler deterministic summary with inline [1], [2] citations when Local AI is offline."""
    _ = query
    idx_by_route = {str(c.get("route") or ""): int(c["index"]) for c in citations if c.get("source_kind") == "ledger" and c.get("index")}
    rows: list[tuple[str, str]] = []

    nw = metrics.get("net_worth")
    if isinstance(nw, dict):
        cite = f" [{idx_by_route['/accounts']}]" if "/accounts" in idx_by_route else ""
        rows.append(("Net Worth", f"**{_fmt_usd(nw.get('net_worth_minor'))}**{cite}"))
    port = metrics.get("portfolio")
    if isinstance(port, dict):
        cite = f" [{idx_by_route['/portfolio']}]" if "/portfolio" in idx_by_route else ""
        p_val = port.get("total_value_minor") or port.get("total_market_value_minor")
        rows.append(("Portfolio", f"**{_fmt_usd(p_val)}**{cite}"))
    cf = metrics.get("cashflow")
    if isinstance(cf, dict):
        cite = f" [{idx_by_route['/cashflow']}]" if "/cashflow" in idx_by_route else ""
        sr_pct = round(int(cf.get("savings_rate_bps") or 0) / 100.0, 1)
        rows.append(("Cashflow", f"Net **{_fmt_usd(cf.get('net_cashflow_minor'))}** ({sr_pct}% savings){cite}"))
    tx = metrics.get("tax")
    if isinstance(tx, dict):
        cite = f" [{idx_by_route['/tax']}]" if "/tax" in idx_by_route else ""
        rows.append((f"Taxes ({tx.get('tax_year', date.today().year)})", f"Est. **{_fmt_usd(tx.get('total_liability_minor'))}**{cite}"))

    lines: list[str] = []
    if rows:
        lines.append("| Metric | Value |")
        lines.append("| --- | --- |")
        for k, v in rows:
            lines.append(f"| {k} | {v} |")

    adv = metrics.get("advisor")
    if isinstance(adv, dict):
        recs = adv.get("recommendations") or []
        if recs and recs[0].get("title"):
            cite = f" [{idx_by_route['/advisor']}]" if "/advisor" in idx_by_route else ""
            lines.append(f"\n**Top priority:** {recs[0]['title']}{cite}")

    doc_cits = [c for c in citations if c.get("source_kind") == "document"]
    if doc_cits:
        top_c = doc_cits[0]
        cite = f" [{top_c['index']}]" if top_c.get("index") else ""
        lines.append(f"\n**Vault match:** {top_c.get('title')} — {str(top_c.get('snippet') or '')[:160]}{cite}")

    return "\n".join(lines).strip() or "No matching local ledger or document data found."


def _build_system_prompt(eff_scope: ScopeType, context_preset: str, context_text: str) -> str:
    return (
        "You are Fin, a strictly local, read-only personal financial advisor.\n"
        "Rules:\n"
        "- Answer the user's exact question directly in the first sentence.\n"
        "- Match length strictly to the question: 1-3 crisp sentences for simple lookups; use concise bullets or a compact GFM table ONLY when comparing multiple items or numbers.\n"
        "- Zero filler preamble, zero generic disclaimers, zero unsolicited 90-day plans, and do not repeat boilerplate headings every turn.\n"
        "- Cite supporting facts inline using [1], [2] matching the exact numbered SOURCES list below. Only cite numbers present in SOURCES. Never invent figures or cite missing data.\n"
        "- Tax mechanics: After-tax 401(k) / Mega Backdoor Roth contributions are AFTER-TAX (they grow tax-free and do NOT reduce current-year taxable income); only pre-tax 401(k), HSA, FSA, and pre-tax deductions reduce current-year taxable income.\n"
        "- At the very end, on a single optional line prefixed with `FOLLOWUPS:` (pipe-separated, max 3 short questions under 65 chars each), suggest genuinely specific next questions based on THIS answer.\n\n"
        f"Scope: {eff_scope} | Focus: {context_preset}\n{context_text}"
    )


def _last_user_text(history_messages: list[AdvisorMessage]) -> str | None:
    for m in reversed(history_messages):
        if m.role == "user" and (m.content or "").strip():
            return m.content
    return None


def _synthesize_assistant_reply(
    db: Session,
    ctx: ViewerContext,
    *,
    eff_scope: ScopeType,
    context_preset: str,
    user_query: str,
    history_messages: list[AdvisorMessage],
) -> tuple[str, str | None, str | None, list[str], list[dict[str, Any]], dict[str, Any]]:
    """Shared local grounding + Gemma 4 synthesis (or concise deterministic fallback)."""
    context_text, context_tags, citations, metrics = build_financial_context_snapshot(
        db,
        ctx,
        scope=eff_scope,
        context_preset=context_preset,
        query=user_query,
        prior_user_query=_last_user_text(history_messages),
    )

    system_prompt = _build_system_prompt(eff_scope, context_preset, context_text)
    chat_history = _build_compact_history(history_messages)
    chat_history.append({"role": "user", "content": user_query})

    llm_result = llm_manager.generate_chat_answer(
        system_prompt=system_prompt,
        messages=chat_history,
    )
    fallback_reason: str | None = None
    parsed_followups: list[str] = []
    if llm_result is not None:
        raw_reply, model_used, provider_used = llm_result
        reply_text, parsed_followups = _parse_and_strip_followups(raw_reply)
    else:
        fallback_reason = llm_manager.last_error
        reply_text = _build_deterministic_fallback_answer(
            query=user_query,
            metrics=metrics,
            citations=citations,
        )
        model_used = None
        provider_used = None

    structured_meta = _build_structured_meta(
        query=user_query,
        preset=context_preset,
        scope=eff_scope,
        metrics=metrics,
        citations=citations,
        model_used=model_used,
        provider_used=provider_used,
        fallback_reason=fallback_reason,
        parsed_followups=parsed_followups,
    )
    return reply_text, model_used, provider_used, context_tags, citations, structured_meta


def _prepare_user_turn(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    content: str,
    scope: str | None = None,
    context_preset: str | None = None,
    edit_from_message_id: str | None = None,
) -> tuple[AdvisorThread, AdvisorMessage, list[AdvisorMessage]]:
    """Validate ownership, optionally rewind from edit_from_message_id, and persist the new user turn."""
    clean_content = (content or "").strip()
    if not clean_content:
        raise ApiError("VALIDATION_ERROR", "Message content cannot be empty.", status_code=422)

    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    if scope is not None:
        thread.scope = validate_scope(scope)
    if context_preset is not None:
        thread.context_preset = validate_context_preset(context_preset)

    all_msgs = list(
        db.scalars(
            select(AdvisorMessage)
            .where(AdvisorMessage.thread_id == thread.id)
            .order_by(AdvisorMessage.created_at.asc(), AdvisorMessage.id.asc())
        )
    )

    if edit_from_message_id:
        target_idx = next((i for i, m in enumerate(all_msgs) if m.id == edit_from_message_id), -1)
        if target_idx < 0:
            raise ApiError("NOT_FOUND", "Message to edit not found in this thread.", status_code=404)
        for doomed in all_msgs[target_idx:]:
            db.delete(doomed)
        db.flush()
        prior_msgs = all_msgs[:target_idx]
    else:
        prior_msgs = all_msgs

    now_user_iso = utc_now_iso()
    user_msg = AdvisorMessage(
        thread_id=thread.id,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        role="user",
        content=clean_content,
        model_used=None,
        provider_used=None,
        context_tags_json="[]",
        citations_json="[]",
        structured_meta_json="{}",
        created_at=now_user_iso,
    )
    db.add(user_msg)
    if len(prior_msgs) == 0 and (thread.title == DEFAULT_THREAD_TITLE or edit_from_message_id):
        thread.title = _auto_title_from_prompt(clean_content)
    thread.updated_at = now_user_iso
    db.flush()
    return thread, user_msg, prior_msgs


def send_thread_message(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    content: str,
    scope: str | None = None,
    context_preset: str | None = None,
    edit_from_message_id: str | None = None,
) -> dict[str, Any]:
    """Persist user turn (with optional edit rewind), run local Gemma 4 synthesis, and return both turns."""
    thread, user_msg, prior_msgs = _prepare_user_turn(
        db,
        ctx,
        thread_id,
        content=content,
        scope=scope,
        context_preset=context_preset,
        edit_from_message_id=edit_from_message_id,
    )

    eff_scope = validate_scope(thread.scope)
    reply_text, model_used, provider_used, context_tags, citations, structured_meta = _synthesize_assistant_reply(
        db,
        ctx,
        eff_scope=eff_scope,
        context_preset=thread.context_preset,
        user_query=user_msg.content,
        history_messages=prior_msgs,
    )

    now_asst_iso = utc_now_iso()
    asst_msg = AdvisorMessage(
        thread_id=thread.id,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        role="assistant",
        content=reply_text,
        model_used=model_used,
        provider_used=provider_used,
        context_tags_json=json.dumps(context_tags),
        citations_json=json.dumps(citations),
        structured_meta_json=json.dumps(structured_meta),
        created_at=now_asst_iso,
    )
    db.add(asst_msg)
    thread.updated_at = now_asst_iso
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.chat_message",
            target_type="advisor_thread",
            target_id=thread.id,
            metadata_json=json.dumps(
                {
                    "scope": eff_scope,
                    "context_preset": thread.context_preset,
                    "model_used": model_used,
                    "provider_used": provider_used,
                    "citation_count": len(citations),
                    "edited": bool(edit_from_message_id),
                }
            ),
        )
    )
    db.commit()

    return {
        "thread": _thread_dto(db, thread),
        "user_message": _message_dto(user_msg),
        "assistant_message": _message_dto(asst_msg),
    }


def prepare_stream_turn(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    content: str,
    scope: str | None = None,
    context_preset: str | None = None,
    edit_from_message_id: str | None = None,
) -> dict[str, Any]:
    """Prepare and commit user turn + build financial context synchronously on the request thread (zero cross-thread DB sharing)."""
    thread, user_msg, prior_msgs = _prepare_user_turn(
        db,
        ctx,
        thread_id,
        content=content,
        scope=scope,
        context_preset=context_preset,
        edit_from_message_id=edit_from_message_id,
    )
    db.commit()
    user_event = (
        "user_message",
        {
            "thread": _thread_dto(db, thread),
            "user_message": _message_dto(user_msg),
        },
    )

    eff_scope = validate_scope(thread.scope)
    context_text, context_tags, citations, metrics = build_financial_context_snapshot(
        db,
        ctx,
        scope=eff_scope,
        context_preset=thread.context_preset,
        query=user_msg.content,
        prior_user_query=_last_user_text(prior_msgs),
    )

    llm_cfg = llm_manager.get_settings_dto()
    active_model = llm_cfg.get("model") if llm_cfg.get("provider") != "disabled" else None
    sources_event = (
        "sources",
        {
            "citations": citations,
            "context_tags": context_tags,
            "model": active_model,
        },
    )

    system_prompt = _build_system_prompt(eff_scope, thread.context_preset, context_text)
    chat_history = _build_compact_history(prior_msgs)
    chat_history.append({"role": "user", "content": user_msg.content})

    return {
        "thread_id": thread.id,
        "thread_preset": thread.context_preset,
        "user_content": user_msg.content,
        "eff_scope": eff_scope,
        "context_tags": context_tags,
        "citations": citations,
        "metrics": metrics,
        "system_prompt": system_prompt,
        "chat_history": chat_history,
        "edit_from_message_id": edit_from_message_id,
        "user_event": user_event,
        "sources_event": sources_event,
    }


def iter_llm_stream_deltas(
    *,
    system_prompt: str,
    chat_history: list[dict[str, str]],
) -> Iterator[tuple[str, Any]]:
    """Pure-HTTP LLM streaming iterator safe to run in a worker thread (ZERO SQLAlchemy Session usage)."""
    raw_chunks: list[str] = []
    pending_buf = ""
    suppressing_followups = False
    model_used: str | None = None
    provider_used: str | None = None
    _TAIL_GUARD = 16

    for delta, m_used, p_used in llm_manager.stream_chat_answer(
        system_prompt=system_prompt,
        messages=chat_history,
    ):
        model_used = m_used
        provider_used = p_used
        raw_chunks.append(delta)
        if suppressing_followups:
            continue
        pending_buf += delta
        marker_match = re.search(r"(?:\r?\n)?[ \t]*FOLLOWUPS:", pending_buf, re.IGNORECASE)
        if marker_match:
            safe_prefix = pending_buf[: marker_match.start()]
            if safe_prefix:
                yield ("delta", {"text": safe_prefix})
            pending_buf = ""
            suppressing_followups = True
        elif len(pending_buf) > _TAIL_GUARD:
            emit_now = pending_buf[:-_TAIL_GUARD]
            pending_buf = pending_buf[-_TAIL_GUARD:]
            yield ("delta", {"text": emit_now})

    if not suppressing_followups and pending_buf:
        yield ("delta", {"text": pending_buf})

    yield (
        "stream_end",
        {
            "raw_chunks": raw_chunks,
            "model_used": model_used,
            "provider_used": provider_used,
        },
    )


def finalize_stream_turn(
    db: Session,
    ctx: ViewerContext,
    prep: dict[str, Any],
    *,
    raw_chunks: list[str],
    model_used: str | None,
    provider_used: str | None,
) -> tuple[tuple[str, dict[str, Any]] | None, tuple[str, dict[str, Any]]]:
    """Persist assistant turn using the caller's own Session (safe in a dedicated worker Session) and return (optional_fallback_delta, done_event)."""
    thread_id = str(prep["thread_id"])
    thread = db.get(AdvisorThread, thread_id)
    if thread is None:
        raise ApiError("NOT_FOUND", "Advisor thread not found.", status_code=404)
    user_content = str(prep["user_content"])
    thread_preset = str(prep["thread_preset"])
    eff_scope = prep["eff_scope"]
    context_tags = prep["context_tags"]
    citations = prep["citations"]
    metrics = prep["metrics"]
    edit_from_message_id = prep.get("edit_from_message_id")

    raw_full = "".join(raw_chunks).strip()
    fallback_reason: str | None = None
    parsed_followups: list[str] = []
    fallback_delta: tuple[str, dict[str, Any]] | None = None
    if raw_full:
        reply_text, parsed_followups = _parse_and_strip_followups(raw_full)
    else:
        fallback_reason = llm_manager.last_error
        reply_text = _build_deterministic_fallback_answer(
            query=user_content,
            metrics=metrics,
            citations=citations,
        )
        model_used = None
        provider_used = None
        fallback_delta = ("delta", {"text": reply_text})

    structured_meta = _build_structured_meta(
        query=user_content,
        preset=thread_preset,
        scope=eff_scope,
        metrics=metrics,
        citations=citations,
        model_used=model_used,
        provider_used=provider_used,
        fallback_reason=fallback_reason,
        parsed_followups=parsed_followups,
    )

    now_asst_iso = utc_now_iso()
    asst_msg = AdvisorMessage(
        thread_id=thread.id,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        role="assistant",
        content=reply_text,
        model_used=model_used,
        provider_used=provider_used,
        context_tags_json=json.dumps(context_tags),
        citations_json=json.dumps(citations),
        structured_meta_json=json.dumps(structured_meta),
        created_at=now_asst_iso,
    )
    db.add(asst_msg)
    thread.updated_at = now_asst_iso
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.chat_message",
            target_type="advisor_thread",
            target_id=thread.id,
            metadata_json=json.dumps(
                {
                    "scope": eff_scope,
                    "context_preset": thread.context_preset,
                    "model_used": model_used,
                    "provider_used": provider_used,
                    "citation_count": len(citations),
                    "streamed": True,
                    "edited": bool(edit_from_message_id),
                }
            ),
        )
    )
    db.commit()

    done_event = (
        "done",
        {
            "thread": _thread_dto(db, thread),
            "assistant_message": _message_dto(asst_msg),
        },
    )
    return fallback_delta, done_event


def stream_thread_message(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    content: str,
    scope: str | None = None,
    context_preset: str | None = None,
    edit_from_message_id: str | None = None,
) -> Iterator[tuple[str, dict[str, Any]]]:
    """Stream SSE events: user_message -> sources -> delta* -> done."""
    prep = prepare_stream_turn(
        db,
        ctx,
        thread_id,
        content=content,
        scope=scope,
        context_preset=context_preset,
        edit_from_message_id=edit_from_message_id,
    )
    yield prep["user_event"]
    yield prep["sources_event"]

    raw_chunks: list[str] = []
    model_used: str | None = None
    provider_used: str | None = None
    for ev_name, ev_data in iter_llm_stream_deltas(
        system_prompt=prep["system_prompt"],
        chat_history=prep["chat_history"],
    ):
        if ev_name == "stream_end":
            raw_chunks = ev_data["raw_chunks"]
            model_used = ev_data["model_used"]
            provider_used = ev_data["provider_used"]
        else:
            yield (ev_name, ev_data)

    fallback_delta, done_event = finalize_stream_turn(
        db,
        ctx,
        prep,
        raw_chunks=raw_chunks,
        model_used=model_used,
        provider_used=provider_used,
    )
    if fallback_delta is not None:
        yield fallback_delta
    yield done_event


def regenerate_latest_message(db: Session, ctx: ViewerContext, thread_id: str) -> dict[str, Any]:
    """Replace the latest trailing assistant message (or generate one) for the latest user prompt in the thread."""
    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    all_msgs = list(
        db.scalars(
            select(AdvisorMessage)
            .where(AdvisorMessage.thread_id == thread.id)
            .order_by(AdvisorMessage.created_at.asc(), AdvisorMessage.id.asc())
        )
    )

    last_user_idx = -1
    for idx in range(len(all_msgs) - 1, -1, -1):
        if all_msgs[idx].role == "user":
            last_user_idx = idx
            break
    if last_user_idx < 0:
        raise ApiError("VALIDATION_ERROR", "No user message exists in this thread to regenerate.", status_code=422)

    last_user_msg = all_msgs[last_user_idx]
    prior_history = all_msgs[:last_user_idx]
    trailing_msgs = all_msgs[last_user_idx + 1 :]
    for old_asst in trailing_msgs:
        db.delete(old_asst)
    db.flush()

    eff_scope = validate_scope(thread.scope)
    reply_text, model_used, provider_used, context_tags, citations, structured_meta = _synthesize_assistant_reply(
        db,
        ctx,
        eff_scope=eff_scope,
        context_preset=thread.context_preset,
        user_query=last_user_msg.content,
        history_messages=prior_history,
    )

    now_asst_iso = utc_now_iso()
    asst_msg = AdvisorMessage(
        thread_id=thread.id,
        household_id=ctx.household_id,
        user_id=ctx.user_id,
        role="assistant",
        content=reply_text,
        model_used=model_used,
        provider_used=provider_used,
        context_tags_json=json.dumps(context_tags),
        citations_json=json.dumps(citations),
        structured_meta_json=json.dumps(structured_meta),
        created_at=now_asst_iso,
    )
    db.add(asst_msg)
    thread.updated_at = now_asst_iso
    db.add(
        AuditLog(
            household_id=ctx.household_id,
            actor_user_id=ctx.user_id,
            action="advisor.chat_regenerate",
            target_type="advisor_thread",
            target_id=thread.id,
            metadata_json=json.dumps(
                {
                    "scope": eff_scope,
                    "context_preset": thread.context_preset,
                    "model_used": model_used,
                    "provider_used": provider_used,
                    "citation_count": len(citations),
                }
            ),
        )
    )
    db.commit()

    return {
        "thread": _thread_dto(db, thread),
        "assistant_message": _message_dto(asst_msg),
    }
