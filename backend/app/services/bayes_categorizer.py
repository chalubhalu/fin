"""Pure-Python Laplace-smoothed Multinomial Naive Bayes local auto-categorizer (v3.2.0)."""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import Category, Transaction
from app.db.repository import ScopeType, ViewerContext, scoped_accounts_stmt

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")


def _amount_bucket(amount_minor: int) -> str:
    abs_amt = abs(int(amount_minor or 0))
    if abs_amt < 1_500:
        return "amt:micro"
    if abs_amt < 7_500:
        return "amt:small"
    if abs_amt < 30_000:
        return "amt:medium"
    if abs_amt < 150_000:
        return "amt:large"
    return "amt:xl"


def _extract_tx_tokens(tx: Transaction) -> list[str]:
    text = f"{tx.merchant_normalized or ''} {tx.merchant_raw or ''} {tx.description_raw or ''}".lower()
    words = _TOKEN_RE.findall(text)
    sign_tok = "sign:inflow" if tx.amount_minor > 0 else "sign:outflow"
    amt_tok = _amount_bucket(tx.amount_minor)
    return words + [sign_tok, amt_tok]


def suggest_categories_for_uncategorized(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    *,
    limit: int = 100,
    min_confidence_bps: int = 6500,
) -> list[dict[str, Any]]:
    """Train Laplace-smoothed Multinomial Naive Bayes on visible categorized txs and suggest categories."""
    accounts = list(db.scalars(scoped_accounts_stmt(ctx, scope)))
    acc_ids = [a.id for a in accounts]
    if not acc_ids:
        return []

    cats = {
        c.id: c
        for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))
    }
    if not cats:
        return []

    all_txs = list(
        db.scalars(
            select(Transaction)
            .where(
                and_(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_quarantined.is_(False),
                )
            )
            .order_by(Transaction.posted_date.desc(), Transaction.created_at.desc())
        )
    )

    train_txs = [tx for tx in all_txs if tx.category_id and tx.category_id in cats]
    uncat_txs = [tx for tx in all_txs if tx.category_id is None and not tx.is_internal_transfer]
    if not train_txs or not uncat_txs:
        return []

    class_weight: Counter[str] = Counter()
    token_counts: dict[str, Counter[str]] = defaultdict(Counter)
    class_total_tokens: Counter[str] = Counter()
    vocab: set[str] = set()

    for tx in train_txs:
        cid = str(tx.category_id)
        w = 2 if tx.is_reviewed else 1
        toks = _extract_tx_tokens(tx)
        class_weight[cid] += w
        for tok in toks:
            token_counts[cid][tok] += w
            class_total_tokens[cid] += w
            vocab.add(tok)

    total_weight = sum(class_weight.values())
    vocab_size = max(1, len(vocab))
    classes = list(class_weight.keys())

    suggestions: list[dict[str, Any]] = []
    for tx in uncat_txs:
        toks = _extract_tx_tokens(tx)
        if not toks:
            continue
        log_probs: dict[str, float] = {}
        for cid in classes:
            lp = math.log(class_weight[cid] / total_weight)
            denom = class_total_tokens[cid] + vocab_size
            c_counts = token_counts[cid]
            for tok in toks:
                lp += math.log((c_counts.get(tok, 0) + 1.0) / denom)
            log_probs[cid] = lp

        max_lp = max(log_probs.values())
        exp_probs = {cid: math.exp(lp - max_lp) for cid, lp in log_probs.items()}
        norm = sum(exp_probs.values()) or 1.0
        best_cid = max(exp_probs, key=lambda c: exp_probs[c])
        conf_bps = int(round((exp_probs[best_cid] / norm) * 10_000))
        if conf_bps < min_confidence_bps:
            continue

        matched_tokens = sorted({t for t in toks if not t.startswith(("sign:", "amt:")) and token_counts[best_cid].get(t, 0) > 0})[:6]
        suggestions.append(
            {
                "transaction_id": tx.id,
                "suggested_category_id": best_cid,
                "suggested_category_name": cats[best_cid].name,
                "confidence_bps": conf_bps,
                "matched_tokens": matched_tokens,
            }
        )
        if len(suggestions) >= limit:
            break

    return suggestions


def auto_categorize_transactions(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
    *,
    min_confidence_bps: int = 7500,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Run local Naive Bayes auto-categorizer and optionally apply high-confidence categories."""
    suggestions = suggest_categories_for_uncategorized(
        db,
        ctx,
        scope,
        limit=500,
        min_confidence_bps=min_confidence_bps,
    )
    updated = 0
    if not dry_run and suggestions:
        tx_map = {
            tx.id: tx
            for tx in db.scalars(
                select(Transaction).where(Transaction.id.in_([s["transaction_id"] for s in suggestions]))
            )
        }
        for s in suggestions:
            tx = tx_map.get(s["transaction_id"])
            if tx is not None and tx.category_id is None:
                tx.category_id = s["suggested_category_id"]
                updated += 1
        if updated > 0:
            db.commit()

    return {
        "dry_run": dry_run,
        "suggested_count": len(suggestions),
        "updated_count": updated,
        "suggestions": suggestions,
    }
