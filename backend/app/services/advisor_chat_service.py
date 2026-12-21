"""Strictly local-only, read-only Multi-Turn Advisor Chat Service grounded in encrypted SQLCipher data (v3.9.0)."""

from __future__ import annotations

import json
import re
from datetime import date
from typing import Any

from sqlalchemy import and_, desc, func, select
from sqlalchemy.orm import Session

from app.db.models import AdvisorMessage, AdvisorThread, AuditLog, utc_now_iso
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt, validate_scope
from app.errors import ApiError
from app.services.advisor_service import generate_recommendations
from app.services.analytics.cashflow_sankey import compute_cashflow_summary
from app.services.llm_provider import llm_manager
from app.services.portfolio_math import compute_net_worth_summary, compute_portfolio
from app.services.rag_documents import _scoped_documents_stmt, search_documents
from app.services.tax_service import compute_tax_estimate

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


def build_financial_context_snapshot(
    db: Session,
    ctx: ViewerContext,
    *,
    scope: ScopeType,
    context_preset: str,
    query: str,
) -> tuple[str, list[str], list[dict[str, Any]], dict[str, Any]]:
    """Assemble read-only local financial context respecting ViewerContext, scope, and preset."""
    sections: list[str] = []
    tags: list[str] = []
    metrics: dict[str, Any] = {}
    preset = context_preset or "all"

    include_nw = preset in ("all", "portfolio", "retirement", "cashflow")
    include_portfolio = preset in ("all", "portfolio", "retirement")
    include_cashflow = preset in ("all", "cashflow", "retirement")
    include_tax = preset in ("all", "tax")
    include_advisor = preset in ("all", "portfolio", "tax", "cashflow", "retirement")
    include_docs = True

    if include_nw:
        try:
            nw = compute_net_worth_summary(db, ctx, scope)
            accs = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
            metrics["net_worth"] = nw
            metrics["account_count"] = len(accs)
            acc_lines = [
                f"  - {a.name} ({a.account_class}/{a.account_subtype}, {'liability' if a.is_liability else 'asset'}): {_fmt_usd(a.current_balance_minor)}"
                for a in sorted(accs, key=lambda x: abs(int(x.current_balance_minor or 0)), reverse=True)[:10]
            ]
            sections.append(
                f"NET WORTH ({scope}): Net Worth {_fmt_usd(nw.get('net_worth_minor'))} | "
                f"Assets {_fmt_usd(nw.get('total_assets_minor'))} | Liabilities {_fmt_usd(nw.get('total_liabilities_minor'))} | "
                f"Active Accounts: {len(accs)}\n" + ("\n".join(acc_lines) if acc_lines else "  (No accounts yet)")
            )
            tags.append("Net Worth")
        except Exception:
            pass

    if include_portfolio:
        try:
            p_sum, holdings = compute_portfolio(db, ctx, scope)
            metrics["portfolio"] = p_sum
            top_holdings = sorted(holdings, key=lambda h: int(h.get("market_value_minor") or 0), reverse=True)[:8]
            h_lines = [
                f"  - {h.get('symbol')} ({h.get('asset_class')}): {_fmt_usd(h.get('market_value_minor'))}"
                for h in top_holdings
            ]
            sections.append(
                f"PORTFOLIO ({scope}): Total Market Value {_fmt_usd(p_sum.get('total_value_minor') or p_sum.get('total_market_value_minor'))} | "
                f"Holdings: {len(holdings)}\n" + ("\n".join(h_lines) if h_lines else "  (No holdings yet)")
            )
            tags.append("Portfolio")
        except Exception:
            pass

    if include_cashflow:
        try:
            month_str = date.today().strftime("%Y-%m")
            cf = compute_cashflow_summary(db, ctx, scope, month_str)
            metrics["cashflow"] = cf
            sr_pct = round(int(cf.get("savings_rate_bps") or 0) / 100.0, 1)
            sections.append(
                f"CASHFLOW ({month_str}, {cf.get('data_source', 'auto')}): "
                f"Income {_fmt_usd(cf.get('income_minor'))} | Expenses {_fmt_usd(cf.get('expense_minor'))} | "
                f"Net Cashflow {_fmt_usd(cf.get('net_cashflow_minor'))} | Savings Rate {sr_pct}%"
            )
            tags.append("Cashflow")
        except Exception:
            pass

    if include_tax:
        try:
            tax_year = date.today().year
            tx = compute_tax_estimate(db, ctx, scope, tax_year=tax_year)
            metrics["tax"] = tx
            sections.append(
                f"TAX ESTIMATE ({tax_year}, {tx.get('filing_status', 'mfj')}, {tx.get('state_code', 'CA')}): "
                f"Est. Gross Income {_fmt_usd(tx.get('gross_income_minor') or tx.get('wages_minor'))} | "
                f"Total Tax {_fmt_usd(tx.get('total_tax_minor'))} | "
                f"Withheld {_fmt_usd(tx.get('total_withheld_minor'))} | "
                f"Balance Due/Refund {_fmt_usd(tx.get('net_balance_due_minor'))}"
            )
            tags.append("Taxes")
        except Exception:
            pass

    if include_advisor:
        try:
            adv = generate_recommendations(db, ctx, scope)
            metrics["advisor"] = adv
            recs = (adv.get("recommendations") or [])[:5]
            rec_lines = [f"  - [{r.get('pillar')}/{r.get('severity')}] {r.get('title')}: {r.get('summary')}" for r in recs]
            sections.append(
                f"4-PILLAR INSIGHTS: Overall Health Score {adv.get('health_score', 'N/A')}/100\n"
                + ("\n".join(rec_lines) if rec_lines else "  (No active alerts)")
            )
            tags.append("4-Pillar Insights")
        except Exception:
            pass

    citations: list[dict[str, Any]] = []
    if include_docs:
        try:
            citations = search_documents(db, ctx, query=query, scope=scope, top_k=5)
            if citations:
                c_lines = [
                    f"  - [{c.get('citation_label') or c.get('title')}] {c.get('snippet')}"
                    for c in citations
                ]
                sections.append("VAULT DOCUMENTS (BM25 matches):\n" + "\n".join(c_lines))
                tags.append("Vault Docs")
        except Exception:
            citations = []

    context_text = "\n\n".join(sections) if sections else "No financial records are currently populated in this vault."
    return context_text, tags, citations, metrics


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
                "detail": f"{tx.get('tax_year', date.today().year)} {str(tx.get('filing_status') or 'mfj').upper()} / {tx.get('state_code', 'CA')} — Total tax {_fmt_usd(tx.get('total_tax_minor'))}",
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

    # Build actionable next steps (mix of create_task, navigate, and prompt)
    suggested_actions: list[dict[str, str]] = []
    top_recs = (adv.get("recommendations") or []) if adv else []
    if top_recs:
        first_rec = top_recs[0]
        rec_title = str(first_rec.get("title") or "Review top advisor priority")[:120]
        rec_pillar = str(first_rec.get("pillar") or "general")[:32]
        suggested_actions.append(
            {
                "id": "action-task-top-rec",
                "label": f"Add to Checklist: {rec_title[:42]}",
                "kind": "create_task",
                "task_title": rec_title,
                "task_category": rec_pillar,
            }
        )
    else:
        preset_tasks = {
            "portfolio": ("Review portfolio allocation & concentration", "portfolio"),
            "tax": ("Verify quarterly tax withholding & safe harbor", "tax"),
            "cashflow": ("Audit recurring expenses & savings target", "cashflow"),
            "retirement": ("Review retirement contribution limits", "retirement"),
            "documents": ("Upload latest statements to Document Vault", "documents"),
            "all": ("Run monthly net worth & cashflow review", "general"),
        }
        t_title, t_cat = preset_tasks.get(preset, preset_tasks["all"])
        suggested_actions.append(
            {
                "id": f"action-task-{preset}",
                "label": f"Add to Checklist: {t_title[:42]}",
                "kind": "create_task",
                "task_title": t_title,
                "task_category": t_cat,
            }
        )

    nav_map = {
        "portfolio": ("Open Portfolio Analytics", "/portfolio"),
        "tax": ("Open Tax Center", "/tax"),
        "cashflow": ("Open Cashflow & Budget", "/cashflow"),
        "retirement": ("Open Forecast & Retirement", "/forecast"),
        "documents": ("Open Document Vault", "/documents"),
        "all": ("Open Accounts Overview", "/accounts"),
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
    suggested_actions.append(
        {
            "id": "action-nav-checklist",
            "label": "View Checklist",
            "kind": "navigate",
            "route": "/checklist",
        }
    )
    suggested_actions.append(
        {
            "id": f"action-prompt-{preset}",
            "label": "Build a 90-day action plan",
            "kind": "prompt",
            "prompt": f"Based on our discussion of '{query[:80]}', create a prioritized 90-day action plan with concrete dollar targets.",
        }
    )

    follow_up_bank: dict[str, list[str]] = {
        "portfolio": [
            "Which holdings create the highest concentration risk right now?",
            "How should I rebalance between equities, bonds, and cash?",
            "What tax-loss harvesting or asset-location moves make sense?",
        ],
        "tax": [
            "Am I on track to meet federal and state safe-harbor withholding?",
            "How much can I still contribute to 401(k), HSA, or IRA accounts?",
            "Compare my effective vs. marginal tax brackets in a table.",
        ],
        "cashflow": [
            "Which expense categories grew the most compared to my plan?",
            "How much extra monthly surplus would raise my savings rate by 5%?",
            "Summarize my recurring bills and potential savings.",
        ],
        "retirement": [
            "How does raising my monthly savings by $1,000 shift my retirement date?",
            "Compare conservative vs. base-case net worth trajectories.",
            "Are my retirement accounts on track for annual IRS limits?",
        ],
        "documents": [
            "What tax or cashflow directives are noted in my uploaded documents?",
            "Are any key statements or tax forms missing from my vault?",
            "Cross-check my uploaded paystub figures against my tax estimate.",
        ],
        "all": [
            "What are the top 3 highest-impact financial moves I should make next?",
            "Compare my liquidity, investment allocation, and tax readiness in a table.",
            "Turn these findings into a step-by-step monthly checklist.",
        ],
    }
    follow_ups = list(follow_up_bank.get(preset, follow_up_bank["all"]))

    return {
        "key_metrics": key_metrics,
        "suggested_actions": suggested_actions,
        "follow_ups": follow_ups,
        "grounding_steps": grounding_steps,
    }


def _build_deterministic_fallback_answer(
    *,
    query: str,
    metrics: dict[str, Any],
    citations: list[dict[str, Any]],
) -> str:
    """Build a concise, Markdown-formatted local summary when Ollama / Local AI is offline or disabled."""
    lines: list[str] = [
        "### Local Financial Snapshot",
        "",
        "Local AI synthesis is currently unavailable or disabled, so here is a deterministic summary grounded in your encrypted local vault:",
        "",
    ]
    rows: list[tuple[str, str]] = []
    nw = metrics.get("net_worth")
    if isinstance(nw, dict):
        rows.append(
            (
                "Net Worth",
                f"**{_fmt_usd(nw.get('net_worth_minor'))}** (Assets {_fmt_usd(nw.get('total_assets_minor'))}, Liabilities {_fmt_usd(nw.get('total_liabilities_minor'))})",
            )
        )
    cf = metrics.get("cashflow")
    if isinstance(cf, dict):
        sr_pct = round(int(cf.get("savings_rate_bps") or 0) / 100.0, 1)
        rows.append(
            (
                "Monthly Cashflow",
                f"Income **{_fmt_usd(cf.get('income_minor'))}**, Expenses **{_fmt_usd(cf.get('expense_minor'))}**, Net **{_fmt_usd(cf.get('net_cashflow_minor'))}** (**{sr_pct}%** savings rate)",
            )
        )
    tx = metrics.get("tax")
    if isinstance(tx, dict):
        rows.append(
            (
                f"Taxes ({tx.get('tax_year', date.today().year)})",
                f"Est. Tax **{_fmt_usd(tx.get('total_tax_minor'))}**, Withheld **{_fmt_usd(tx.get('total_withheld_minor'))}**",
            )
        )
    if rows:
        lines.append("| Metric | Local Vault Value |")
        lines.append("| --- | --- |")
        for k, v in rows:
            lines.append(f"| {k} | {v} |")
        lines.append("")

    adv = metrics.get("advisor")
    if isinstance(adv, dict):
        recs = (adv.get("recommendations") or [])[:3]
        if recs:
            lines.append(f"### Top Priorities (Health Score **{adv.get('health_score', 'N/A')}/100**)")
            for r in recs:
                if r.get("title"):
                    lines.append(f"- **{r.get('title')}** — {r.get('summary') or ''}")
            lines.append("")
    if citations:
        top_c = citations[0]
        lines.append(
            f"- **Matching Vault Document:** \"{top_c.get('title')}\" — {str(top_c.get('snippet') or '')[:200]}"
        )
    lines.append(
        "> To enable conversational Gemma 4 responses locally, verify Ollama is running (`ollama serve`) in **Settings → Local AI**."
    )
    return "\n".join(lines)


def _synthesize_assistant_reply(
    db: Session,
    ctx: ViewerContext,
    *,
    eff_scope: ScopeType,
    context_preset: str,
    user_query: str,
    history_messages: list[AdvisorMessage],
) -> tuple[str, str | None, str | None, list[str], list[dict[str, Any]], dict[str, Any]]:
    """Shared local grounding + Gemma 4 synthesis (or rich deterministic fallback)."""
    context_text, context_tags, citations, metrics = build_financial_context_snapshot(
        db,
        ctx,
        scope=eff_scope,
        context_preset=context_preset,
        query=user_query,
    )

    system_prompt = (
        "You are Fin, a strictly local, read-only personal wealth and financial advisor running on the user's own machine. "
        "Ground your response strictly in the encrypted local financial snapshot and vault excerpts provided below. "
        "Format your response using clean Markdown:\n"
        "- Use concise `###` section headings.\n"
        "- Use concise bullet points and **bold** key dollar figures and percentages.\n"
        "- Include a clean GitHub-Flavored Markdown comparison table (`| Col | Col |`) whenever comparing accounts, scenarios, allocations, or tax numbers.\n"
        "- End with concrete, prioritized next steps grounded in the user's numbers.\n"
        "Never fabricate account balances or tax figures; state clearly if a metric is missing.\n\n"
        f"=== LOCAL FINANCIAL CONTEXT ({eff_scope} / {context_preset}) ===\n{context_text}"
    )

    chat_history: list[dict[str, str]] = [
        {"role": m.role, "content": m.content}
        for m in history_messages[-10:]
    ]
    chat_history.append({"role": "user", "content": user_query})

    llm_result = llm_manager.generate_chat_answer(
        system_prompt=system_prompt,
        messages=chat_history,
    )
    fallback_reason: str | None = None
    if llm_result is not None:
        reply_text, model_used, provider_used = llm_result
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
    )
    return reply_text, model_used, provider_used, context_tags, citations, structured_meta


def send_thread_message(
    db: Session,
    ctx: ViewerContext,
    thread_id: str,
    *,
    content: str,
    scope: str | None = None,
    context_preset: str | None = None,
) -> dict[str, Any]:
    """Persist user turn, run local Gemma 4 synthesis (or deterministic fallback), and return both turns."""
    clean_content = (content or "").strip()
    if not clean_content:
        raise ApiError("VALIDATION_ERROR", "Message content cannot be empty.", status_code=422)

    thread = _get_owned_thread_or_404(db, ctx, thread_id)
    if scope is not None:
        thread.scope = validate_scope(scope)
    if context_preset is not None:
        thread.context_preset = validate_context_preset(context_preset)

    prior_msgs = list(
        db.scalars(
            select(AdvisorMessage)
            .where(AdvisorMessage.thread_id == thread.id)
            .order_by(AdvisorMessage.created_at.asc(), AdvisorMessage.id.asc())
        )
    )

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
    if thread.title == DEFAULT_THREAD_TITLE and len(prior_msgs) == 0:
        thread.title = _auto_title_from_prompt(clean_content)
    db.flush()

    eff_scope = validate_scope(thread.scope)
    reply_text, model_used, provider_used, context_tags, citations, structured_meta = _synthesize_assistant_reply(
        db,
        ctx,
        eff_scope=eff_scope,
        context_preset=thread.context_preset,
        user_query=clean_content,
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
