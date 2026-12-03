import type {
  ConnectionDTO,
  NetWorthBreakdownResponse,
  NetWorthHistoryResponse,
  PortfolioPerformanceResponse,
  PortfolioQuantAnalytics,
} from '../../../types/api';
import { DEMO_NOT_HANDLED, type DemoRouteContext } from './types';
import {
  DEMO_ACCOUNTS,
  DEMO_HOLDINGS,
  isoDateOffset,
} from '../fixtures';
import {
  buildNetWorthPoints,
  buildPortfolioSummary,
  computeDemoLoanAmortization,
  demoState,
  getScopeAccounts,
  getScopeTotals,
} from '../state';

export function handleAccountsAndPortfolioDemoRoute(ctx: DemoRouteContext): unknown {
  const { pathname, params, scope } = ctx;

  if (pathname === '/api/v1/net-worth/summary') {
    const { accounts, assets, liabilities, nw } = getScopeTotals(scope);
    return {
      scope,
      currency: 'USD',
      assets_minor: assets,
      liabilities_minor: liabilities,
      net_worth_minor: nw,
      delta_30d_minor: 4_820_000,
      as_of: new Date().toISOString(),
      account_count: accounts.length,
      has_multi_currency: false,
      currency_breakdowns: [
        {
          currency: 'USD',
          assets_minor: assets,
          liabilities_minor: liabilities,
          net_worth_minor: nw,
          account_count: accounts.length,
        },
      ],
      crash_anomalies: [],
    };
  }

  if (pathname === '/api/v1/net-worth/realtime' || pathname === '/api/v1/net-worth/refresh-live') {
    const { accounts, assets, liabilities, nw, dayChange } = getScopeTotals(scope);
    return {
      scope,
      currency: 'USD',
      net_worth_minor: nw,
      assets_minor: assets,
      liabilities_minor: liabilities,
      day_change_minor: dayChange,
      day_change_bps: nw > 0 ? Math.round((dayChange / nw) * 10000) : 0,
      live_priced_count: 4,
      untracked_accounts: [],
      crash_anomalies: [],
      accounts: accounts.map((a) => ({
        account_id: a.id,
        name: a.name,
        account_class: a.account_class,
        pricing_mode: ['investment', 'retirement', 'hsa'].includes(a.account_class)
          ? 'live_holdings'
          : 'cash_or_liability',
        value_minor: a.current_balance_minor,
        day_change_minor: ['investment', 'retirement', 'hsa'].includes(a.account_class) ? 140_000 : 0,
        day_change_bps: ['investment', 'retirement', 'hsa'].includes(a.account_class) ? 45 : 0,
      })),
      as_of: new Date().toISOString(),
    };
  }

  if (pathname === '/api/v1/net-worth/history') {
    const range = params.get('range') ?? '3M';
    const includeProjection = params.get('include_projection') === 'true';
    const points = buildNetWorthPoints(scope, range);
    const first = points[0]!;
    const last = points[points.length - 1]!;
    const periodChange = last.net_worth_minor - first.net_worth_minor;
    const periodBps =
      first.net_worth_minor > 0 ? Math.round((periodChange / first.net_worth_minor) * 10000) : 0;
    const res: NetWorthHistoryResponse = {
      scope,
      range,
      current_net_worth_minor: last.net_worth_minor,
      period_start_net_worth_minor: first.net_worth_minor,
      period_change_minor: periodChange,
      period_change_bps: periodBps,
      cagr_bps: range === 'ALL' ? 1480 : 1240,
      wealth_start_date: '2021-06-01',
      starting_net_worth_minor: 52_000_000,
      since_start_cagr_bps: 1840,
      yoy_growth: [
        { year: 2024, ending_net_worth_minor: 142_000_000, yoy_change_minor: 28_500_000, yoy_change_bps: 2511 },
        { year: 2025, ending_net_worth_minor: 171_400_000, yoy_change_minor: 29_400_000, yoy_change_bps: 2070 },
        { year: 2026, ending_net_worth_minor: last.net_worth_minor, yoy_change_minor: last.net_worth_minor - 171_400_000, yoy_change_bps: 1463 },
      ],
      custom_snapshots: [],
      points,
      ...(includeProjection
        ? {
            projected_points: [1, 2, 3].map((yr) => ({
              date: `${new Date().getFullYear() + yr}-12-31`,
              assets_minor: Math.round(last.assets_minor * Math.pow(1.07, yr)),
              liabilities_minor: Math.max(0, last.liabilities_minor - yr * 1_900_000),
              net_worth_minor: Math.round(last.net_worth_minor * Math.pow(1.07, yr) + yr * 8_500_000),
              has_stale_accounts: false,
              is_projected: true,
            })),
          }
        : {}),
    };
    return res;
  }

  if (pathname === '/api/v1/net-worth/breakdown') {
    const reqDate = params.get('date') ?? isoDateOffset(0);
    const { accounts, assets, liabilities, nw, dayChange } = getScopeTotals(scope);
    const isIntraday = reqDate.includes('T');
    // Match point ratio so daily & intraday dates reflect smooth history
    const scaleFactor = reqDate.startsWith(isoDateOffset(0))
      ? isIntraday
        ? (nw - Math.round(dayChange * 0.4)) / nw
        : 1
      : 0.96;
    const breakdownAccounts = accounts.map((a) => {
      const todayBal = a.current_balance_minor;
      const bal = reqDate === isoDateOffset(0) ? todayBal : Math.round(todayBal * scaleFactor);
      return {
        account_id: a.id,
        account_name: a.name,
        institution_id: a.institution_id,
        account_class: a.account_class,
        is_liability: a.is_liability,
        balance_minor: bal,
        today_balance_minor: todayBal,
        delta_vs_today_minor: bal - todayBal,
        source: isIntraday ? 'intraday_interpolated' : 'daily_snapshot',
        snapshot_id: null,
        statement_id: null,
      };
    });
    const ptAssets = breakdownAccounts
      .filter((a) => !a.is_liability)
      .reduce((s, a) => s + a.balance_minor, 0);
    const ptLiab = breakdownAccounts
      .filter((a) => a.is_liability)
      .reduce((s, a) => s + a.balance_minor, 0);
    const ptNw = ptAssets - ptLiab;
    const res: NetWorthBreakdownResponse = {
      date: reqDate,
      scope,
      assets_minor: ptAssets,
      liabilities_minor: ptLiab,
      net_worth_minor: ptNw,
      today_net_worth_minor: nw,
      delta_vs_today_minor: ptNw - nw,
      custom_snapshot: null,
      accounts: breakdownAccounts,
    };
    return res;
  }

  if (pathname === '/api/v1/accounts') {
    return { scope, accounts: getScopeAccounts(scope) };
  }

  if (pathname === '/api/v1/accounts/joint-candidates') {
    return { candidates: [] };
  }

  if (pathname.startsWith('/api/v1/accounts/') && pathname.endsWith('/amortization')) {
    const acctId = decodeURIComponent(pathname.split('/')[4] ?? 'demo-acc-mortgage');
    const acct = DEMO_ACCOUNTS.find((a) => a.id === acctId) ?? DEMO_ACCOUNTS.find((a) => a.is_liability) ?? DEMO_ACCOUNTS[0]!;
    const aprBps = Number(params.get('apr_bps') ?? String(acct.liability_detail?.apr_bps ?? 625));
    const termMonths = Number(params.get('term_months') ?? '360');
    const extraMinor = Number(params.get('extra_monthly_minor') ?? '0');
    return computeDemoLoanAmortization(
      acct.id,
      Math.abs(acct.current_balance_minor),
      Number.isFinite(aprBps) ? aprBps : 625,
      Number.isFinite(termMonths) && termMonths > 0 ? termMonths : 360,
      Number.isFinite(extraMinor) && extraMinor >= 0 ? extraMinor : 0,
    );
  }

  if (pathname.startsWith('/api/v1/accounts/') && pathname.endsWith('/snapshots')) {
    const acctId = pathname.split('/')[4] ?? 'demo-acc-checking';
    const acct = DEMO_ACCOUNTS.find((a) => a.id === acctId) ?? DEMO_ACCOUNTS[0]!;
    return {
      account_id: acct.id,
      account_name: acct.name,
      snapshots: [
        { id: 'demo-snap-1', snapshot_date: isoDateOffset(-30), balance_minor: Math.round(acct.current_balance_minor * 0.96), source: 'plaid_sync' },
        { id: 'demo-snap-2', snapshot_date: isoDateOffset(0), balance_minor: acct.current_balance_minor, source: 'plaid_sync' },
      ],
    };
  }

  if (pathname === '/api/v1/connections') {
    const connections: ConnectionDTO[] = [
      { id: 'demo-conn-chase', institution_id: 'chase', connector_type: 'plaid', display_name: 'Chase', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
      { id: 'demo-conn-sfcu', institution_id: 'stanford_fcu', connector_type: 'plaid', display_name: 'Stanford FCU', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
      { id: 'demo-conn-schwab', institution_id: 'schwab', connector_type: 'plaid', display_name: 'Charles Schwab', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 1 },
      { id: 'demo-conn-vanguard', institution_id: 'vanguard', connector_type: 'plaid', display_name: 'Vanguard', status: 'healthy', last_synced_at: new Date().toISOString(), account_count: 2 },
    ];
    return { connections };
  }

  if (pathname === '/api/v1/connectors/catalog') {
    return {
      institutions: [
        { institution_id: 'chase', display_name: 'Chase', monogram_key: 'chase', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload CSV/PDF.' },
        { institution_id: 'schwab', display_name: 'Charles Schwab', monogram_key: 'schwab', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload brokerage PDF.' },
        { institution_id: 'vanguard', display_name: 'Vanguard', monogram_key: 'vanguard', tier_a_modes: ['plaid'], export_instructions: 'Connect via Plaid Link or upload 401(k) statement.' },
      ],
    };
  }

  if (pathname === '/api/v1/plaid/config') {
    return { configured: false, env: 'sandbox', item_count: 4, max_trial_items: 10 };
  }

  if (pathname === '/api/v1/inbox/config') {
    return { enabled: false, watch_dir: '~/FinInbox', last_scanned_at: null };
  }

  if (pathname === '/api/v1/inbox/pending') {
    return { items: [] };
  }

  if (pathname === '/api/v1/portfolio/summary') {
    return buildPortfolioSummary(scope);
  }

  if (pathname === '/api/v1/portfolio/holdings') {
    const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    return { holdings: DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id)) };
  }

  if (pathname === '/api/v1/portfolio/performance') {
    const summary = buildPortfolioSummary(scope);
    const scopeAcctIds = new Set(getScopeAccounts(scope).map((a) => a.id));
    const holdings = DEMO_HOLDINGS.filter((h) => scopeAcctIds.has(h.account_id));
    const movers = holdings
      .map((h) => ({
        symbol: h.symbol,
        name: h.name,
        market_value_minor: h.market_value_minor,
        unrealized_gain_minor: h.unrealized_gain_minor,
        unrealized_gain_bps: h.unrealized_gain_bps ?? 0,
      }))
      .sort((a, b) => (b.unrealized_gain_bps ?? 0) - (a.unrealized_gain_bps ?? 0));
    const res: PortfolioPerformanceResponse = {
      scope,
      total_market_value_minor: summary.total_value_minor,
      total_cost_basis_minor: summary.total_cost_basis_minor,
      unrealized_gain_minor: summary.unrealized_gain_minor,
      unrealized_gain_bps: summary.unrealized_gain_bps ?? 0,
      has_stale_quotes: false,
      quote_as_of: new Date().toISOString(),
      by_asset_class: summary.by_asset_class,
      by_account_class: summary.by_account_class,
      top_gainers: movers.slice(0, 4),
      top_losers: [],
    };
    return res;
  }

  if (pathname === '/api/v1/portfolio/growth-inflows') {
    return {
      scope,
      total_beginning_value_minor: 98_400_000,
      total_net_contributions_minor: 11_200_000,
      total_organic_growth_minor: 15_900_000,
      total_dividends_minor: 1_250_000,
      total_ending_value_minor: 126_750_000,
      weighted_growth_bps: 1615,
      statements: [],
    };
  }

  if (pathname === '/api/v1/portfolio/analytics') {
    const res: PortfolioQuantAnalytics = {
      scope,
      twrr_bps: 1485,
      xirr_bps: 1542,
      has_sufficient_history: true,
      spy_return_bps: demoState.strictOfflineMode ? null : 1410,
      vti_return_bps: demoState.strictOfflineMode ? null : 1395,
      projected_annual_dividend_minor: 1_965_000,
      portfolio_yield_bps: 155,
      tlh_opportunities: [
        {
          symbol: 'VXUS',
          account_id: 'demo-acc-taxable',
          account_name: 'Schwab Joint Brokerage',
          unrealized_loss_minor: 245_000,
          est_tax_savings_minor: 90_650,
          wash_sale_risk: false,
          wash_sale_reason: null,
        },
        {
          symbol: 'BND',
          account_id: 'demo-acc-taxable',
          account_name: 'Schwab Joint Brokerage',
          unrealized_loss_minor: 168_000,
          est_tax_savings_minor: 62_160,
          wash_sale_risk: true,
          wash_sale_reason: 'Recent purchase in Vanguard 401(k) — Jordan within 30-day wash-sale window',
        },
      ],
    };
    return res;
  }


  return DEMO_NOT_HANDLED;
}
