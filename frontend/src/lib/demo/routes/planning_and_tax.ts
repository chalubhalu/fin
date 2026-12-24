import type {
  AdvisorRecommendationsResponse,
  AnnualCalendarResponse,
  AnnualGoalsResponse,
  ChecklistItem,
  DocumentAskResponse,
  DocumentPreviewResponse,
  EstateReadinessResponse,
  MonteCarloResponse,
  TaxProfile,
  WealthStrategiesResponse,
} from '../../../types/api';
import {
  DEFAULT_FILING_STATUSES,
  DEFAULT_US_STATES,
} from '../../tax-jurisdictions';
import { DEMO_NOT_HANDLED, type DemoRouteContext } from './types';
import {
  ALEX_ID,
  FILED_RETURN_2025,
  JORDAN_ID,
  isoDateOffset,
} from '../fixtures';
import {
  buildChecklistResponse,
  buildCreditSummary,
  buildForecastResponse,
  buildTaxEstimate,
  demoState,
  getScopeTotals,
} from '../state';

export function handlePlanningAndTaxDemoRoute(ctx: DemoRouteContext): unknown {
  const { method, pathname, params, scope, options } = ctx;

  if (pathname === '/api/v1/tax/jurisdictions') {
    return {
      filing_statuses: DEFAULT_FILING_STATUSES,
      states: DEFAULT_US_STATES,
    };
  }

  if (pathname === '/api/v1/tax/profile') {
    if (method === 'PUT' && options?.body && typeof options.body === 'object') {
      const incoming = options.body as Partial<TaxProfile>;
      const yr = incoming.tax_year ?? 2026;
      const updated: TaxProfile = { ...(demoState.taxProfiles[yr] ?? demoState.taxProfiles[2026]!), ...incoming, tax_year: yr };
      demoState.taxProfiles[yr] = updated;
      return updated;
    }
    const taxYear = Number(params.get('tax_year') ?? '2026') || 2026;
    return demoState.taxProfiles[taxYear] ?? demoState.taxProfiles[2026]!;
  }

  if (pathname === '/api/v1/tax/estimate') {
    const taxYear = Number(params.get('tax_year') ?? '2026') || 2026;
    return buildTaxEstimate(taxYear);
  }

  if (pathname === '/api/v1/tax/scenario' && method === 'POST') {
    const body = (options?.body ?? {}) as {
      tax_year?: number;
      delta_ordinary_income_minor?: number;
      delta_ltcg_minor?: number;
      delta_pretax_401k_minor?: number;
      delta_pretax_hsa_minor?: number;
      delta_charitable_minor?: number;
      delta_roth_conversion_minor?: number;
      delta_withholding_minor?: number;
    };
    const taxYear = body.tax_year ?? 2026;
    const baseline = buildTaxEstimate(taxYear);
    const ordDelta = (body.delta_ordinary_income_minor ?? 0) + (body.delta_roth_conversion_minor ?? 0);
    const pretaxDelta = (body.delta_pretax_401k_minor ?? 0) + (body.delta_pretax_hsa_minor ?? 0);
    const ltcgDelta = body.delta_ltcg_minor ?? 0;
    const charDelta = body.delta_charitable_minor ?? 0;
    const fedTaxDelta = Math.round(
      (ordDelta - pretaxDelta - charDelta * 0.5) * 0.32 + ltcgDelta * 0.15,
    );
    const stateTaxDelta = Math.round((ordDelta - pretaxDelta + ltcgDelta - charDelta * 0.5) * 0.093);
    const niitDelta = Math.round(ltcgDelta * 0.038);
    const totalTaxDelta = fedTaxDelta + stateTaxDelta + niitDelta;
    const withheldDelta = body.delta_withholding_minor ?? 0;
    const scenario = {
      ...baseline,
      fed_liability_minor: baseline.fed_liability_minor + fedTaxDelta,
      state_liability_minor: (baseline.state_liability_minor ?? baseline.ca_liability_minor) + stateTaxDelta,
      ca_liability_minor: baseline.ca_liability_minor + stateTaxDelta,
      total_liability_minor: baseline.total_liability_minor + totalTaxDelta,
      projected_total_withheld_minor: baseline.projected_total_withheld_minor + withheldDelta,
      net_balance_due_minor: baseline.net_balance_due_minor + totalTaxDelta - withheldDelta,
    };
    const totalIncomeDelta = Math.abs(ordDelta + ltcgDelta - pretaxDelta);
    const effMarginalBps = totalIncomeDelta > 0 ? Math.round((Math.abs(totalTaxDelta) / totalIncomeDelta) * 10000) : 0;
    const baseEffBps = Math.round((baseline.total_liability_minor / Math.max(1, baseline.agi_minor)) * 10000);
    const scenTotalLiab = baseline.total_liability_minor + totalTaxDelta;
    const scenAgi = baseline.agi_minor + ordDelta + ltcgDelta - pretaxDelta;
    const scenEffBps = Math.round((scenTotalLiab / Math.max(1, scenAgi)) * 10000);
    const combinedMargBps = baseline.marginal_rates?.combined_ordinary_marginal_bps ?? 4130;
    return {
      baseline: {
        agi_minor: baseline.agi_minor,
        fed_liability_minor: baseline.fed_liability_minor,
        state_liability_minor: baseline.state_liability_minor ?? baseline.ca_liability_minor,
        niit_minor: 0,
        total_liability_minor: baseline.total_liability_minor,
        net_balance_due_minor: baseline.net_balance_due_minor,
        effective_rate_bps: baseEffBps,
        combined_ordinary_marginal_bps: combinedMargBps,
        marginal_rates: baseline.marginal_rates,
      },
      scenario: {
        agi_minor: scenAgi,
        fed_liability_minor: baseline.fed_liability_minor + fedTaxDelta,
        state_liability_minor: (baseline.state_liability_minor ?? baseline.ca_liability_minor) + stateTaxDelta,
        niit_minor: niitDelta,
        total_liability_minor: scenTotalLiab,
        net_balance_due_minor: baseline.net_balance_due_minor + totalTaxDelta - withheldDelta,
        effective_rate_bps: scenEffBps,
        combined_ordinary_marginal_bps: combinedMargBps,
        marginal_rates: baseline.marginal_rates,
      },
      deltas: {
        fed_tax_delta_minor: fedTaxDelta,
        state_tax_delta_minor: stateTaxDelta,
        niit_delta_minor: niitDelta,
        total_tax_delta_minor: totalTaxDelta,
        net_balance_delta_minor: totalTaxDelta - withheldDelta,
        effective_rate_delta_bps: scenEffBps - baseEffBps,
        marginal_rate_delta_bps: 0,
        effective_marginal_rate_on_delta_bps: effMarginalBps,
      },
      newly_triggered_cliffs:
        ordDelta >= 10_000_000
          ? [
              {
                id: 'ca_mhsa',
                label: 'CA MHSA 1% Surtax ($1M+)',
                status: 'triggered',
                current_minor: scenAgi,
                threshold_minor: 100_000_000,
                headroom_minor: 0,
                detail: 'CA taxable income exceeds $1M MHSA threshold.',
              },
            ]
          : [],
    };
  }

  if (pathname === '/api/v1/tax/paystubs') {
    return { paystubs: demoState.paystubs };
  }

  if (pathname === '/api/v1/checklist') {
    return buildChecklistResponse(params.get('member_id'));
  }

  if (
    pathname.startsWith('/api/v1/checklist/') &&
    pathname.endsWith('/status') &&
    (method === 'POST' || method === 'PATCH')
  ) {
    const taskKey = decodeURIComponent(pathname.split('/')[4] ?? '');
    const body = (options?.body ?? {}) as { status?: string };
    demoState.checklistItems = demoState.checklistItems.map((item) =>
      item.task_key === taskKey ? { ...item, status: body.status ?? item.status } : item,
    );
    return demoState.checklistItems.find((item) => item.task_key === taskKey) ?? { ok: true };
  }

  if (pathname === '/api/v1/checklist/custom' && method === 'POST') {
    const body = (options?.body ?? {}) as { title?: string; description?: string; member_id?: string };
    const created: ChecklistItem = {
      task_key: `demo-custom-${Date.now()}`,
      id: `demo-custom-${Date.now()}`,
      member_id: body.member_id ?? ALEX_ID,
      owner_user_id: body.member_id ?? ALEX_ID,
      owner_name: body.member_id === JORDAN_ID ? 'Jordan Chen' : 'Alex Chen',
      owner_display_name: body.member_id === JORDAN_ID ? 'Jordan Chen' : 'Alex Chen',
      title: body.title ?? 'Custom Task',
      description: body.description ?? '',
      category: 'general',
      task_type: 'verify',
      status: 'pending',
      is_custom: true,
    };
    demoState.checklistItems = [created, ...demoState.checklistItems];
    return created;
  }

  if (pathname === '/api/v1/actions/pending') {
    return { scope, actions: demoState.pendingActions };
  }

  if (pathname.startsWith('/api/v1/actions/pending/') && pathname.endsWith('/dismiss')) {
    const id = decodeURIComponent(pathname.split('/')[4] ?? '');
    demoState.pendingActions = demoState.pendingActions.filter((a) => a.id !== id);
    return { dismissed: true };
  }

  if (pathname === '/api/v1/advisor/recommendations') {
    const active = demoState.recommendations.filter((r) => !r.dismissed);
    const res: AdvisorRecommendationsResponse = {
      scope,
      generated_at: new Date().toISOString(),
      disclaimer: 'Interactive demo mode using synthetic Alex & Jordan Chen household data.',
      health_score: 91,
      health_grade: 'A',
      health_pillars: [
        { key: 'liquidity', label: 'Emergency Liquidity', score: 24, max_score: 25, metric: '6.8 mo reserve', status: 'strong' },
        { key: 'savings', label: 'Savings Velocity', score: 23, max_score: 25, metric: '41.0% savings rate', status: 'strong' },
        { key: 'portfolio', label: 'Portfolio Diversification', score: 22, max_score: 25, metric: '98.5% low-cost index', status: 'strong' },
        { key: 'tax', label: 'Tax & Safe Harbor', score: 22, max_score: 25, metric: 'Q4 $2,850 CA gap', status: 'fair' },
      ],
      hnw_positioning: {
        age_bracket: '35-39',
        net_worth_minor: getScopeTotals(scope).nw,
        top_pct_label: 'Top 7%',
        hnw_tier: 'HENRY / Mass Affluent',
        next_tier_label: 'Very High Net Worth ($5M)',
        next_tier_threshold_minor: 500_000_000,
        gap_to_next_tier_minor: 500_000_000 - getScopeTotals(scope).nw,
        ladder: [
          { key: 'p50', label: 'Median (p50)', percentile: 50, threshold_minor: 14_200_000, reached: true },
          { key: 'p75', label: 'p75', percentile: 75, threshold_minor: 48_000_000, reached: true },
          { key: 'p90', label: 'Top 10% (p90)', percentile: 90, threshold_minor: 135_000_000, reached: true },
          { key: 'p95', label: 'Top 5% (p95)', percentile: 95, threshold_minor: 245_000_000, reached: false },
        ],
      },
      learning_modules: [
        {
          id: 'demo-lm-1',
          title: 'CA Safe Harbor & RSU Supplemental Withholding',
          category: 'Tax Optimization',
          summary: 'Why high earners in California frequently owe a Q4 estimated tax payment on RSU vests.',
          takeaways: ['Federal supplemental rate is 22%; CA is 10.23%.', 'Meeting 110% prior-year tax avoids penalties.'],
          key_takeaways: ['110% safe harbor avoids underpayment penalties'],
        },
      ],
      summary_counts: {
        high: active.filter((r) => r.severity === 'high').length,
        medium: active.filter((r) => r.severity === 'medium').length,
        low: active.filter((r) => r.severity === 'low').length,
      },
      recommendations: demoState.recommendations,
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/advisor/recommendations/') && pathname.endsWith('/dismiss')) {
    const id = decodeURIComponent(pathname.split('/')[4] ?? '');
    demoState.recommendations = demoState.recommendations.map((r) => (r.id === id ? { ...r, dismissed: true } : r));
    return { ok: true };
  }

  if (pathname === '/api/v1/advisor/prompts') {
    return {
      scope,
      prompts: [
        {
          id: 'prompt-nw-health',
          title: 'Net Worth & Liquidity Check',
          prompt: 'How many months of runway do our liquid cash reserves cover, and where is our net worth concentrated?',
          context_preset: 'all',
          category: 'Overview',
        },
        {
          id: 'prompt-tax-harbor',
          title: 'Safe Harbor Tax Gap',
          prompt: 'Are we on track for the 110% federal and California safe harbor based on our 2025 return and YTD paystubs?',
          context_preset: 'tax',
          category: 'Taxes',
        },
        {
          id: 'prompt-portfolio-risk',
          title: 'Portfolio & RSU Concentration',
          prompt: 'Summarize our asset allocation, fee drag, and any single-stock concentration risks.',
          context_preset: 'portfolio',
          category: 'Portfolio',
        },
        {
          id: 'prompt-cashflow-rate',
          title: 'Savings Rate & Burn',
          prompt: 'What is our current monthly savings rate and largest discretionary spending category?',
          context_preset: 'cashflow',
          category: 'Cashflow',
        },
      ],
    };
  }

  if (pathname === '/api/v1/advisor/memories' && method === 'GET') {
    const sorted = [...demoState.advisorMemories].sort((a, b) => Number(b.is_pinned) - Number(a.is_pinned));
    return { memories: sorted };
  }

  if (pathname === '/api/v1/advisor/memories' && method === 'POST') {
    const body = (options?.body ?? {}) as { content?: string; category?: string; is_pinned?: boolean };
    const now = new Date().toISOString();
    const content = (body.content ?? '').trim();
    const created = {
      id: `demo-mem-${Date.now()}`,
      category: body.category ?? 'preference',
      memory_key: `custom_${Date.now()}`,
      content,
      confidence: 1.0,
      source_kind: 'user_explicit',
      source_thread_id: null,
      is_pinned: Boolean(body.is_pinned),
      created_at: now,
      updated_at: now,
    };
    demoState.advisorMemories.unshift(created);
    return created;
  }

  const memMatch = pathname.match(/^\/api\/v1\/advisor\/memories\/([^/]+)$/);
  if (memMatch) {
    const memId = decodeURIComponent(memMatch[1]!);
    const idx = demoState.advisorMemories.findIndex((m) => m.id === memId);
    if (method === 'PATCH' && idx >= 0) {
      const body = (options?.body ?? {}) as { content?: string; category?: string; is_pinned?: boolean };
      const existing = demoState.advisorMemories[idx]!;
      const updated = {
        ...existing,
        ...(body.content !== undefined ? { content: body.content } : {}),
        ...(body.category !== undefined ? { category: body.category } : {}),
        ...(body.is_pinned !== undefined ? { is_pinned: body.is_pinned } : {}),
        updated_at: new Date().toISOString(),
      };
      demoState.advisorMemories[idx] = updated;
      return updated;
    }
    if (method === 'DELETE' && idx >= 0) {
      demoState.advisorMemories.splice(idx, 1);
      return { deleted: true, id: memId };
    }
  }

  if (pathname === '/api/v1/advisor/threads' && method === 'GET') {
    return { threads: demoState.advisorThreads };
  }

  if (pathname === '/api/v1/advisor/threads' && method === 'POST') {
    const body = (options?.body ?? {}) as {
      title?: string;
      scope?: 'household' | 'mine' | 'partner';
      context_preset?: string;
    };
    const now = new Date().toISOString();
    const created = {
      id: `demo-thread-${Date.now()}`,
      title: body.title?.trim() || 'New Advisor Chat',
      scope: body.scope ?? scope,
      context_preset: body.context_preset ?? 'all',
      message_count: 0,
      last_message_preview: null,
      created_at: now,
      updated_at: now,
    };
    demoState.advisorThreads = [created, ...demoState.advisorThreads];
    demoState.advisorMessages[created.id] = [];
    return { thread: created };
  }

  const threadMessagesMatch = pathname.match(/^\/api\/v1\/advisor\/threads\/([^/]+)\/messages$/);
  if (threadMessagesMatch && method === 'POST') {
    const threadId = decodeURIComponent(threadMessagesMatch[1]!);
    const body = (options?.body ?? {}) as {
      content?: string;
      scope?: 'household' | 'mine' | 'partner';
      context_preset?: string;
    };
    const content = (body.content ?? '').trim();
    const now = new Date().toISOString();
    const thread = demoState.advisorThreads.find((t) => t.id === threadId);
    if (!thread) {
      return { error: 'Thread not found' };
    }
    const preset = body.context_preset ?? thread.context_preset ?? 'all';
    const userMsg = {
      id: `demo-msg-u-${Date.now()}`,
      thread_id: threadId,
      role: 'user' as const,
      content,
      model_used: null,
      provider_used: null,
      context_tags: [preset === 'all' ? 'Net Worth' : preset],
      citations: [],
      created_at: now,
    };
    const totals = getScopeTotals(body.scope ?? scope);
    const nwFmt = `$${Math.round(totals.nw / 100).toLocaleString()}`;
    const assetsFmt = `$${Math.round(totals.assets / 100).toLocaleString()}`;
    const liabFmt = `$${Math.round(totals.liabilities / 100).toLocaleString()}`;
    const replyContent = [
      `### ${preset === 'all' ? 'Household Financial' : preset.toUpperCase()} Analysis`,
      '',
      `In **${body.scope ?? scope}** view, your net worth stands at **${nwFmt}** across encrypted accounts.`,
      '',
      '| Metric | Amount |',
      '| --- | ---: |',
      `| Total Assets | ${assetsFmt} |`,
      `| Total Liabilities | ${liabFmt} |`,
      `| Net Worth | ${nwFmt} |`,
      '',
      `- Synthesized locally with \`${demoState.llmSettings.model || 'gemma4:e4b'}\` using **${preset}** context.`,
    ].join('\n');
    const assistantMsg = {
      id: `demo-msg-a-${Date.now() + 1}`,
      thread_id: threadId,
      role: 'assistant' as const,
      content: replyContent,
      model_used: demoState.llmSettings.model || 'gemma4:e4b',
      provider_used: demoState.llmSettings.provider || 'ollama',
      context_tags: ['Net Worth', 'Portfolio', 'Taxes'],
      key_metrics: [
        { label: 'Net Worth', value: nwFmt, tone: 'positive' as const },
        { label: 'Assets', value: assetsFmt, tone: 'neutral' as const },
        { label: 'Liabilities', value: liabFmt, tone: 'neutral' as const },
      ],
      suggested_actions: [
        {
          id: `act-review-${Date.now()}`,
          label: 'Inspect Portfolio & Allocation',
          kind: 'navigate' as const,
          route: '/portfolio',
        },
        {
          id: `act-task-${Date.now()}`,
          label: 'Schedule Quarterly Rebalance',
          kind: 'create_task' as const,
          task_title: 'Review quarterly portfolio & tax allocation',
          task_category: 'portfolio',
        },
      ],
      follow_ups: [
        'Where is our largest tax-saving opportunity this year?',
        'Break down our cash reserves and emergency runway',
      ],
      grounding_steps: [
        { label: 'SQLCipher Ledger', detail: `Queried ${body.scope ?? scope} accounts & balances` },
        { label: 'Portfolio & Tax Context', detail: `Applied ${preset} context preset` },
        { label: 'Local Gemma 4', detail: `Generated response via ${demoState.llmSettings.model || 'gemma4:e4b'}` },
      ],
      citations: [],
      created_at: now,
    };
    const existing = demoState.advisorMessages[threadId] ?? [];
    demoState.advisorMessages[threadId] = [...existing, userMsg, assistantMsg];
    const updatedThread = {
      ...thread,
      title: thread.message_count === 0 && content ? content.slice(0, 48) : thread.title,
      context_preset: preset,
      message_count: demoState.advisorMessages[threadId]!.length,
      last_message_preview: replyContent.slice(0, 90),
      updated_at: now,
    };
    demoState.advisorThreads = demoState.advisorThreads.map((t) =>
      t.id === threadId ? updatedThread : t,
    );
    return {
      thread: updatedThread,
      user_message: userMsg,
      assistant_message: assistantMsg,
    };
  }

  const threadRegenerateMatch = pathname.match(/^\/api\/v1\/advisor\/threads\/([^/]+)\/regenerate$/);
  if (threadRegenerateMatch && method === 'POST') {
    const threadId = decodeURIComponent(threadRegenerateMatch[1]!);
    const thread = demoState.advisorThreads.find((t) => t.id === threadId);
    if (!thread) {
      return { error: 'Thread not found' };
    }
    const existing = demoState.advisorMessages[threadId] ?? [];
    const lastUser = [...existing].reverse().find((m) => m.role === 'user');
    const now = new Date().toISOString();
    const totals = getScopeTotals(scope);
    const nwFmt = `$${Math.round(totals.nw / 100).toLocaleString()}`;
    const regenerated = {
      id: `demo-msg-regen-${Date.now()}`,
      thread_id: threadId,
      role: 'assistant' as const,
      content: `### Regenerated Analysis\n\nRe-evaluated **${lastUser?.content ?? thread.title}** against your current **${nwFmt}** net worth in **${scope}** view.`,
      model_used: demoState.llmSettings.model || 'gemma4:e4b',
      provider_used: demoState.llmSettings.provider || 'ollama',
      context_tags: ['Net Worth', 'Regenerated'],
      key_metrics: [{ label: 'Net Worth', value: nwFmt, tone: 'positive' as const }],
      suggested_actions: [],
      follow_ups: ['Show tax-loss harvesting opportunities'],
      grounding_steps: [{ label: 'Re-grounded Context', detail: 'Refreshed local ledger snapshot' }],
      citations: [],
      created_at: now,
    };
    const withoutLastAssistant =
      existing.length > 0 && existing[existing.length - 1]!.role === 'assistant'
        ? existing.slice(0, -1)
        : existing;
    demoState.advisorMessages[threadId] = [...withoutLastAssistant, regenerated];
    const updatedThread = {
      ...thread,
      message_count: demoState.advisorMessages[threadId]!.length,
      last_message_preview: regenerated.content.slice(0, 90),
      updated_at: now,
    };
    demoState.advisorThreads = demoState.advisorThreads.map((t) =>
      t.id === threadId ? updatedThread : t,
    );
    return { thread: updatedThread, assistant_message: regenerated };
  }

  const threadMatch = pathname.match(/^\/api\/v1\/advisor\/threads\/([^/]+)$/);
  if (threadMatch) {
    const threadId = decodeURIComponent(threadMatch[1]!);
    const thread = demoState.advisorThreads.find((t) => t.id === threadId);
    if (method === 'GET' && thread) {
      return {
        thread,
        messages: demoState.advisorMessages[threadId] ?? [],
      };
    }
    if (method === 'PATCH' && thread) {
      const body = (options?.body ?? {}) as {
        title?: string;
        scope?: 'household' | 'mine' | 'partner';
        context_preset?: string;
      };
      const updated = {
        ...thread,
        ...(body.title ? { title: body.title.trim() } : {}),
        ...(body.scope ? { scope: body.scope } : {}),
        ...(body.context_preset ? { context_preset: body.context_preset } : {}),
        updated_at: new Date().toISOString(),
      };
      demoState.advisorThreads = demoState.advisorThreads.map((t) =>
        t.id === threadId ? updated : t,
      );
      return { thread: updated };
    }
    if (method === 'DELETE') {
      demoState.advisorThreads = demoState.advisorThreads.filter((t) => t.id !== threadId);
      delete demoState.advisorMessages[threadId];
      return { deleted: true, id: threadId };
    }
  }

  if (pathname === '/api/v1/credit/summary') {
    return buildCreditSummary(scope);
  }

  if (pathname === '/api/v1/documents/folders') {
    if (method === 'POST') {
      const body = (options?.body ?? {}) as {
        name?: string;
        parent_id?: string | null;
        color?: string | null;
      };
      const created = {
        id: `demo-folder-${Date.now()}`,
        name: body.name?.trim() || 'New Folder',
        parent_id: body.parent_id ?? null,
        color: body.color ?? '#2563eb',
        visibility: 'household' as const,
      };
      demoState.vaultFolders.push(created);
      return created;
    }
    const foldersWithCounts = demoState.vaultFolders.map((f) => ({
      ...f,
      doc_count: demoState.documents.filter((d) => (d.folder_id ?? null) === f.id).length,
      subfolder_count: demoState.vaultFolders.filter((sub) => (sub.parent_id ?? null) === f.id).length,
    }));
    return { scope, folders: foldersWithCounts };
  }

  if (pathname.startsWith('/api/v1/documents/folders/')) {
    const folderId = decodeURIComponent(pathname.split('/')[5] ?? '');
    if (method === 'PATCH') {
      const body = (options?.body ?? {}) as { name?: string; color?: string | null };
      const target = demoState.vaultFolders.find((f) => f.id === folderId);
      if (target) {
        if (body.name?.trim()) target.name = body.name.trim();
        if (body.color !== undefined && body.color !== null) target.color = body.color;
      }
      return target ?? { id: folderId, name: 'Folder' };
    }
    if (method === 'DELETE') {
      demoState.vaultFolders = demoState.vaultFolders.filter((f) => f.id !== folderId);
      for (const d of demoState.documents) {
        if (d.folder_id === folderId) d.folder_id = null;
      }
      return { deleted: true };
    }
  }

  if (pathname === '/api/v1/documents') {
    return { scope, documents: demoState.documents };
  }

  if (
    pathname.startsWith('/api/v1/documents/') &&
    method === 'PATCH' &&
    pathname.split('/').length === 5
  ) {
    const docId = decodeURIComponent(pathname.split('/')[4] ?? '');
    const body = (options?.body ?? {}) as {
      title?: string;
      category?: (typeof demoState.documents)[number]['category'];
      document_date?: string;
      visibility?: 'household' | 'private';
      folder_id?: string | null;
    };
    const target = demoState.documents.find((d) => d.id === docId);
    if (target) {
      if (body.title !== undefined) target.title = body.title;
      if (body.category !== undefined) target.category = body.category;
      if (body.document_date !== undefined) target.document_date = body.document_date;
      if (body.visibility !== undefined) target.visibility = body.visibility;
      if ('folder_id' in body) target.folder_id = body.folder_id ?? null;
    }
    return target ?? demoState.documents[0]!;
  }

  if (pathname === '/api/v1/documents/ask') {
    const body = (options?.body ?? {}) as { query?: string };
    const res: DocumentAskResponse = {
      query: body.query ?? '2025 tax summary',
      scope,
      answer:
        'Based on your 2025 Chen Household Tax Return Packet, Federal AGI was $421,500 with $79,800 total Federal tax (18.93% effective rate) and $34,100 California total tax (8.09% effective rate). Your 2026 110% safe harbor targets are $87,780 Federal and $37,510 California.',
      citations: [
        {
          document_id: 'demo-doc-tax-2025',
          title: '2025 Chen Household Tax Return Packet',
          category: 'tax_returns',
          document_date: '2026-04-08',
          version_number: 1,
          section_label: 'Form 1040 · pp. 1–2',
          citation_label: '2025 Chen Household Tax Return Packet › Form 1040 · pp. 1–2',
          page_start: 1,
          snippet: 'Line 11 AGI $421,500; Line 24 Total Tax $79,800; Schedule A itemized $36,200.',
          score: 0.96,
          is_user_note: false,
        },
      ],
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/documents/') && pathname.endsWith('/preview')) {
    const docId = pathname.split('/')[4];
    const doc = demoState.documents.find((d) => d.id === docId) ?? demoState.documents[0]!;
    const isXlsx = doc.file_ext.toLowerCase().includes('xlsx');
    const res: DocumentPreviewResponse = {
      id: doc.id,
      title: doc.title,
      category: doc.category,
      document_date: doc.document_date,
      version_number: doc.version_number,
      filename: doc.filename,
      file_ext: doc.file_ext,
      byte_size: doc.byte_size,
      visibility: doc.visibility,
      has_raw_file: false,
      page_count: isXlsx ? null : doc.id === 'demo-doc-tax-2025' ? 14 : 2,
      mime_type: isXlsx
        ? 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        : 'application/pdf',
      structured_summary: doc.structured_summary ?? null,
      ...(isXlsx && doc.preview_rows
        ? {
            sheets: [
              {
                name: 'Holdings',
                rows: doc.preview_rows,
                total_rows: doc.preview_rows.length,
                col_count: doc.preview_rows[0]?.length ?? 4,
                ...(doc.preview_banner ? { banners: [doc.preview_banner] } : {}),
              },
            ],
          }
        : {}),
      notes: doc.notes,
      chunks: [
        {
          chunk_index: 0,
          source_type: isXlsx ? 'document_text' : 'sub_document',
          section_label: isXlsx ? 'Holdings' : 'Form 1040 · pp. 1–2',
          content:
            doc.preview_snippet ??
            'Synthetic preview of Form 1040 AGI $421,500 and CA Form 540 Total Tax $34,100.',
        },
      ],
    };
    return res;
  }

  if (pathname.startsWith('/api/v1/documents/') && pathname.endsWith('/sub-documents')) {
    return {
      document_id: 'demo-doc-tax-2025',
      title: FILED_RETURN_2025.document_title,
      tax_year: FILED_RETURN_2025.tax_year,
      page_count: FILED_RETURN_2025.page_count,
      actuals: FILED_RETURN_2025.actuals,
      sub_documents: FILED_RETURN_2025.sub_documents,
      insights: FILED_RETURN_2025.insights,
    };
  }

  if (pathname === '/api/v1/events/upcoming') {
    return {
      scope,
      events: [
        {
          id: 'demo-ev-1',
          kind: 'tax_deadline',
          title: 'Q4 Federal & CA Estimated Tax Due ($2,850)',
          due_date: isoDateOffset(28),
          month_label: 'JAN',
          day_label: '15',
          days_until: 28,
          amount_minor: 285_000,
          severity: 'high',
          action_url: '/tax',
        },
        {
          id: 'demo-ev-2',
          kind: 'bill_due',
          title: 'Stanford FCU Mortgage Payment',
          due_date: isoDateOffset(9),
          month_label: 'DEC',
          day_label: '08',
          days_until: 9,
          amount_minor: 365_000,
          severity: 'medium',
          action_url: '/accounts',
        },
      ],
    };
  }

  if (pathname === '/api/v1/projections/forecast') {
    return buildForecastResponse(scope);
  }
  if (pathname === '/api/v1/projections/simulate') {
    let body: Record<string, unknown> = {};
    try {
      body = typeof options?.body === 'string' ? JSON.parse(options.body) : ((options?.body as Record<string, unknown>) ?? {});
    } catch {
      body = {};
    }
    return buildForecastResponse(scope, {
      benchmark_mode: body['benchmark_mode'] === 'spy' ? 'spy' : 'portfolio',
      unified_return_bps: typeof body['unified_return_bps'] === 'number' ? body['unified_return_bps'] : undefined,
      inflation_bps: typeof body['inflation_bps'] === 'number' ? body['inflation_bps'] : undefined,
      horizon_years: typeof body['horizon_years'] === 'number' ? body['horizon_years'] : undefined,
      reinvest_dividends: typeof body['reinvest_dividends'] === 'boolean' ? body['reinvest_dividends'] : undefined,
    });
  }

  if (pathname === '/api/v1/projections/monte-carlo') {
    const benchmarkMode = params.get('benchmark_mode') === 'spy' ? 'spy' : 'portfolio';
    const years = Math.min(40, Math.max(5, Number(params.get('years') ?? '25') || 25));
    const defaultReturn = benchmarkMode === 'spy' ? 1330 : 700;
    const returnBps = Number(params.get('return_bps') ?? String(defaultReturn)) || defaultReturn;
    const inflationBps = Number(params.get('inflation_bps') ?? '280') || 0;
    const reinvestDividends = params.get('reinvest_dividends') !== 'false';
    const scenario = params.get('cashflow_scenario') ?? 'typical';
    const overrideMonthly = Number(params.get('monthly_savings_override_minor') ?? '');
    const annualSavings =
      Number.isFinite(overrideMonthly) && overrideMonthly > 0
        ? overrideMonthly * 12
        : scenario === 'low'
          ? 8_640_000
          : scenario === 'high'
            ? 14_160_000
            : 11_520_000;
    const divYieldBps = benchmarkMode === 'spy' ? 140 : 150;
    const effectiveReturnBps = reinvestDividends ? returnBps : Math.max(0, returnBps - divYieldBps);
    const effectiveRate = effectiveReturnBps / 10000;
    const inflationRate = inflationBps / 10000;
    const { nw } = getScopeTotals(scope);
    const baseYear = new Date().getFullYear();
    const bands = [];
    let nominal = nw;
    for (let i = 0; i <= years; i += 1) {
      const p50 =
        inflationRate > 0 ? Math.round(nominal / Math.pow(1 + inflationRate, i)) : Math.round(nominal);
      const spread = i === 0 ? 0 : Math.sqrt(i) * 0.105;
      const p10 = i === 0 ? nw : Math.round(p50 * Math.max(0.42, 1 - spread * 1.45));
      const p25 = i === 0 ? nw : Math.round(p50 * Math.max(0.65, 1 - spread * 0.78));
      const p75 = i === 0 ? nw : Math.round(p50 * (1 + spread * 0.88));
      const p90 = i === 0 ? nw : Math.round(p50 * (1 + spread * 1.75));
      bands.push({
        year: baseYear + i,
        p10_minor: p10,
        p25_minor: Math.max(p10, p25),
        p50_minor: Math.max(p25, p50),
        p75_minor: Math.max(p50, p75),
        p90_minor: Math.max(p75, p90),
      });
      nominal = nominal * (1 + effectiveRate) + annualSavings;
    }
    const last = bands[bands.length - 1]!;
    const targetNw = 480_000_000;
    let probSuccessBps = 9140;
    if (targetNw <= last.p10_minor) {
      probSuccessBps = Math.min(9900, 9000 + Math.round(((last.p10_minor - targetNw) / Math.max(1, last.p10_minor)) * 900));
    } else if (targetNw <= last.p25_minor) {
      probSuccessBps = 7500 + Math.round(((last.p25_minor - targetNw) / Math.max(1, last.p25_minor - last.p10_minor)) * 1400);
    } else if (targetNw <= last.p50_minor) {
      probSuccessBps = 5000 + Math.round(((last.p50_minor - targetNw) / Math.max(1, last.p50_minor - last.p25_minor)) * 2500);
    } else if (targetNw <= last.p75_minor) {
      probSuccessBps = 2500 + Math.round(((last.p75_minor - targetNw) / Math.max(1, last.p75_minor - last.p50_minor)) * 2500);
    } else if (targetNw <= last.p90_minor) {
      probSuccessBps = 1000 + Math.round(((last.p90_minor - targetNw) / Math.max(1, last.p90_minor - last.p75_minor)) * 1500);
    } else {
      probSuccessBps = 500;
    }
    const p90SpreadMinor = Math.max(0, last.p90_minor - last.p50_minor);
    const res: MonteCarloResponse = {
      scope,
      years,
      simulations: 500,
      benchmark_mode: benchmarkMode,
      starting_net_worth_minor: nw,
      final_p10_minor: last.p10_minor,
      final_p50_minor: last.p50_minor,
      final_p90_minor: last.p90_minor,
      p90_spread_minor: p90SpreadMinor,
      p90_strategies: [
        !reinvestDividends
          ? {
              id: 'demo-p90-drip',
              title: 'Enable Dividend Reinvestment (DRIP)',
              category: 'compounding',
              impact_label: '+1.50%/yr compounding',
              rationale:
                'Turning DRIP back on eliminates the 150 bps annual dividend drag and restores full compounding toward P90.',
              advisor_prompt:
                'Quantify how enabling DRIP across our Schwab and 401(k) accounts improves our 25-year P50 and P90 net worth.',
            }
          : {
              id: 'demo-p90-mega-backdoor',
              title: 'Capture After-Tax 401(k) Mega Backdoor Roth',
              category: 'tax_efficiency',
              impact_label: '+$18,500/yr tax-free',
              rationale:
                'Northstar Systems 401(k) allows in-plan Roth conversions up to the $70,000 415(c) limit, removing future dividend tax drag.',
              advisor_prompt:
                'How much does routing $18,500/yr into Mega Backdoor Roth increase our 25-year P90 after-tax wealth?',
            },
        {
          id: 'demo-p90-cash-deployment',
          title: 'Deploy Excess Checking Cash into VXUS / SGOV',
          category: 'allocation',
          impact_label: '+4.45%–7.00% yield',
          rationale:
            'Moving $20,000 above our 3-month liquidity floor out of 0.05% checking into productive assets boosts long-term compounding.',
          advisor_prompt:
            'Model moving $20,000 from Stanford FCU Checking into VXUS and SGOV on our P50 and P90 projection.',
        },
        {
          id: 'demo-p90-rsu-automation',
          title: 'Auto-Invest Quarterly RSU Vests & Tax Refunds',
          category: 'savings_rate',
          impact_label: '+$1,200/mo pace',
          rationale:
            'Automating RSU vest proceeds into Schwab Joint Brokerage prevents lifestyle creep and compounds early-career principal.',
          advisor_prompt:
            'What happens to our P50 and P90 net worth if we automatically invest $1,200/mo more from RSU vests?',
        },
        {
          id: 'demo-p90-tlh-rebalance',
          title: 'Harvest VXUS Tax Loss & Rebalance Drift',
          category: 'risk',
          impact_label: '+$588 tax alpha',
          rationale:
            'Harvesting the $2,450 unrealized loss in VXUS while maintaining 70/20/10 target weights keeps risk-adjusted returns on track.',
          advisor_prompt:
            'Walk through harvesting our $2,450 VXUS loss without triggering a 30-day wash sale in Jordan’s 401(k).',
        },
      ],
      basis: inflationBps > 0 ? 'real' : 'nominal',
      effective_return_bps: effectiveReturnBps,
      inflation_bps: inflationBps,
      volatility_bps: 1450,
      reinvest_dividends: reinvestDividends,
      probability_of_success_bps: probSuccessBps,
      bands,
    };
    return res;
  }

  if (pathname === '/api/v1/projections/assumptions') {
    return {
      use_cashflow_savings: true,
      cashflow_scenario: 'typical',
      use_unified_return: true,
      unified_return_bps: 700,
      inflation_bps: 280,
      horizon_years: 25,
      reinvest_dividends: true,
      account_assumptions: [
        { account_id: 'demo-acc-taxable', account_name: 'Schwab Joint Brokerage', account_class: 'investment', expected_annual_return_bps: 720, monthly_contribution_minor: 420_000 },
        { account_id: 'demo-acc-401k-alex', account_name: 'Northstar 401(k) — Alex', account_class: 'retirement', expected_annual_return_bps: 740, monthly_contribution_minor: 195_833 },
        { account_id: 'demo-acc-401k-jordan', account_name: 'Vanguard 401(k) — Jordan', account_class: 'retirement', expected_annual_return_bps: 740, monthly_contribution_minor: 195_833 },
        { account_id: 'demo-acc-529', account_name: 'my529 College Savings', account_class: 'investment', expected_annual_return_bps: 650, monthly_contribution_minor: 200_000 },
      ],
    };
  }

  if (pathname === '/api/v1/projections/milestones') {
    return {
      milestones: [
        { id: 'demo-ms-college', title: 'College 529 Funded', target_year: new Date().getFullYear() + 13, category: 'education', target_amount_minor: 22_000_000, impact_minor: 22_000_000, linked_person_name: 'Sam Chen' },
        { id: 'demo-ms-fi', title: 'Financial Independence Target', target_year: new Date().getFullYear() + 22, category: 'retirement', target_amount_minor: 480_000_000, impact_minor: 0, linked_person_name: null },
      ],
    };
  }

  if (pathname === '/api/v1/goals/annual') {
    const year = Number(params.get('year') ?? String(new Date().getFullYear())) || new Date().getFullYear();
    const res: AnnualGoalsResponse = {
      year,
      scope,
      goals: [
        { id: 'demo-g-401k', key: '401k_max', title: '2026 Household 401(k) Deferral ($47,000)', category: 'retirement', target_minor: 4_700_000, contributed_minor: 4_700_000, remaining_minor: 0, progress_bps: 10000, monthly_pace_needed_minor: 0, is_auto_fed: true, is_custom: false },
        { id: 'demo-g-hsa', key: 'hsa_max', title: '2026 HSA Contribution ($8,550 Family)', category: 'health', target_minor: 855_000, contributed_minor: 785_000, remaining_minor: 70_000, progress_bps: 9181, monthly_pace_needed_minor: 70_000, is_auto_fed: true, is_custom: false },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/estate/readiness') {
    const res: EstateReadinessResponse = {
      scope,
      policies: [
        { id: 'demo-pol-life', policy_type: 'term_life', label: '20-Year Term Life ($2M)', provider: 'Pacific Synthetic Life', coverage_minor: 200_000_000, annual_premium_minor: 145_000, renewal_date: '2027-05-01', status: 'active', document_id: null },
        { id: 'demo-pol-umb', policy_type: 'umbrella', label: 'Personal Umbrella Liability ($2M)', provider: 'Chubb Demo', coverage_minor: 200_000_000, annual_premium_minor: 48_000, renewal_date: '2027-02-15', status: 'active', document_id: null },
      ],
      checklist: [
        { item_key: 'revocable_trust', title: 'Revocable Living Trust & Pour-Over Will', status: 'complete', notes: 'Executed 2024' },
        { item_key: 'beneficiaries', title: '401(k) & HSA Beneficiary Designations', status: 'complete', notes: 'Verified' },
      ],
    };
    return res;
  }

  if (pathname === '/api/v1/calendar/annual') {
    const year = Number(params.get('year') ?? String(new Date().getFullYear())) || new Date().getFullYear();
    const res: AnnualCalendarResponse = {
      year,
      scope,
      months: Array.from({ length: 12 }, (_, idx) => ({
        month: idx + 1,
        month_name: new Date(year, idx, 1).toLocaleString('en-US', { month: 'long' }),
        events:
          idx === 0
            ? [{ id: 'demo-cal-1', title: `Q4 ${year - 1} Estimated Tax Deadline`, event_date: `${year}-01-15`, category: 'tax', source: 'tax', amount_minor: 285_000, action_route: '/tax' }]
            : idx === 3
              ? [{ id: 'demo-cal-2', title: 'Federal & CA Tax Filing Deadline', event_date: `${year}-04-15`, category: 'tax', source: 'tax', amount_minor: null, action_route: '/tax' }]
              : idx === 11
                ? [{ id: 'demo-cal-3', title: 'Stanford FCU Mortgage Payment', event_date: `${year}-12-08`, category: 'milestone', source: 'accounts', amount_minor: 365_000, action_route: '/accounts' }]
                : [],
      })),
    };
    return res;
  }

  if (pathname === '/api/v1/strategies') {
    const res: WealthStrategiesResponse = {
      scope,
      strategies: [
        {
          id: 'demo-strat-mega-backdoor',
          title: 'Evaluate After-Tax 401(k) Mega Backdoor Roth',
          pillar: 'retirement',
          applicable: true,
          impact_minor: 1_850_000,
          status: 'recommended',
          summary: 'Northstar Systems 401(k) supports in-plan Roth conversions up to the $70,000 415(c) limit.',
          steps: ['Check plan summary for after-tax deferral toggle', 'Enable automatic daily Roth conversion'],
          action_route: '/forecast',
        },
      ],
    };
    return res;
  }


  return DEMO_NOT_HANDLED;
}
