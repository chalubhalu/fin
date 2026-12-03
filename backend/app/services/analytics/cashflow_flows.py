"""Bank account flow graph and double-entry ledger network builders."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_EVEN

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Category,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
    scoped_accounts_stmt,
)
from app.services.analytics.shared import (
    _classify_portfolio_account_type,
    _is_equity_trade_text,
    _is_own_account_inflow_transfer,
    _is_rsu_vest_text,
    attribute_minor,
)

from app.services.analytics.cashflow_plan import (
    _af_expense_macro_bucket,
    _af_income_bucket_label,
    _has_explicit_expense_category,
    _is_external_transfer_payment_text,
    _slugify_flow_key,
)

def compute_account_flow_graph(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    start: date,
    end: date,
) -> tuple[list[dict], list[dict]]:
    """Build an end-to-end directed acyclic account-to-account money flow graph for [start, end)."""
    from app.services.cashflow_service import infer_monthly_investment_flows, match_investment_account_from_tx

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    if not accounts:
        return [], []

    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    dep_accounts = [a for a in accounts if a.account_class == "depository" and not a.is_liability]
    inv_accounts = [
        a
        for a in accounts
        if not a.is_liability
        and (
            a.account_class in ("investment", "retirement")
            or _classify_portfolio_account_type(a) in ("hsa", "education")
        )
    ]
    non_inv_accounts = [a for a in accounts if a not in inv_accounts]

    txs = list(
        db.scalars(
            select(Transaction).where(
                and_(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.posted_date >= start,
                    Transaction.posted_date < end,
                    Transaction.status.notin_(("removed", "split_parent")),
                    Transaction.is_quarantined.is_(False),
                )
            )
        )
    )
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    tx_by_id: dict[str, Transaction] = {t.id: t for t in txs}
    missing_pair_ids = [t.transfer_pair_tx_id for t in txs if t.transfer_pair_tx_id and t.transfer_pair_tx_id not in tx_by_id]
    if missing_pair_ids:
        for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(missing_pair_ids))):
            tx_by_id[p_tx.id] = p_tx

    edge_weights: dict[tuple[str, str], int] = defaultdict(int)
    edge_txs: dict[tuple[str, str], list[str]] = defaultdict(list)
    edge_flow_types: dict[tuple[str, str], str] = {}
    node_meta: dict[str, dict] = {}

    def _acc_tier(acc: Account) -> int:
        if acc in inv_accounts:
            return 3
        if acc.is_liability or acc.account_class == "credit":
            return 2
        sub = (acc.account_subtype or "").lower()
        if sub in ("savings", "money_market", "hysa", "cd", "high_yield_savings", "cash"):
            return 2
        return 1

    def _ensure_acc_node(acc: Account) -> str:
        nid = f"af-acc-{acc.id}"
        if nid not in node_meta:
            tier = _acc_tier(acc)
            color = "#8B5CF6" if tier == 3 else ("#F97316" if (acc.is_liability or acc.account_class == "credit") else ("#0EA5E9" if tier == 2 else "#2563EB"))
            node_meta[nid] = {
                "label": acc.name,
                "level": tier,
                "kind": "account",
                "color": color,
                "account_id": acc.id,
            }
        return nid

    def _ensure_src_node(nid: str, label: str, color: str = "#10B981") -> str:
        if nid not in node_meta:
            node_meta[nid] = {
                "label": label,
                "level": 0,
                "kind": "source",
                "color": color,
                "account_id": None,
            }
        return nid

    def _ensure_exp_node(macro_label: str) -> str:
        nid = f"af-exp-{_slugify_flow_key(macro_label)}"
        if nid not in node_meta:
            node_meta[nid] = {
                "label": macro_label,
                "level": 4,
                "kind": "category",
                "color": "#FB7185",
                "account_id": None,
            }
        return nid

    def _ensure_ext_pay_node() -> str:
        nid = "af-ext-payments"
        if nid not in node_meta:
            node_meta[nid] = {
                "label": "External Payments",
                "level": 4,
                "kind": "external_payment",
                "color": "#EA580C",
                "account_id": None,
            }
        return nid

    def _add_edge(src_id: str, dst_id: str, amount: int, tx_id: str | None = None, flow_type: str = "external_payment") -> None:
        if amount <= 0 or src_id == dst_id:
            return
        edge_weights[(src_id, dst_id)] += amount
        if (src_id, dst_id) not in edge_flow_types:
            edge_flow_types[(src_id, dst_id)] = flow_type
        if tx_id and len(edge_txs[(src_id, dst_id)]) < 200:
            edge_txs[(src_id, dst_id)].append(tx_id)

    # 1. Paired Account -> Account Transfers (tx.transfer_pair_tx_id)
    handled_tx_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()
    for tx in txs:
        if not tx.transfer_pair_tx_id:
            continue
        pair = tx_by_id.get(tx.transfer_pair_tx_id)
        if pair is None or pair.account_id not in acc_map or pair.account_id == tx.account_id:
            continue
        pair_key = (min(tx.id, pair.id), max(tx.id, pair.id))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        if tx.amount_minor < 0 and pair.amount_minor > 0:
            out_tx, in_tx = tx, pair
        elif pair.amount_minor < 0 and tx.amount_minor > 0:
            out_tx, in_tx = pair, tx
        else:
            continue

        out_acc = acc_map[out_tx.account_id]
        in_acc = acc_map[in_tx.account_id]
        amt = abs(attribute_minor(out_tx.amount_minor, get_account_split_bps(db, out_acc, ctx.user_id, scope)))
        if amt > 0:
            src_nid = _ensure_acc_node(out_acc)
            dst_nid = _ensure_acc_node(in_acc)
            ftype = "investment" if in_acc in inv_accounts else "own_transfer"
            _add_edge(src_nid, dst_nid, amt, out_tx.id, flow_type=ftype)
            if in_tx.id in tx_by_id and len(edge_txs[(src_nid, dst_nid)]) < 200:
                edge_txs[(src_nid, dst_nid)].append(in_tx.id)
        handled_tx_ids.add(out_tx.id)
        handled_tx_ids.add(in_tx.id)

    # 2. Remaining transactions: external income, unpaired investment/depository transfers, outward spending
    plaid_inv_captured_acc_ids: set[str] = set()
    raw_spending_by_acc_macro: dict[tuple[str, str], int] = defaultdict(int)
    raw_spending_txs: dict[tuple[str, str], list[str]] = defaultdict(list)

    for tx in txs:
        if tx.id in handled_tx_ids:
            continue
        acc = acc_map[tx.account_id]
        amt = attribute_minor(tx.amount_minor, get_account_split_bps(db, acc, ctx.user_id, scope))
        if amt == 0:
            continue

        if amt > 0:
            desc_comb = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
            if acc in inv_accounts and _is_rsu_vest_text(desc_comb):
                plaid_inv_captured_acc_ids.add(acc.id)
                _add_edge(
                    _ensure_src_node("af-src-rsu-equity-vesting", "RSU / Equity Vesting", color="#8B5CF6"),
                    _ensure_acc_node(acc),
                    amt,
                    tx.id,
                    flow_type="income",
                )
            elif (tx.external_tx_id or "").startswith("plaid_inv:") and acc in inv_accounts:
                plaid_inv_captured_acc_ids.add(acc.id)
                _add_edge(
                    _ensure_src_node("af-src-contrib", "Direct Contributions"),
                    _ensure_acc_node(acc),
                    amt,
                    tx.id,
                    flow_type="investment",
                )
            elif not tx.is_internal_transfer and not acc.is_liability:
                cat = cats.get(tx.category_id) if tx.category_id else None
                if _is_own_account_inflow_transfer(tx, acc, accounts, cat):
                    continue
                ib = _af_income_bucket_label(tx, cat, acc=acc)
                src_col = "#8B5CF6" if ib == "RSU / Equity Vesting" else "#10B981"
                src_nid = _ensure_src_node(f"af-src-{_slugify_flow_key(ib)}", ib, color=src_col)
                _add_edge(src_nid, _ensure_acc_node(acc), amt, tx.id, flow_type="income")
            continue

        # amt < 0 (Outflow)
        abs_amt = abs(amt)
        if acc.account_class == "depository" and not acc.is_liability:
            matched_inv = match_investment_account_from_tx(tx, inv_accounts, dep_accounts)
            if matched_inv is not None and matched_inv.id != acc.id:
                plaid_inv_captured_acc_ids.add(matched_inv.id)
                _add_edge(_ensure_acc_node(acc), _ensure_acc_node(matched_inv), abs_amt, tx.id, flow_type="investment")
                continue

        # Unpaired depository/credit transfer by keyword
        desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
        if tx.is_internal_transfer or acc.account_class == "depository":
            matched_other: Account | None = None
            for other in non_inv_accounts:
                if other.id == acc.id:
                    continue
                other_name = (other.name or "").strip().lower()
                if len(other_name) >= 4 and other_name in desc_low:
                    matched_other = other
                    break
            if matched_other is not None:
                _add_edge(_ensure_acc_node(acc), _ensure_acc_node(matched_other), abs_amt, tx.id, flow_type="own_transfer")
                continue

        # Unmatched outflow: external payment (Zelle/Venmo/Wire/Transfer/etc.) or regular merchant spending
        if not tx.is_internal_transfer:
            cat = cats.get(tx.category_id) if tx.category_id else None
            if not _has_explicit_expense_category(cat) and _is_external_transfer_payment_text(tx):
                _add_edge(
                    _ensure_acc_node(acc),
                    _ensure_ext_pay_node(),
                    abs_amt,
                    tx.id,
                    flow_type="external_payment",
                )
            else:
                macro = _af_expense_macro_bucket(cat.name if cat else "Uncategorized")
                raw_spending_by_acc_macro[(acc.id, macro)] += abs_amt
                if len(raw_spending_txs[(acc.id, macro)]) < 200:
                    raw_spending_txs[(acc.id, macro)].append(tx.id)

    # Roll spending into top 4 macro buckets + Other Expenses, and roll <3% per-account hairlines into Other Expenses
    macro_totals: dict[str, int] = defaultdict(int)
    acc_spend_totals: dict[str, int] = defaultdict(int)
    for (acc_id, macro), w in raw_spending_by_acc_macro.items():
        macro_totals[macro] += w
        acc_spend_totals[acc_id] += w
    top_macros = {m for m, _ in sorted(macro_totals.items(), key=lambda kv: kv[1], reverse=True)[:4] if m != "Other Expenses"}
    for (acc_id, macro), w in raw_spending_by_acc_macro.items():
        acc_tot = acc_spend_totals[acc_id]
        is_minor_hairline = acc_tot > 0 and (w * 100 < acc_tot * 3)
        bucket_label = macro if (macro in top_macros and not is_minor_hairline) else "Other Expenses"
        src_nid = _ensure_acc_node(acc_map[acc_id])
        dst_nid = _ensure_exp_node(bucket_label)
        _add_edge(src_nid, dst_nid, w, flow_type="external_payment")
        for tid in raw_spending_txs[(acc_id, macro)]:
            if len(edge_txs[(src_nid, dst_nid)]) < 200:
                edge_txs[(src_nid, dst_nid)].append(tid)

    # 3. Paystub Direct Equity/Retirement -> Investment Account
    span_months = max(1, (end.year - start.year) * 12 + (end.month - start.month))
    for flow in infer_monthly_investment_flows(db, ctx, scope=scope, months=span_months):
        if "Paystub" not in flow["basis_label"]:
            continue
        tid = flow["target_account_id"]
        if tid in acc_map and tid not in plaid_inv_captured_acc_ids:
            p_amt = int(flow["monthly_amount_minor"]) * span_months
            if p_amt > 0:
                _add_edge(
                    _ensure_src_node("af-src-paystub", "Paystub Deductions & Equity"),
                    _ensure_acc_node(acc_map[tid]),
                    p_amt,
                    flow_type="investment",
                )

    # 4. Net opposite edges and enforce strict DAG for d3-sankey
    dag_edges: dict[tuple[str, str], int] = {}
    dag_txs: dict[tuple[str, str], list[str]] = {}
    dag_flow_types: dict[tuple[str, str], str] = {}
    seen_unordered: set[tuple[str, str]] = set()
    for u, v in list(edge_weights.keys()):
        if u == v:
            continue
        pair = (u, v) if u < v else (v, u)
        if pair in seen_unordered:
            continue
        seen_unordered.add(pair)
        w_uv = edge_weights.get((u, v), 0)
        w_vu = edge_weights.get((v, u), 0)
        if w_uv > w_vu:
            dag_edges[(u, v)] = w_uv - w_vu
            dag_txs[(u, v)] = list(dict.fromkeys(edge_txs.get((u, v), []) + edge_txs.get((v, u), [])))[:200]
            dag_flow_types[(u, v)] = edge_flow_types.get((u, v), "external_payment")
        elif w_vu > w_uv:
            dag_edges[(v, u)] = w_vu - w_uv
            dag_txs[(v, u)] = list(dict.fromkeys(edge_txs.get((v, u), []) + edge_txs.get((u, v), [])))[:200]
            dag_flow_types[(v, u)] = edge_flow_types.get((v, u), "external_payment")

    def _find_cycle_edge() -> tuple[str, str] | None:
        adj: dict[str, list[str]] = defaultdict(list)
        for s, d in dag_edges:
            adj[s].append(d)
        state: dict[str, int] = {}
        parent_edge: dict[str, tuple[str, str]] = {}

        def _dfs(node: str) -> list[tuple[str, str]] | None:
            state[node] = 1
            for nxt in adj.get(node, ()):
                st = state.get(nxt, 0)
                if st == 0:
                    parent_edge[nxt] = (node, nxt)
                    cyc = _dfs(nxt)
                    if cyc:
                        return cyc
                elif st == 1:
                    cyc_edges = [(node, nxt)]
                    cur = node
                    while cur != nxt and cur in parent_edge:
                        pe = parent_edge[cur]
                        cyc_edges.append(pe)
                        cur = pe[0]
                    return cyc_edges
            state[node] = 2
            return None

        for n in list(adj.keys()):
            if state.get(n, 0) == 0:
                cyc = _dfs(n)
                if cyc:
                    return min(cyc, key=lambda e: dag_edges.get(e, 0))
        return None

    while True:
        back_edge = _find_cycle_edge()
        if back_edge is None:
            break
        dag_edges.pop(back_edge, None)
        dag_txs.pop(back_edge, None)

    # 5. Flow conservation:
    #    a) Connect any account spending shortfall (out_sum > in_sum) from Prior Balance / Statement Float (level 0)
    #    b) Consolidate depository hub surpluses (Checking/Savings where in_sum > out_sum) into a single Retained Cash node (level 4)
    #    c) Do NOT create Retained leaf nodes for investment/retirement/529/HSA accounts (they are already destinations)
    for acc in accounts:
        acc_nid = f"af-acc-{acc.id}"
        in_sum = sum(w for (_, d), w in dag_edges.items() if d == acc_nid)
        out_sum = sum(w for (s, _), w in dag_edges.items() if s == acc_nid)
        if out_sum > in_sum:
            prior_nid = _ensure_src_node("af-src-prior-balance", "Prior Balance / Statement Float", color="#94A3B8")
            dag_edges[(prior_nid, acc_nid)] = out_sum - in_sum
            dag_txs[(prior_nid, acc_nid)] = []
            dag_flow_types[(prior_nid, acc_nid)] = "income"
        elif in_sum > out_sum and not acc.is_liability and acc not in inv_accounts:
            ret_nid = f"af-ret-{acc.id}"
            if ret_nid not in node_meta:
                node_meta[ret_nid] = {
                    "label": f"{acc.name[:30]} (Ending Cash)",
                    "level": 4,
                    "kind": "savings",
                    "color": "#34D399",
                    "account_id": acc.id,
                }
            dag_edges[(acc_nid, ret_nid)] = in_sum - out_sum
            dag_txs[(acc_nid, ret_nid)] = []
            dag_flow_types[(acc_nid, ret_nid)] = "retained"

    if not dag_edges:
        return [], []

    # 6. Build nodes & links
    total_src_inflow = sum(w for (s, _), w in dag_edges.items() if s.startswith("af-src-"))
    active_node_ids: set[str] = set()
    for s, d in dag_edges:
        active_node_ids.add(s)
        active_node_ids.add(d)

    af_nodes: list[dict] = []
    for nid in active_node_ids:
        meta = node_meta.get(nid)
        if meta is None:
            continue
        in_w = sum(w for (_, d), w in dag_edges.items() if d == nid)
        out_w = sum(w for (s, _), w in dag_edges.items() if s == nid)
        node_amt = max(in_w, out_w)
        if node_amt <= 0:
            continue
        incident_txs: list[str] = []
        for (s, d), tids in dag_txs.items():
            if s == nid or d == nid:
                for tid in tids:
                    if tid not in incident_txs:
                        incident_txs.append(tid)
                    if len(incident_txs) >= 200:
                        break
            if len(incident_txs) >= 200:
                break
        pct_bps = (
            int((Decimal(node_amt) * Decimal("10000") / Decimal(total_src_inflow)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if total_src_inflow > 0
            else None
        )
        af_nodes.append(
            {
                "id": nid,
                "label": meta["label"],
                "level": meta["level"],
                "kind": meta["kind"],
                "amount_minor": node_amt,
                "color": meta["color"],
                "pct_of_income_bps": pct_bps,
                "category_ids": [],
                "tx_ids": incident_txs,
                "account_id": meta["account_id"],
            }
        )

    af_nodes.sort(key=lambda n: (n["level"], -n["amount_minor"], n["id"]))
    af_links = [
        {"source": s, "target": d, "amount_minor": w, "flow_type": dag_flow_types.get((s, d))}
        for (s, d), w in sorted(dag_edges.items(), key=lambda kv: kv[1], reverse=True)
        if w > 0
    ]
    return af_nodes, af_links


def compute_ledger_network(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType,
    start: date,
    end: date,
) -> dict:
    """Compute exact 1-to-1 Internal vs External Account Money Network and double-entry ledger reconciliation."""
    from app.services.cashflow_service import match_investment_account_from_tx

    accounts = [a for a in db.scalars(scoped_accounts_stmt(ctx, scope)) if a.is_active and not a.is_hidden]
    acc_map = {a.id: a for a in accounts}
    acc_ids = list(acc_map.keys())
    dep_accounts = [a for a in accounts if a.account_class == "depository" and not a.is_liability]
    inv_accounts = [
        a
        for a in accounts
        if not a.is_liability
        and (
            a.account_class in ("investment", "retirement")
            or _classify_portfolio_account_type(a) in ("hsa", "education")
        )
    ]
    inv_id_set = {a.id for a in inv_accounts}

    def _acc_role(acc: Account) -> str:
        if acc.id in inv_id_set or acc.account_class in ("investment", "retirement"):
            return "investment"
        if acc.account_class == "credit":
            return "credit"
        if acc.is_liability:
            return "loan"
        return "depository"

    def _match_other_internal_account(tx: Transaction, src_acc: Account, pool: list[Account]) -> Account | None:
        desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
        for other in pool:
            if other.id == src_acc.id:
                continue
            name_low = (other.name or "").strip().lower()
            if len(name_low) >= 4 and name_low in desc_low:
                return other
            tokens = [
                t.strip().lower()
                for t in f"{other.name or ''} {other.institution_id or ''} {other.custom_institution_name or ''}".split()
                if len(t.strip()) >= 4 and t.strip().lower() not in ("custom", "plaid", "account", "bank", "manual", "savings", "checking")
            ]
            if any(tok in desc_low for tok in tokens):
                return other
        return None

    txs: list[Transaction] = []
    if acc_ids:
        txs = list(
            db.scalars(
                select(Transaction).where(
                    and_(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.posted_date >= start,
                        Transaction.posted_date < end,
                        Transaction.status.notin_(("removed", "split_parent")),
                        Transaction.is_quarantined.is_(False),
                    )
                )
            )
        )
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.household_id == ctx.household_id))}

    tx_by_id: dict[str, Transaction] = {t.id: t for t in txs}
    missing_pair_ids = [t.transfer_pair_tx_id for t in txs if t.transfer_pair_tx_id and t.transfer_pair_tx_id not in tx_by_id]
    if missing_pair_ids:
        for p_tx in db.scalars(select(Transaction).where(Transaction.id.in_(missing_pair_ids))):
            tx_by_id[p_tx.id] = p_tx

    # Per-account accumulators
    acc_stats: dict[str, dict[str, int]] = {
        a.id: {
            "tx_count": 0,
            "external_in_minor": 0,
            "internal_in_minor": 0,
            "internal_out_minor": 0,
            "external_out_minor": 0,
        }
        for a in accounts
    }
    ext_nodes: dict[str, dict] = {}
    edge_agg: dict[tuple[str, str, str, bool, str | None], dict] = {}

    def _ensure_ext_node(nid: str, label: str, role: str) -> None:
        if nid not in ext_nodes:
            ext_nodes[nid] = {
                "id": nid,
                "label": label,
                "party": "external",
                "role": role,
                "account_id": None,
                "institution_name": "",
                "account_class": "external",
                "account_subtype": "",
                "is_liability": False,
                "ledger_coverage": "full",
                "tx_count": 0,
                "opening_balance_minor": None,
                "closing_balance_minor": None,
                "balance_delta_minor": None,
                "external_in_minor": 0,
                "internal_in_minor": 0,
                "internal_out_minor": 0,
                "external_out_minor": 0,
                "ledger_net_flow_minor": 0,
                "variance_minor": None,
                "variance_reason": None,
            }

    def _add_edge(
        src_id: str,
        dst_id: str,
        src_label: str,
        dst_label: str,
        src_party: str,
        dst_party: str,
        edge_kind: str,
        reconciled: bool,
        amount_minor: int,
        tx_id: str | None = None,
        note: str | None = None,
    ) -> None:
        if amount_minor <= 0:
            return
        key = (src_id, dst_id, edge_kind, reconciled, note)
        entry = edge_agg.get(key)
        if entry is None:
            entry = {
                "id": f"ln-{len(edge_agg) + 1}",
                "source_id": src_id,
                "target_id": dst_id,
                "source_label": src_label,
                "target_label": dst_label,
                "source_party": src_party,
                "target_party": dst_party,
                "edge_kind": edge_kind,
                "reconciled": reconciled,
                "amount_minor": 0,
                "tx_count": 0,
                "tx_ids": [],
                "note": note,
            }
            edge_agg[key] = entry
        entry["amount_minor"] += amount_minor
        entry["tx_count"] += 1
        if tx_id and len(entry["tx_ids"]) < 100 and tx_id not in entry["tx_ids"]:
            entry["tx_ids"].append(tx_id)

    equity_trades_excluded_count = 0
    handled_tx_ids: set[str] = set()
    seen_pairs: set[tuple[str, str]] = set()

    # 1. Paired internal transfers
    for tx in txs:
        if not tx.transfer_pair_tx_id:
            continue
        pair = tx_by_id.get(tx.transfer_pair_tx_id)
        if pair is None or pair.account_id not in acc_map or pair.account_id == tx.account_id:
            continue
        pair_key = (min(tx.id, pair.id), max(tx.id, pair.id))
        if pair_key in seen_pairs:
            continue
        seen_pairs.add(pair_key)

        if tx.amount_minor < 0 and pair.amount_minor > 0:
            out_tx, in_tx = tx, pair
        elif pair.amount_minor < 0 and tx.amount_minor > 0:
            out_tx, in_tx = pair, tx
        else:
            continue

        out_acc = acc_map[out_tx.account_id]
        in_acc = acc_map[in_tx.account_id]
        amt = abs(attribute_minor(out_tx.amount_minor, get_account_split_bps(db, out_acc, ctx.user_id, scope)))
        if amt > 0:
            acc_stats[out_acc.id]["internal_out_minor"] += amt
            acc_stats[out_acc.id]["tx_count"] += 1
            acc_stats[in_acc.id]["internal_in_minor"] += amt
            acc_stats[in_acc.id]["tx_count"] += 1
            _add_edge(
                f"int:{out_acc.id}",
                f"int:{in_acc.id}",
                out_acc.name,
                in_acc.name,
                "internal",
                "internal",
                "internal_paired",
                True,
                amt,
                out_tx.id,
            )
            if in_tx.id in tx_by_id:
                key = (f"int:{out_acc.id}", f"int:{in_acc.id}", "internal_paired", True, None)
                if key in edge_agg and len(edge_agg[key]["tx_ids"]) < 100 and in_tx.id not in edge_agg[key]["tx_ids"]:
                    edge_agg[key]["tx_ids"].append(in_tx.id)
        handled_tx_ids.add(out_tx.id)
        handled_tx_ids.add(in_tx.id)

    # 2. Remaining transactions: exact 1-to-1 partitioning
    for tx in txs:
        if tx.id in handled_tx_ids:
            continue
        acc = acc_map[tx.account_id]
        desc_full = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}"
        if acc.id in inv_id_set and _is_equity_trade_text(desc_full):
            equity_trades_excluded_count += 1
            continue

        amt = attribute_minor(tx.amount_minor, get_account_split_bps(db, acc, ctx.user_id, scope))
        if amt == 0:
            continue

        acc_stats[acc.id]["tx_count"] += 1
        cat = cats.get(tx.category_id) if tx.category_id else None

        if amt < 0:
            abs_amt = abs(amt)
            matched_target: Account | None = None
            if acc.account_class == "depository" and not acc.is_liability:
                matched_target = match_investment_account_from_tx(tx, inv_accounts, dep_accounts)
            if matched_target is None and (tx.is_internal_transfer or (cat is not None and cat.group_type == "transfer")):
                matched_target = _match_other_internal_account(tx, acc, accounts)

            if matched_target is not None and matched_target.id != acc.id:
                acc_stats[acc.id]["internal_out_minor"] += abs_amt
                _add_edge(
                    f"int:{acc.id}",
                    f"int:{matched_target.id}",
                    acc.name,
                    matched_target.name,
                    "internal",
                    "internal",
                    "internal_one_sided",
                    False,
                    abs_amt,
                    tx.id,
                    note=f"Missing credit leg on {matched_target.name}",
                )
            else:
                if (not _has_explicit_expense_category(cat) and _is_external_transfer_payment_text(tx)) or tx.is_internal_transfer:
                    ext_id = "ext-out:unlinked-external-transfers"
                    ext_lbl = "Unlinked / External Transfers"
                    is_rec = not tx.is_internal_transfer
                    edge_note = "Unpaired transfer outflow (no matching internal credit account)" if tx.is_internal_transfer else None
                else:
                    macro = _af_expense_macro_bucket(cat.name if cat else "Uncategorized")
                    ext_id = f"ext-out:{_slugify_flow_key(macro)}"
                    ext_lbl = macro
                    is_rec = True
                    edge_note = None
                _ensure_ext_node(ext_id, ext_lbl, "external_destination")
                ext_nodes[ext_id]["tx_count"] += 1
                ext_nodes[ext_id]["external_in_minor"] += abs_amt
                ext_nodes[ext_id]["ledger_net_flow_minor"] += abs_amt
                acc_stats[acc.id]["external_out_minor"] += abs_amt
                _add_edge(
                    f"int:{acc.id}",
                    ext_id,
                    acc.name,
                    ext_lbl,
                    "internal",
                    "external",
                    "external_outflow",
                    is_rec,
                    abs_amt,
                    tx.id,
                    note=edge_note,
                )
        else:
            # amt > 0
            is_xfer_in = bool(tx.is_internal_transfer or _is_own_account_inflow_transfer(tx, acc, accounts, cat))
            if is_xfer_in and not _is_rsu_vest_text(desc_full):
                matched_src = _match_other_internal_account(tx, acc, accounts)
                if matched_src is not None and matched_src.id != acc.id:
                    acc_stats[acc.id]["internal_in_minor"] += amt
                    _add_edge(
                        f"int:{matched_src.id}",
                        f"int:{acc.id}",
                        matched_src.name,
                        acc.name,
                        "internal",
                        "internal",
                        "internal_one_sided",
                        False,
                        amt,
                        tx.id,
                        note=f"Missing debit leg on {matched_src.name}",
                    )
                else:
                    ext_id = "ext-in:unlinked-external-transfers"
                    ext_lbl = "Unlinked / External Transfers"
                    _ensure_ext_node(ext_id, ext_lbl, "external_source")
                    ext_nodes[ext_id]["tx_count"] += 1
                    ext_nodes[ext_id]["external_out_minor"] += amt
                    ext_nodes[ext_id]["ledger_net_flow_minor"] -= amt
                    acc_stats[acc.id]["external_in_minor"] += amt
                    _add_edge(
                        ext_id,
                        f"int:{acc.id}",
                        ext_lbl,
                        acc.name,
                        "external",
                        "internal",
                        "external_inflow",
                        False,
                        amt,
                        tx.id,
                        note="Unpaired transfer inflow (no matching internal debit account)",
                    )
            else:
                ib = _af_income_bucket_label(tx, cat, acc=acc)
                ext_id = f"ext-in:{_slugify_flow_key(ib)}"
                _ensure_ext_node(ext_id, ib, "external_source")
                ext_nodes[ext_id]["tx_count"] += 1
                ext_nodes[ext_id]["external_out_minor"] += amt
                ext_nodes[ext_id]["ledger_net_flow_minor"] -= amt
                acc_stats[acc.id]["external_in_minor"] += amt
                _add_edge(
                    ext_id,
                    f"int:{acc.id}",
                    ib,
                    acc.name,
                    "external",
                    "internal",
                    "external_inflow",
                    True,
                    amt,
                    tx.id,
                )

    # 3. Per-account balance reconciliation & coverage
    today = date.today()
    internal_nodes: list[dict] = []
    total_depository_credit_variance_minor = 0
    accounts_with_ledger = 0
    accounts_balance_only = 0

    for acc in accounts:
        st = acc_stats[acc.id]
        role = _acc_role(acc)
        split_bps = get_account_split_bps(db, acc, ctx.user_id, scope)

        snaps = list(
            db.scalars(
                select(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == acc.id)
                .order_by(BalanceSnapshot.snapshot_date.asc())
            )
        )
        variance_reason: str | None = None
        opening_raw: int | None = None
        pre_snaps = [s for s in snaps if s.snapshot_date <= start]
        if pre_snaps:
            opening_raw = int(pre_snaps[-1].balance_minor)
        else:
            in_win_snaps = [s for s in snaps if start < s.snapshot_date < end]
            if in_win_snaps:
                opening_raw = int(in_win_snaps[0].balance_minor)
                variance_reason = "Opening balance snapshot starts mid-period"

        closing_raw: int | None = None
        up_to_end_snaps = [s for s in snaps if s.snapshot_date < end]
        if up_to_end_snaps:
            closing_raw = int(up_to_end_snaps[-1].balance_minor)
        elif end > today:
            closing_raw = int(acc.current_balance_minor)

        opening_minor = attribute_minor(opening_raw, split_bps) if opening_raw is not None else None
        closing_minor = attribute_minor(closing_raw, split_bps) if closing_raw is not None else None

        is_liab_or_cc = bool(acc.is_liability or acc.account_class == "credit")
        balance_delta: int | None = None
        if opening_minor is not None and closing_minor is not None:
            balance_delta = (opening_minor - closing_minor) if is_liab_or_cc else (closing_minor - opening_minor)

        ledger_net = (st["external_in_minor"] + st["internal_in_minor"]) - (st["external_out_minor"] + st["internal_out_minor"])
        variance_minor: int | None = (balance_delta - ledger_net) if balance_delta is not None else None

        if st["tx_count"] == 0:
            coverage = "balance_only"
            accounts_balance_only += 1
            if variance_reason is None:
                variance_reason = "Balance-only account (0 synced transactions)"
        else:
            accounts_with_ledger += 1
            if role == "investment":
                if variance_minor is not None and variance_minor != 0:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Market/unrealized change or unlinked cash ledger"
                elif variance_minor is None:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Missing opening or closing balance snapshot"
                else:
                    coverage = "full"
            else:
                if variance_minor is not None and variance_minor != 0:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Balance delta differs from synced transactions"
                    total_depository_credit_variance_minor += abs(variance_minor)
                elif variance_reason is not None or variance_minor is None:
                    coverage = "partial"
                    if variance_reason is None:
                        variance_reason = "Missing opening or closing balance snapshot"
                else:
                    coverage = "full"

        internal_nodes.append(
            {
                "id": f"int:{acc.id}",
                "label": acc.name,
                "party": "internal",
                "role": role,
                "account_id": acc.id,
                "institution_name": getattr(acc, "institution_name", None) or acc.custom_institution_name or acc.institution_id or "",
                "account_class": acc.account_class,
                "account_subtype": acc.account_subtype or "",
                "is_liability": bool(acc.is_liability),
                "ledger_coverage": coverage,
                "tx_count": st["tx_count"],
                "opening_balance_minor": opening_minor,
                "closing_balance_minor": closing_minor,
                "balance_delta_minor": balance_delta,
                "external_in_minor": st["external_in_minor"],
                "internal_in_minor": st["internal_in_minor"],
                "internal_out_minor": st["internal_out_minor"],
                "external_out_minor": st["external_out_minor"],
                "ledger_net_flow_minor": ledger_net,
                "variance_minor": variance_minor,
                "variance_reason": variance_reason,
            }
        )

    edges_out = sorted(edge_agg.values(), key=lambda e: e["amount_minor"], reverse=True)
    ext_in_total = sum(st["external_in_minor"] for st in acc_stats.values())
    ext_out_total = sum(st["external_out_minor"] for st in acc_stats.values())
    paired_vol = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_paired")
    one_sided_out = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_one_sided" and e["note"] and "Missing credit leg" in e["note"])
    one_sided_in = sum(e["amount_minor"] for e in edges_out if e["edge_kind"] == "internal_one_sided" and e["note"] and "Missing debit leg" in e["note"])
    unmatched_gap = one_sided_out - one_sided_in
    total_ledger_net = sum(n["ledger_net_flow_minor"] for n in internal_nodes)

    reconciliation = {
        "external_inflows_minor": ext_in_total,
        "external_outflows_minor": ext_out_total,
        "net_external_cashflow_minor": ext_in_total - ext_out_total,
        "internal_paired_volume_minor": paired_vol,
        "internal_one_sided_out_minor": one_sided_out,
        "internal_one_sided_in_minor": one_sided_in,
        "unmatched_transfer_gap_minor": unmatched_gap,
        "total_ledger_net_flow_minor": total_ledger_net,
        "total_depository_credit_variance_minor": total_depository_credit_variance_minor,
        "accounts_total": len(accounts),
        "accounts_with_ledger": accounts_with_ledger,
        "accounts_balance_only": accounts_balance_only,
        "equity_trades_excluded_count": equity_trades_excluded_count,
        "is_balanced": (
            unmatched_gap == 0
            and total_depository_credit_variance_minor == 0
            and accounts_balance_only == 0
        ),
    }

    nodes_out = internal_nodes + sorted(
        ext_nodes.values(),
        key=lambda n: (0 if n["role"] == "external_source" else 1, -abs(n["ledger_net_flow_minor"]), n["label"]),
    )
    return {
        "scope": scope,
        "start_date": start.isoformat(),
        "end_date": (end - timedelta(days=1)).isoformat(),
        "nodes": nodes_out,
        "edges": edges_out,
        "reconciliation": reconciliation,
    }
