import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import {
  NetWorthChart,
  computeNetWorthYDomain,
  formatNetWorthAxisTick,
  formatNetWorthTooltipDate,
} from '../NetWorthChart';
import { OverviewPage } from '../../../features/overview/OverviewPage';
import { SyncHealthBadge } from '../../ui/SyncHealthBadge';
import { useUiStore } from '../../../stores/ui-store';
import { buildSankeyGraph, computeSankeyLabelLayouts, type SankeyLinkDatum, type SankeyNodeDatum } from '../sankey/sankeyHelpers';

describe('v2.26.0 NetWorthChart Dynamic Y-Axis, Intraday Ticks & Overview 1D Badge', () => {
  let origRO: typeof globalThis.ResizeObserver;

  beforeEach(() => {
    origRO = globalThis.ResizeObserver;
    globalThis.ResizeObserver = class {
      observe() {}
      unobserve() {}
      disconnect() {}
    };
  });

  afterEach(() => {
    globalThis.ResizeObserver = origRO;
    vi.restoreAllMocks();
  });

  it('computes tight non-zero Y-axis domain on high-NW 1D data and formats 1D/1W intraday ticks', () => {
    const domain1D = computeNetWorthYDomain([350_000_000, 350_450_000, 351_000_000], '1D');
      expect(domain1D[0]).toBeGreaterThan(349_000_000);
      expect(domain1D[1]).toBeLessThan(352_000_000);

      const domain1Y = computeNetWorthYDomain([350_000_000, 351_000_000], '1Y');
      expect(Number(domain1Y[1]) - Number(domain1Y[0])).toBeGreaterThan(
        Number(domain1D[1]) - Number(domain1D[0]),
      );

      expect(formatNetWorthAxisTick('2026-11-29T10:30:00', '1D')).toBe('10:30 AM');
      expect(formatNetWorthAxisTick('2026-11-28T14:00:00', '1W')).toBe('Nov 28 2p');
      expect(formatNetWorthTooltipDate('2026-11-29T10:30:00')).toBe('Nov 29, 2026 · 10:30 AM');

      const onSelectPoint = vi.fn();
      const onSelectDate = vi.fn();
      const { container } = render(
        <NetWorthChart
          range="1D"
          points={[
            {
              date: '2026-11-29T09:30:00',
              assets_minor: 350_000_000,
              liabilities_minor: 0,
              net_worth_minor: 350_000_000,
              has_stale_accounts: false,
            },
            {
              date: '2026-11-29T10:30:00',
              assets_minor: 351_000_000,
              liabilities_minor: 0,
              net_worth_minor: 351_000_000,
              has_stale_accounts: false,
            },
          ]}
          showAssetsDebt={false}
          onSelectPoint={onSelectPoint}
          onSelectDate={onSelectDate}
        />,
      );

      const chartImg = container.querySelector('[role="img"]');
      expect(chartImg).toHaveAttribute('data-y-domain', `${domain1D[0]},${domain1D[1]}`);

      fireEvent.click(screen.getByText('Table view'));
      fireEvent.click(screen.getByText('Nov 29, 2026 · 10:30 AM'));
      expect(onSelectPoint).toHaveBeenCalledTimes(1);
      expect(onSelectPoint.mock.calls[0]?.[0]?.date).toBe('2026-11-29T10:30:00');
      expect(onSelectDate).toHaveBeenCalledWith('2026-11-29T10:30:00');
  });

  it('shows only realtime Today badge on OverviewPage in 1D range and keeps both badges on 1W/1Y', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            net_worth_minor: 351_000_000,
            assets_minor: 355_000_000,
            liabilities_minor: 4_000_000,
            day_change_minor: 145_000,
            day_change_bps: 41,
            live_priced_count: 2,
            untracked_accounts: [],
            crash_anomalies: [],
            accounts: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            assets_minor: 355_000_000,
            liabilities_minor: 4_000_000,
            net_worth_minor: 351_000_000,
            delta_30d_minor: 500_000,
            as_of: '2026-11-29T16:00:00Z',
            account_count: 2,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/history')) {
        const rangeMatch = /range=([^&]+)/.exec(url);
        const activeRange = rangeMatch?.[1] ?? '1Y';
        return new Response(
          JSON.stringify({
            scope: 'household',
            range: activeRange,
            current_net_worth_minor: 351_000_000,
            period_start_net_worth_minor: 350_000_000,
            period_change_minor: 145_000,
            period_change_bps: 41,
            points: [
              {
                date: activeRange === '1D' ? '2026-11-29T09:30:00' : '2026-11-01',
                assets_minor: 354_000_000,
                liabilities_minor: 4_000_000,
                net_worth_minor: 350_000_000,
                has_stale_accounts: false,
              },
              {
                date: activeRange === '1D' ? '2026-11-29T16:00:00' : '2026-11-29',
                assets_minor: 355_000_000,
                liabilities_minor: 4_000_000,
                net_worth_minor: 351_000_000,
                has_stale_accounts: false,
              },
            ],
            projected_points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={qc}>
        <OverviewPage onNavigate={vi.fn()} />
      </QueryClientProvider>,
    );

    // Default 1Y shows both period-change-badge and Today badge
    expect(await screen.findByTestId('realtime-day-change-badge')).toHaveTextContent('Today');
    expect(await screen.findByTestId('period-change-badge')).toHaveTextContent('(1Y)');

    // First range button renders as "Today" (while keeping API range=1D)
    const rangeSelector = screen.getByTestId('net-worth-range-selector');
    const rangeButtons = rangeSelector.querySelectorAll('button');
    expect(rangeButtons[0]).toHaveTextContent('Today');

    // Switching to Today keeps Today badge and hides duplicate (1D) period-change badge
    fireEvent.click(screen.getByRole('button', { name: 'Today' }));
    await waitFor(() => {
      expect(screen.queryByTestId('period-change-badge')).toBeNull();
    });
    expect(screen.getByTestId('realtime-day-change-badge')).toHaveTextContent('Today');

    // Switching to 1W restores both badges
    fireEvent.click(screen.getByRole('button', { name: '1W' }));
    expect(await screen.findByTestId('period-change-badge')).toHaveTextContent('(1W)');
    expect(screen.getByTestId('realtime-day-change-badge')).toHaveTextContent('Today');
  });

  it('v2.26.3: preserves previous chart via keepPreviousData without empty flash on Today switch and prefetches sibling ranges', async () => {
    useUiStore.setState({ privacyMode: false, scope: 'household' });

    const requestedRanges: string[] = [];
    const deferred1D: { resolve: ((res: Response) => void) | null } = { resolve: null };
    const points1Y = [
      {
        date: '2025-11-29',
        assets_minor: 280_000_000,
        liabilities_minor: 4_000_000,
        net_worth_minor: 276_000_000,
        has_stale_accounts: false,
      },
      {
        date: '2026-11-29',
        assets_minor: 355_000_000,
        liabilities_minor: 4_000_000,
        net_worth_minor: 351_000_000,
        has_stale_accounts: false,
      },
    ];
    const points1D = [
      {
        date: '2026-11-29T09:30:00',
        assets_minor: 354_500_000,
        liabilities_minor: 4_000_000,
        net_worth_minor: 350_500_000,
        has_stale_accounts: false,
      },
      {
        date: '2026-11-29T16:00:00',
        assets_minor: 355_000_000,
        liabilities_minor: 4_000_000,
        net_worth_minor: 351_000_000,
        has_stale_accounts: false,
      },
    ];

    vi.spyOn(globalThis, 'fetch').mockImplementation(async (input) => {
      const url = typeof input === 'string' ? input : input instanceof URL ? input.toString() : input.url;
      if (url.includes('/api/v1/net-worth/realtime')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            net_worth_minor: 351_000_000,
            assets_minor: 355_000_000,
            liabilities_minor: 4_000_000,
            day_change_minor: 50_000,
            day_change_bps: 14,
            live_priced_count: 1,
            untracked_accounts: [],
            crash_anomalies: [],
            accounts: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/summary')) {
        return new Response(
          JSON.stringify({
            scope: 'household',
            currency: 'USD',
            assets_minor: 355_000_000,
            liabilities_minor: 4_000_000,
            net_worth_minor: 351_000_000,
            delta_30d_minor: 500_000,
            as_of: '2026-11-29T16:00:00Z',
            account_count: 1,
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/history')) {
        const activeRange = /range=([^&]+)/.exec(url)?.[1] ?? '1Y';
        requestedRanges.push(activeRange);
        if (activeRange === '1D') {
          return new Promise<Response>((resolve) => {
            deferred1D.resolve = resolve;
          });
        }
        return new Response(
          JSON.stringify({
            scope: 'household',
            range: activeRange,
            current_net_worth_minor: 351_000_000,
            period_start_net_worth_minor: 276_000_000,
            period_change_minor: 75_000_000,
            period_change_bps: 2717,
            points: points1Y,
            projected_points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/net-worth/breakdown')) {
        requestedRanges.push(url);
        return new Response(
          JSON.stringify({
            date: '2026-11-29T16:00:00',
            scope: 'household',
            assets_minor: 355_000_000,
            liabilities_minor: 4_000_000,
            net_worth_minor: 351_000_000,
            today_net_worth_minor: 351_000_000,
            delta_vs_today_minor: 0,
            accounts: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        );
      }
      if (url.includes('/api/v1/accounts')) {
        return new Response(JSON.stringify({ scope: 'household', accounts: [] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        });
      }
      return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } });
    });

    const qc = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    try {
      const { container } = render(
        <QueryClientProvider client={qc}>
          <OverviewPage onNavigate={vi.fn()} />
        </QueryClientProvider>,
      );

      expect(await screen.findByTestId('period-change-badge')).toHaveTextContent('(1Y)');
      await waitFor(() => {
        for (const r of ['1D', '1W', '1M', '3M', '5Y', 'ALL']) {
          expect(requestedRanges).toContain(r);
        }
      });

      const expected1YDomain = computeNetWorthYDomain([276_000_000, 351_000_000], '1Y');
      const expected1DDomain = computeNetWorthYDomain([350_500_000, 351_000_000], '1D');

      await waitFor(() => {
        expect(container.querySelector('[role="img"]')).toHaveAttribute(
          'data-y-domain',
          `${expected1YDomain[0]},${expected1YDomain[1]}`,
        );
      });

      // Switch to Today while 1D fetch is still pending: keepPreviousData prevents empty-state flash
      fireEvent.click(screen.getByRole('button', { name: 'Today' }));
      expect(screen.queryByText(/Add an account or import a statement/)).toBeNull();
      expect(container.querySelector('[role="img"]')).toHaveAttribute(
        'data-y-domain',
        `${expected1YDomain[0]},${expected1YDomain[1]}`,
      );

      // Resolve 1D response and verify chart transitions smoothly to 1D Y-domain
      deferred1D.resolve?.(
        new Response(
          JSON.stringify({
            scope: 'household',
            range: '1D',
            current_net_worth_minor: 351_000_000,
            period_start_net_worth_minor: 350_500_000,
            period_change_minor: 50_000,
            period_change_bps: 14,
            points: points1D,
            projected_points: [],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        ),
      );

      await waitFor(() => {
        expect(container.querySelector('[role="img"]')).toHaveAttribute(
          'data-y-domain',
          `${expected1DDomain[0]},${expected1DDomain[1]}`,
        );
      });

      // Selecting an intraday point sends exact encoded timestamp and formats breakdown header
      fireEvent.click(screen.getByText('Table view'));
      fireEvent.click(screen.getByText('Nov 29, 2026 · 4:00 PM'));
      const breakdown = await screen.findByTestId('nw-date-breakdown');
      expect(breakdown).toHaveTextContent('Net Worth Breakdown · Nov 29, 2026 · 4:00 PM');
      await waitFor(() => {
        expect(
          requestedRanges.some((u) => u.includes('date=2026-11-29T16%3A00%3A00')),
        ).toBe(true);
      });
    } finally {
      qc.clear();
    }
  });

  it('keeps NetWorthChart line solid and continuous when stale accounts exist and displays stale pill', async () => {
    const { container } = render(
      <NetWorthChart
        range="1M"
        points={[
          {
            date: '2026-11-01',
            net_worth_minor: 240_000_00,
            assets_minor: 290_000_00,
            liabilities_minor: 50_000_00,
            has_stale_accounts: true,
          },
          {
            date: '2026-11-15',
            net_worth_minor: 245_000_00,
            assets_minor: 295_000_00,
            liabilities_minor: 50_000_00,
            has_stale_accounts: true,
          },
          {
            date: '2026-12-01',
            net_worth_minor: 250_000_00,
            assets_minor: 300_000_00,
            liabilities_minor: 50_000_00,
            has_stale_accounts: true,
          },
        ]}
        showAssetsDebt={false}
      />,
    );

    expect(await screen.findByTestId('networth-stale-pill')).toHaveTextContent(
      'Some accounts pending refresh',
    );
    const areaCurve = container.querySelector('.recharts-area-curve');
    if (areaCurve) {
      expect(areaCurve.getAttribute('stroke-dasharray')).toBeNull();
    }
  });

  it('prevents vertical label overlaps and truncates long names on dense multi-level Sankey drill-downs', () => {
    const rawNodes: SankeyNodeDatum[] = [
      {
        id: 'gross',
        name: 'Household Gross Pay & Vesting',
        level: 0,
        color: '#10B981',
        isDrillable: true,
        pctOfIncomeBps: 10000,
      },
      {
        id: 'spend',
        name: 'Monthly Living Expenses Pool',
        level: 1,
        color: '#F59E0B',
        isDrillable: true,
        pctOfIncomeBps: 10000,
      },
      ...Array.from({ length: 12 }, (_, idx) => ({
        id: `leaf-${idx}`,
        name: `Very Long Category Label Number ${idx + 1} With Extra Subcategory Detail`,
        level: 2,
        color: '#EA580C',
        isDrillable: false,
        pctOfIncomeBps: 800,
      })),
    ];
    const rawLinks: SankeyLinkDatum[] = [
      { source: 0, target: 1, value: 1200000 },
      ...Array.from({ length: 12 }, (_, idx) => ({
        source: 1,
        target: idx + 2,
        value: (12 - idx) * 15000,
      })),
    ];

    const graph = buildSankeyGraph(rawNodes, rawLinks, 720);
    const layouts = computeSankeyLabelLayouts(graph.nodes, graph.chartWidth, graph.svgHeight);
    expect(layouts.size).toBe(rawNodes.length);

    const visibleIntervals: Array<[number, number]> = [];
    let truncatedCount = 0;
    for (let idx = 0; idx < 12; idx += 1) {
      const layout = layouts.get(`leaf-${idx}`);
      expect(layout).toBeDefined();
      if (layout && !layout.hidden) {
        const halfH = (layout.compact ? 18 : 30) / 2;
        const top = layout.y - halfH;
        const bottom = layout.y + halfH;
        for (const [pTop, pBot] of visibleIntervals) {
          expect(top < pBot && bottom > pTop).toBe(false);
        }
        visibleIntervals.push([top, bottom]);
      }
      if (layout?.displayName.endsWith('…')) {
        truncatedCount += 1;
      }
    }
    expect(visibleIntervals.length).toBeGreaterThan(0);
    expect(truncatedCount).toBe(12);
  });

  it('keeps all 5 rightmost skewed Sankey leaves visible with zero horizontal or vertical column overlap', () => {
    const rawNodes: SankeyNodeDatum[] = [
      { id: 'rsu', name: 'RSU / Equity Vesting', level: 0, color: '#8B5CF6', isDrillable: false, pctOfIncomeBps: 2330 },
      { id: 'sal', name: 'Salary & Payroll', level: 0, color: '#10B981', isDrillable: false, pctOfIncomeBps: 640 },
      { id: 'ret', name: 'Payroll Retirement & HSA', level: 0, color: '#059669', isDrillable: true, pctOfIncomeBps: 520 },
      { id: 'inc', name: 'Total Income', level: 1, color: '#047857', isDrillable: false, pctOfIncomeBps: 3490 },
      { id: 'prev', name: 'From Existing Savings', level: 1, color: '#0EA5E9', isDrillable: false, pctOfIncomeBps: 6520 },
      { id: 'avail', name: 'Total Cash Available', level: 2, color: '#0284C7', isDrillable: false, pctOfIncomeBps: 10000 },
      { id: 'inv', name: 'Investments & Savings', level: 3, color: '#1D4ED8', isDrillable: true, pctOfIncomeBps: 9770 },
      { id: 'exp', name: 'Total Expenses', level: 3, color: '#EA580C', isDrillable: true, pctOfIncomeBps: 230 },
      { id: 'goog', name: 'GOOG RSU', level: 4, color: '#7C3AED', isDrillable: false, pctOfIncomeBps: 8110 },
      { id: 'ind', name: 'Individual', level: 4, color: '#8B5CF6', isDrillable: false, pctOfIncomeBps: 640 },
      { id: 'rh', name: 'Mrinal Robinhood Brokerage', level: 4, color: '#8B5CF6', isDrillable: false, pctOfIncomeBps: 500 },
      { id: 'k401', name: 'Mrinal Roth 401k', level: 4, color: '#8B5CF6', isDrillable: true, pctOfIncomeBps: 470 },
      { id: 'hys', name: 'Ally High-Yield Savings', level: 4, color: '#8B5CF6', isDrillable: false, pctOfIncomeBps: 50 },
    ];
    const rawLinks: SankeyLinkDatum[] = [
      { source: 0, target: 3, value: 3268200 },
      { source: 1, target: 3, value: 892200 },
      { source: 2, target: 3, value: 729300 },
      { source: 3, target: 5, value: 4889900 },
      { source: 4, target: 5, value: 9140400 },
      { source: 5, target: 6, value: 13713800 },
      { source: 5, target: 7, value: 316500 },
      { source: 6, target: 8, value: 11382700 },
      { source: 6, target: 9, value: 900000 },
      { source: 6, target: 10, value: 701700 },
      { source: 6, target: 11, value: 654500 },
      { source: 6, target: 12, value: 69900 },
    ];

    const graph = buildSankeyGraph(rawNodes, rawLinks, 1080);
    const layouts = computeSankeyLabelLayouts(graph.nodes, graph.chartWidth, graph.svgHeight);

    const minX0ByLevel = new Map<number, number>();
    for (const node of graph.nodes) {
      const lvl = node.level ?? 0;
      const cur = minX0ByLevel.get(lvl) ?? Infinity;
      minX0ByLevel.set(lvl, Math.min(cur, node.x0 ?? 0));
    }

    // Zero horizontal column collisions
    for (const node of graph.nodes) {
      const layout = layouts.get(node.id)!;
      expect(layout.textAnchor).toBe('start');
      const nextX0 = minX0ByLevel.get((node.level ?? 0) + 1);
      if (nextX0 !== undefined) {
        expect(layout.x + layout.maxWidth).toBeLessThanOrEqual(nextX0);
      } else {
        expect(layout.x + layout.maxWidth).toBeLessThanOrEqual(graph.chartWidth);
      }
    }

    // All 5 rightmost skewed leaves remain visible with zero vertical overlap
    const leafLayouts = ['goog', 'ind', 'rh', 'k401', 'hys']
      .map((id) => layouts.get(id)!)
      .sort((a, b) => a.y - b.y);
    expect(leafLayouts.every((l) => !l.hidden)).toBe(true);
    for (let i = 1; i < leafLayouts.length; i += 1) {
      const prev = leafLayouts[i - 1]!;
      const curr = leafLayouts[i]!;
      const prevBot = prev.y + (prev.compact ? 10 : 17);
      const currTop = curr.y - (curr.compact ? 10 : 17);
      expect(currTop).toBeGreaterThanOrEqual(prevBot);
    }
  });

  it('SyncHealthBadge honors isStale flag across fresh and manual health states', () => {
    const tenDaysAgo = new Date(Date.now() - 10 * 86_400_000).toISOString();
    const { rerender, container } = render(
      <SyncHealthBadge health="fresh" lastSyncedAt={tenDaysAgo} isStale={true} />,
    );
    expect(container).toHaveTextContent(/^Stale · /);

    rerender(<SyncHealthBadge health="manual" lastSyncedAt={tenDaysAgo} isStale={true} />);
    expect(container).toHaveTextContent(/^Manual · Stale · /);

    rerender(<SyncHealthBadge health="fresh" lastSyncedAt={tenDaysAgo} isStale={false} />);
    expect(container).toHaveTextContent(/^Synced /);
  });
});
