import type {
  CashflowAuditResponse,
  CashflowModelResponse,
  CategorizationRuleDTO,
  CategoryDTO,
  FlexBudgetResponse,
  RulePreviewResponse,
  RulePreviewSample,
  TransactionDTO,
} from '../../../types/api';
import { DEMO_NOT_HANDLED, type DemoRouteContext } from './types';
import {
  ALEX_ID,
  HOUSEHOLD_ID,
  JORDAN_ID,
  currentMonthKey,
  isoDateOffset,
} from '../fixtures';
import {
  buildCashflowSummary,
  computeDemoBayesSuggestions,
  demoRuleMatchesTx,
  demoState,
  getScopeAccounts,
} from '../state';

export function handleTransactionsAndCashflowDemoRoute(ctx: DemoRouteContext): unknown {
  const { method, pathname, params, scope, options } = ctx;

  if (pathname === '/api/v1/cashflow/summary') {
    const month = params.get('month') ?? currentMonthKey();
    const months = Number(params.get('months') ?? '1') || 1;
    const source = params.get('source') ?? 'auto';
    return buildCashflowSummary(month, months, source);
  }

  if (pathname === '/api/v1/cashflow/model') {
    const res: CashflowModelResponse = {
      scope,
      income_streams: [
        { id: 'demo-inc-alex', name: 'Northstar Systems Salary + RSU', owner_user_id: ALEX_ID, cadence: 'monthly', amount_minor: 1_320_000, monthly_equivalent_minor: 1_320_000, gross_monthly_minor: 2_040_000, tax_monthly_minor: 520_000, effective_tax_bps: 2549, pretax_deductions_monthly_minor: 200_000, net_monthly_minor: 1_320_000, is_pretax: false },
        { id: 'demo-inc-jordan', name: 'Redwood Bio Salary', owner_user_id: JORDAN_ID, cadence: 'monthly', amount_minor: 960_000, monthly_equivalent_minor: 960_000, gross_monthly_minor: 1_540_000, tax_monthly_minor: 385_000, effective_tax_bps: 2500, pretax_deductions_monthly_minor: 195_000, net_monthly_minor: 960_000, is_pretax: false },
      ],
      fixed_expenses: [
        { id: 'demo-fix-mtg', name: 'Mortgage & Property Tax', category: 'Housing', monthly_amount_minor: 420_000 },
        { id: 'demo-fix-care', name: 'Childcare Tuition', category: 'Childcare', monthly_amount_minor: 220_000 },
        { id: 'demo-fix-util', name: 'Utilities & Insurance', category: 'Utilities', monthly_amount_minor: 330_000 },
      ],
      everyday_expenses: {
        low_minor: 310_000,
        typical_minor: 410_000,
        high_minor: 520_000,
        categories: [
          { name: 'Groceries & Dining', low_minor: 170_000, typical_minor: 215_000, high_minor: 270_000 },
          { name: 'Travel & Lifestyle', low_minor: 140_000, typical_minor: 195_000, high_minor: 250_000 },
        ],
      },
      sporadic_buckets: [
        { id: 'demo-sp-travel', name: 'Annual Family Travel', annual_amount_minor: 720_000, monthly_reserve_minor: 60_000 },
      ],
      investment_allocations: [
        { id: 'demo-inv-schwab', label: 'Schwab Joint Brokerage', target_account_id: 'demo-acc-taxable', account_name: 'Schwab Joint Brokerage', monthly_amount_minor: 420_000, source: 'post_tax_surplus' },
        { id: 'demo-inv-529', label: 'my529 College Savings', target_account_id: 'demo-acc-529', account_name: 'my529 College Savings', monthly_amount_minor: 200_000, source: 'post_tax_surplus' },
      ],
      summary: {
        monthly_income_minor: 2_340_000,
        monthly_gross_income_minor: 3_580_000,
        monthly_tax_minor: 905_000,
        monthly_net_income_minor: 2_340_000,
        monthly_fixed_minor: 970_000,
        monthly_everyday_low_minor: 310_000,
        monthly_everyday_typical_minor: 410_000,
        monthly_everyday_high_minor: 520_000,
        monthly_sporadic_minor: 60_000,
        monthly_allocated_investments_minor: 620_000,
        monthly_unallocated_cash_minor: 0,
        projected_monthly_savings_low_minor: 720_000,
        projected_monthly_savings_typical_minor: 960_000,
        projected_monthly_savings_high_minor: 1_180_000,
        savings_rate_typical_bps: 4103,
      },
    };
    return res;
  }

  if (pathname === '/api/v1/cashflow/ledger-network') {
    const month = params.get('month') ?? currentMonthKey();
    return {
      scope,
      start_date: `${month}-01`,
      end_date: `${month}-28`,
      nodes: [
        {
          id: 'ext-payroll',
          label: 'Northstar & Redwood Payroll',
          party: 'external',
          role: 'external_source',
          account_id: null,
          tx_count: 4,
          external_in_minor: 2_340_000,
          internal_in_minor: 0,
          internal_out_minor: 0,
          external_out_minor: 0,
          ledger_net_flow_minor: 2_340_000,
        },
        {
          id: 'demo-acc-checking',
          label: 'Stanford FCU Checking',
          party: 'internal',
          role: 'depository',
          account_id: 'demo-acc-checking',
          institution_name: 'Stanford FCU',
          account_class: 'banking',
          account_subtype: 'checking',
          is_liability: false,
          ledger_coverage: 'full',
          tx_count: 14,
          opening_balance_minor: 4_550_000,
          closing_balance_minor: 4_850_000,
          balance_delta_minor: 300_000,
          external_in_minor: 2_340_000,
          internal_in_minor: 0,
          internal_out_minor: 985_000,
          external_out_minor: 1_055_000,
          ledger_net_flow_minor: 300_000,
          variance_minor: 0,
          variance_reason: null,
        },
        {
          id: 'demo-acc-taxable',
          label: 'Schwab Joint Brokerage',
          party: 'internal',
          role: 'investment',
          account_id: 'demo-acc-taxable',
          institution_name: 'Charles Schwab',
          account_class: 'investment',
          account_subtype: 'taxable',
          is_liability: false,
          ledger_coverage: 'full',
          tx_count: 2,
          opening_balance_minor: 31_200_000,
          closing_balance_minor: 31_820_000,
          balance_delta_minor: 620_000,
          external_in_minor: 0,
          internal_in_minor: 620_000,
          internal_out_minor: 0,
          external_out_minor: 0,
          ledger_net_flow_minor: 620_000,
          variance_minor: 0,
          variance_reason: null,
        },
        {
          id: 'ext-expenses',
          label: 'Housing & Everyday Spend',
          party: 'external',
          role: 'external_destination',
          account_id: null,
          tx_count: 12,
          external_in_minor: 0,
          internal_in_minor: 0,
          internal_out_minor: 0,
          external_out_minor: 1_420_000,
          ledger_net_flow_minor: -1_420_000,
        },
      ],
      edges: [
        {
          id: 'edge-payroll-chk',
          source_id: 'ext-payroll',
          target_id: 'demo-acc-checking',
          source_label: 'Northstar & Redwood Payroll',
          target_label: 'Stanford FCU Checking',
          source_party: 'external',
          target_party: 'internal',
          edge_kind: 'external_inflow',
          reconciled: true,
          amount_minor: 2_340_000,
          tx_count: 4,
        },
        {
          id: 'edge-chk-schwab',
          source_id: 'demo-acc-checking',
          target_id: 'demo-acc-taxable',
          source_label: 'Stanford FCU Checking',
          target_label: 'Schwab Joint Brokerage',
          source_party: 'internal',
          target_party: 'internal',
          edge_kind: 'internal_paired',
          reconciled: true,
          amount_minor: 620_000,
          tx_count: 2,
        },
        {
          id: 'edge-chk-exp',
          source_id: 'demo-acc-checking',
          target_id: 'ext-expenses',
          source_label: 'Stanford FCU Checking',
          target_label: 'Housing & Everyday Spend',
          source_party: 'internal',
          target_party: 'external',
          edge_kind: 'external_outflow',
          reconciled: true,
          amount_minor: 1_420_000,
          tx_count: 12,
        },
      ],
      reconciliation: {
        external_inflows_minor: 2_340_000,
        external_outflows_minor: 1_420_000,
        net_external_cashflow_minor: 920_000,
        internal_paired_volume_minor: 620_000,
        internal_one_sided_out_minor: 0,
        internal_one_sided_in_minor: 0,
        unmatched_transfer_gap_minor: 0,
        total_ledger_net_flow_minor: 920_000,
        total_depository_credit_variance_minor: 0,
        accounts_total: 2,
        accounts_with_ledger: 2,
        accounts_balance_only: 0,
        equity_trades_excluded_count: 0,
        is_balanced: true,
      },
    };
  }

  if (pathname === '/api/v1/cashflow/actuals-suggestion') {
    return {
      scope,
      months_analyzed: 6,
      transaction_count: demoState.transactions.length,
      date_range_start: isoDateOffset(-180),
      date_range_end: isoDateOffset(0),
      monthly_low_minor: 310_000,
      monthly_typical_minor: 410_000,
      monthly_high_minor: 520_000,
      categories: [],
      recurring_candidates: [],
      inferred_investment_flows: [],
    };
  }

  if (pathname === '/api/v1/cashflow/recurring') {
    return {
      scope,
      inflows: [],
      outflows: [],
      monthly_recurring_outflow_minor: 970_000,
      monthly_recurring_inflow_minor: 2_280_000,
    };
  }

  if (pathname === '/api/v1/cashflow/ytd-model-suggestions') {
    return { scope, income_items: [], contribution_items: [], sources: [], tax_summary: null };
  }

  if (pathname === '/api/v1/cashflow/audit') {
    const month = params.get('month') ?? currentMonthKey();
    const res: CashflowAuditResponse = {
      scope,
      month,
      period_start: `${month}-01`,
      period_end: `${month}-28`,
      status: 'healthy',
      checks_passed: 6,
      checks_total: 6,
      flags: [],
    };
    return res;
  }

  if (pathname === '/api/v1/budgets/flex') {
    const month = params.get('month') ?? currentMonthKey();
    const res: FlexBudgetResponse = {
      month,
      period: 'monthly',
      period_label: month,
      scope,
      days_in_month: 30,
      day_of_month: 18,
      expected_pace_bps: 6000,
      expected_income_minor: 2_340_000,
      actual_income_minor: 2_340_000,
      total_budgeted_minor: 1_450_000,
      total_spent_minor: 1_380_000,
      flexible_target_minor: 480_000,
      flexible_spent_minor: 410_000,
      safe_to_spend_minor: 70_000,
      buckets: [
        {
          bucket: 'fixed',
          label: 'Fixed Commitments',
          target_minor: 970_000,
          spent_minor: 970_000,
          remaining_minor: 0,
          pace_status: 'on_track',
          categories: [
            { category_id: 'cat-housing', category_name: 'Housing & Mortgage', target_minor: 420_000, spent_minor: 420_000, remaining_minor: 0 },
            { category_id: 'cat-childcare', category_name: 'Childcare & Education', target_minor: 220_000, spent_minor: 220_000, remaining_minor: 0 },
          ],
        },
        {
          bucket: 'flexible',
          label: 'Flexible Spending',
          target_minor: 480_000,
          spent_minor: 410_000,
          remaining_minor: 70_000,
          pace_status: 'on_track',
          categories: [
            { category_id: 'cat-groceries', category_name: 'Groceries & Dining', target_minor: 250_000, spent_minor: 215_000, remaining_minor: 35_000 },
            { category_id: 'cat-travel', category_name: 'Travel & Lifestyle', target_minor: 230_000, spent_minor: 195_000, remaining_minor: 35_000 },
          ],
        },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/transactions') {
    const limit = Number(params.get('limit') ?? '50') || 50;
    const offset = Number(params.get('offset') ?? '0') || 0;
    const search = (params.get('search') ?? '').trim().toLowerCase();
    const accountId = params.get('account_id') ?? '';
    const categoryId = params.get('category_id') ?? '';
    const categoryIds = params.get('category_ids') ?? '';
    const tagFilter = (params.get('tag') ?? '').trim().toLowerCase();

    const visibleAccountIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    let list = demoState.transactions.filter(
      (t) =>
        t.status !== 'removed' &&
        t.status !== 'split_parent' &&
        visibleAccountIds.has(t.account_id),
    );
    if (accountId) list = list.filter((t) => t.account_id === accountId);
    if (categoryId) list = list.filter((t) => t.category_id === categoryId);
    if (categoryIds) {
      const cids = categoryIds.split(',').map((s) => s.trim()).filter(Boolean);
      const wantUncat = cids.includes('__uncategorized__');
      list = list.filter(
        (t) => (wantUncat && !t.category_id) || (t.category_id != null && cids.includes(t.category_id)),
      );
    }
    if (tagFilter) {
      list = list.filter((t) => (t.tags ?? []).some((tg) => tg.toLowerCase() === tagFilter));
    }
    if (search) {
      list = list.filter(
        (t) =>
          (t.merchant_normalized ?? '').toLowerCase().includes(search) ||
          t.merchant_raw.toLowerCase().includes(search) ||
          t.description_raw.toLowerCase().includes(search),
      );
    }
    return {
      items: list.slice(offset, offset + limit),
      total: list.length,
    };
  }

  if (pathname === '/api/v1/transactions/suggest-categories') {
    const minConfidence = Number(params.get('min_confidence_bps') ?? '6500') || 6500;
    return { suggestions: computeDemoBayesSuggestions(scope, minConfidence) };
  }

  if (pathname === '/api/v1/transactions/auto-categorize' && method === 'POST') {
    const body = (options?.body ?? {}) as { min_confidence_bps?: number; dry_run?: boolean };
    const minConfidence = body.min_confidence_bps ?? 7500;
    const suggestions = computeDemoBayesSuggestions(scope, minConfidence);
    const sugMap = new Map(suggestions.map((s) => [s.transaction_id, s]));
    if (!body.dry_run && suggestions.length > 0) {
      demoState.transactions = demoState.transactions.map((tx) => {
        const hit = sugMap.get(tx.id);
        if (!hit) return tx;
        return {
          ...tx,
          category_id: hit.suggested_category_id,
          category_name: hit.suggested_category_name,
        };
      });
    }
    return {
      updated_count: suggestions.length,
      suggestions,
      dry_run: Boolean(body.dry_run),
    };
  }

  if (pathname.startsWith('/api/v1/transactions/') && pathname.endsWith('/receipt')) {
    const txId = decodeURIComponent(pathname.split('/')[4] ?? '');
    const tx = demoState.transactions.find((t) => t.id === txId);
    if (!tx) throw new Error('Transaction not found');
    if (method === 'POST') {
      const body = (options?.body ?? {}) as { document_id?: string };
      let docId = body.document_id;
      if (!docId) {
        const fileEntry = options?.formData?.get('file');
        const fileName =
          fileEntry && typeof fileEntry === 'object' && 'name' in fileEntry
            ? String((fileEntry as File).name)
            : 'receipt.pdf';
        docId = `demo-receipt-${Date.now()}`;
        const merchantLabel = tx.merchant_normalized ?? tx.merchant_raw;
        demoState.documents.unshift({
          id: docId,
          household_id: HOUSEHOLD_ID,
          owner_user_id: ALEX_ID,
          owner_display_name: 'Alex Chen',
          series_key: `receipt-${txId}`,
          title: `Receipt — ${merchantLabel} (${tx.posted_date})`,
          category: 'other',
          document_date: tx.posted_date,
          version_number: 1,
          filename: fileName,
          file_ext: fileName.includes('.') ? `.${fileName.split('.').pop()}` : '.pdf',
          sha256: '00'.repeat(32),
          byte_size: 24500,
          visibility: 'household',
          structured_summary: { summary: `Attached receipt for ${merchantLabel}` },
          raw_text_char_count: 120,
          notes_count: 0,
          notes: [],
          routed_targets: [],
          pending_clarifications: [],
          has_raw_file: false,
          created_at: new Date().toISOString(),
        });
      }
      demoState.transactions = demoState.transactions.map((t) =>
        t.id === txId ? { ...t, receipt_document_id: docId } : t,
      );
      return { transaction_id: txId, receipt_document_id: docId };
    }
    if (method === 'DELETE') {
      demoState.transactions = demoState.transactions.map((t) =>
        t.id === txId ? { ...t, receipt_document_id: null } : t,
      );
      return { transaction_id: txId, receipt_document_id: null };
    }
  }

  if (pathname === '/api/v1/transactions/bulk' && method === 'POST') {
    const body = (options?.body ?? {}) as {
      tx_ids?: string[];
      category_id?: string | null;
      add_tags?: string[];
      remove_tags?: string[];
      is_excluded_from_cashflow?: boolean;
      is_reviewed?: boolean;
    };
    const idSet = new Set(body.tx_ids ?? []);
    const addTags = (body.add_tags ?? []).map((s) => s.trim()).filter(Boolean);
    const removeTags = new Set((body.remove_tags ?? []).map((s) => s.trim().toLowerCase()));
    let updatedCount = 0;

    demoState.transactions = demoState.transactions.map((tx) => {
      if (!idSet.has(tx.id) || tx.status === 'removed' || tx.status === 'split_parent') {
        return tx;
      }
      updatedCount += 1;
      const nextCatId = body.category_id !== undefined ? body.category_id : tx.category_id;
      const nextCatName =
        nextCatId == null
          ? null
          : demoState.categories.find((c) => c.id === nextCatId)?.name ?? tx.category_name ?? null;
      const existingTags = tx.tags ?? [];
      const mergedTags = [
        ...existingTags.filter((tg) => !removeTags.has(tg.toLowerCase())),
        ...addTags.filter((tg) => !existingTags.some((e) => e.toLowerCase() === tg.toLowerCase())),
      ];
      return {
        ...tx,
        category_id: nextCatId,
        category_name: nextCatName,
        tags: mergedTags,
        is_excluded_from_cashflow:
          body.is_excluded_from_cashflow !== undefined
            ? body.is_excluded_from_cashflow
            : tx.is_excluded_from_cashflow,
        is_reviewed: body.is_reviewed !== undefined ? body.is_reviewed : tx.is_reviewed,
      };
    });

    return { updated_count: updatedCount, tx_ids: [...idSet] };
  }

  if (pathname === '/api/v1/transactions/match-transfers' && method === 'POST') {
    return { matched_pairs: 0 };
  }

  if (pathname.startsWith('/api/v1/transactions/') && pathname.endsWith('/split')) {
    const txId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'POST') {
      const parent = demoState.transactions.find((t) => t.id === txId);
      if (!parent || parent.status === 'split_parent' || parent.parent_transaction_id) {
        throw new Error('Transaction cannot be split');
      }
      const body = (options?.body ?? {}) as {
        splits?: Array<{ amount_minor: number; category_id?: string | null; notes?: string | null; tags?: string[] }>;
      };
      const splits = body.splits ?? [];
      if (splits.length < 2) {
        throw new Error('At least 2 split parts are required');
      }
      const sum = splits.reduce((acc, s) => acc + Math.trunc(s.amount_minor), 0);
      if (sum !== parent.amount_minor) {
        throw new Error('Split amounts must sum to exact transaction total');
      }
      const sameSign = splits.every((s) =>
        parent.amount_minor < 0 ? s.amount_minor < 0 : s.amount_minor > 0,
      );
      if (!sameSign) {
        throw new Error('Split parts must be non-zero with the same sign as parent');
      }
      const children: TransactionDTO[] = splits.map((s, idx) => {
        const catId = s.category_id !== undefined ? s.category_id : parent.category_id;
        const catName =
          catId == null ? null : demoState.categories.find((c) => c.id === catId)?.name ?? null;
        return {
          ...parent,
          id: `${parent.id}-split-${Date.now()}-${idx + 1}`,
          status: 'posted',
          parent_transaction_id: parent.id,
          amount_minor: Math.trunc(s.amount_minor),
          category_id: catId,
          category_name: catName,
          notes: s.notes ?? parent.notes,
          tags: s.tags ?? [...(parent.tags ?? [])],
          is_excluded_from_cashflow: false,
        };
      });
      demoState.transactions = [
        ...demoState.transactions.map((t) =>
          t.id === parent.id
            ? { ...t, status: 'split_parent' as const, is_excluded_from_cashflow: true }
            : t,
        ),
        ...children,
      ];
      return { parent_id: parent.id, splits: children };
    }
    if (method === 'DELETE') {
      const target = demoState.transactions.find((t) => t.id === txId);
      const parentId = target?.parent_transaction_id ?? target?.id ?? txId;
      demoState.transactions = demoState.transactions
        .filter((t) => t.parent_transaction_id !== parentId)
        .map((t) =>
          t.id === parentId
            ? { ...t, status: 'posted' as const, is_excluded_from_cashflow: false }
            : t,
        );
      return { ok: true, parent_id: parentId };
    }
  }

  if (pathname.startsWith('/api/v1/transactions/') && method === 'PATCH') {
    const txId = pathname.split('/')[4];
    const body = (options?.body ?? {}) as Partial<TransactionDTO>;
    demoState.transactions = demoState.transactions.map((t) => {
      if (t.id !== txId) return t;
      const nextCatId = body.category_id !== undefined ? body.category_id : t.category_id;
      const nextCatName =
        nextCatId == null
          ? null
          : demoState.categories.find((c) => c.id === nextCatId)?.name ?? t.category_name ?? null;
      return { ...t, ...body, category_id: nextCatId, category_name: nextCatName };
    });
    return demoState.transactions.find((t) => t.id === txId) ?? demoState.transactions[0];
  }

  if (pathname === '/api/v1/categories') {
    if (method === 'POST') {
      const body = (options?.body ?? {}) as Partial<CategoryDTO>;
      const created: CategoryDTO = {
        id: `cat-demo-${Date.now()}`,
        name: (body.name ?? 'Custom Category').trim() || 'Custom Category',
        group_type: body.group_type ?? 'expense',
        color: body.color ?? '#6366F1',
      };
      demoState.categories = [...demoState.categories, created];
      return created;
    }
    return { categories: demoState.categories };
  }

  if (pathname.startsWith('/api/v1/categories/')) {
    const catId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'PATCH') {
      const body = (options?.body ?? {}) as Partial<CategoryDTO>;
      demoState.categories = demoState.categories.map((c) => (c.id === catId ? { ...c, ...body } : c));
      const updated = demoState.categories.find((c) => c.id === catId);
      if (updated) {
        demoState.transactions = demoState.transactions.map((t) =>
          t.category_id === catId ? { ...t, category_name: updated.name } : t,
        );
      }
      return updated ?? { ok: true };
    }
    if (method === 'DELETE') {
      demoState.categories = demoState.categories.filter((c) => c.id !== catId);
      demoState.transactions = demoState.transactions.map((t) =>
        t.category_id === catId ? { ...t, category_id: null, category_name: null } : t,
      );
      return { deleted: true, id: catId };
    }
  }

  if (pathname === '/api/v1/rules') {
    if (method === 'POST') {
      const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
      const nextPriority =
        body.priority ??
        (demoState.rules.length > 0 ? Math.max(...demoState.rules.map((r) => r.priority)) + 10 : 10);
      const created: CategorizationRuleDTO = {
        id: `demo-rule-${Date.now()}`,
        name: (body.name ?? 'New Rule').trim() || 'New Rule',
        priority: nextPriority,
        match_field: body.match_field ?? 'merchant',
        match_operator: body.match_operator ?? 'contains',
        match_value: body.match_value ?? '',
        account_id: body.account_id ?? null,
        match_field_2: body.match_field_2 ?? null,
        match_operator_2: body.match_operator_2 ?? null,
        match_value_2: body.match_value_2 ?? null,
        match_combinator: body.match_combinator ?? 'AND',
        amount_direction: body.amount_direction ?? null,
        assign_category_id: body.assign_category_id ?? null,
        assign_merchant_name: body.assign_merchant_name ?? null,
        mark_as_transfer: Boolean(body.mark_as_transfer),
        is_active: body.is_active ?? true,
        stop_processing: body.stop_processing ?? true,
      };
      demoState.rules = [...demoState.rules, created].sort((a, b) => a.priority - b.priority);
      return created;
    }
    return { rules: [...demoState.rules].sort((a, b) => a.priority - b.priority) };
  }

  if (pathname === '/api/v1/rules/reorder' && method === 'PUT') {
    const body = (options?.body ?? {}) as { rule_ids?: string[] };
    const order = body.rule_ids ?? [];
    const rank = new Map(order.map((id, i) => [id, (i + 1) * 10]));
    demoState.rules = demoState.rules
      .map((r) => ({ ...r, priority: rank.get(r.id) ?? r.priority }))
      .sort((a, b) => a.priority - b.priority);
    return { rules: demoState.rules };
  }

  if (pathname === '/api/v1/rules/preview' && method === 'POST') {
    const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
    const targetCatName =
      body.assign_category_id != null
        ? demoState.categories.find((c) => c.id === body.assign_category_id)?.name ?? 'Selected'
        : body.mark_as_transfer
          ? 'Transfer'
          : 'Unchanged';
    const matched = demoState.transactions.filter(
      (tx) => tx.status !== 'removed' && tx.status !== 'split_parent' && demoRuleMatchesTx(tx, body),
    );
    const sample_matches: RulePreviewSample[] = matched.slice(0, 10).map((tx) => {
      const willChange =
        (body.assign_category_id != null && tx.category_id !== body.assign_category_id) ||
        (Boolean(body.mark_as_transfer) && !tx.is_internal_transfer);
      return {
        id: tx.id,
        posted_date: tx.posted_date,
        merchant: tx.merchant_normalized ?? tx.merchant_raw,
        description: tx.description_raw,
        amount_minor: tx.amount_minor,
        current_category_name: tx.category_name ?? 'Uncategorized',
        new_category_name: targetCatName,
        will_change: willChange,
      };
    });
    const wouldUpdate = sample_matches.filter((s) => s.will_change).length;
    const res: RulePreviewResponse = {
      matched_count: matched.length,
      would_update_count: wouldUpdate,
      already_matching_count: matched.length - wouldUpdate,
      sample_matches,
    };
    return res;
  }

  if (pathname === '/api/v1/rules/apply' && method === 'POST') {
    const body = (options?.body ?? {}) as { dry_run?: boolean; rule_id?: string | null };
    const orderedRules = [...demoState.rules]
      .filter((r) => r.is_active && (!body.rule_id || r.id === body.rule_id))
      .sort((a, b) => a.priority - b.priority);
    let matchedCount = 0;
    let updatedCount = 0;
    const nextTransactions = demoState.transactions.map((tx) => {
      if (tx.status === 'removed' || tx.status === 'split_parent') return tx;
      let curr = { ...tx };
      let txMatched = false;
      let txChanged = false;
      for (const rule of orderedRules) {
        if (!demoRuleMatchesTx(curr, rule)) continue;
        txMatched = true;
        if (rule.assign_category_id && curr.category_id !== rule.assign_category_id) {
          curr.category_id = rule.assign_category_id;
          curr.category_name =
            demoState.categories.find((c) => c.id === rule.assign_category_id)?.name ?? curr.category_name;
          txChanged = true;
        }
        if (rule.assign_merchant_name && curr.merchant_normalized !== rule.assign_merchant_name) {
          curr.merchant_normalized = rule.assign_merchant_name;
          txChanged = true;
        }
        if (rule.mark_as_transfer && !curr.is_internal_transfer) {
          curr.is_internal_transfer = true;
          curr.is_excluded_from_cashflow = true;
          txChanged = true;
        }
        if (rule.stop_processing ?? true) break;
      }
      if (txMatched) matchedCount += 1;
      if (txChanged) updatedCount += 1;
      return curr;
    });
    if (!body.dry_run) {
      demoState.transactions = nextTransactions;
    }
    return { matched_count: matchedCount, updated_count: updatedCount, dry_run: Boolean(body.dry_run) };
  }

  if (pathname.startsWith('/api/v1/rules/')) {
    const ruleId = decodeURIComponent(pathname.split('/')[4] ?? '');
    if (method === 'PATCH') {
      const body = (options?.body ?? {}) as Partial<CategorizationRuleDTO>;
      demoState.rules = demoState.rules.map((r) => (r.id === ruleId ? { ...r, ...body } : r));
      return demoState.rules.find((r) => r.id === ruleId) ?? { ok: true };
    }
    if (method === 'DELETE') {
      demoState.rules = demoState.rules.filter((r) => r.id !== ruleId);
      return { deleted: true, id: ruleId };
    }
  }


  return DEMO_NOT_HANDLED;
}
