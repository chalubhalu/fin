import { useState } from 'react';
import { describe, expect, it } from 'vitest';
import { fireEvent, render, screen } from '@testing-library/react';
import { buildHoldingsGaugeBuckets, SemiCircleGauge } from '../SemiCircleGauge';
import type { GaugeAllocationBucket } from '../../../types/api';

describe('v3.15.1 SemiCircleGauge duplicate-key aggregation & toggle cleanup', () => {
  it('aggregates duplicate ticker symbols across multiple accounts into unique keys with summed values', () => {
    const { buckets, totalMinor } = buildHoldingsGaugeBuckets([
      { symbol: 'voo', name: 'Vanguard S&P 500', market_value_minor: 10_000_000 },
      { symbol: 'VOO', name: 'Vanguard S&P 500', market_value_minor: 6_000_000 },
      { symbol: ' VOO ', name: 'Vanguard S&P 500', market_value_minor: 4_000_000 },
      { symbol: 'AAPL', name: 'Apple Inc', market_value_minor: 5_000_000 },
      { symbol: 'aapl', name: 'Apple Inc', market_value_minor: 3_000_000 },
      { symbol: '', name: 'Treasury Money Market', market_value_minor: 2_000_000 },
      { symbol: '', name: 'Treasury Money Market', market_value_minor: 1_000_000 },
    ]);

    expect(totalMinor).toBe(31_000_000);
    expect(buckets).toHaveLength(3);
    expect(new Set(buckets.map((b) => b.key)).size).toBe(buckets.length);

    expect(buckets[0]).toMatchObject({
      key: 'holding:VOO',
      label: 'VOO',
      value_minor: 20_000_000,
    });
    expect(buckets[1]).toMatchObject({
      key: 'holding:AAPL',
      label: 'AAPL',
      value_minor: 8_000_000,
    });
    expect(buckets[2]).toMatchObject({
      key: 'holding-name:2',
      label: 'Treasury Money Ma…',
      value_minor: 3_000_000,
    });
  });

  it('never orphans VOO rows when toggling Holdings <-> Asset Type repeatedly (including raw duplicate keys)', () => {
    const assetBuckets: GaugeAllocationBucket[] = [
      { key: 'etf', label: 'ETF', value_minor: 20_000_000, pct_bps: 7143, color: 'var(--chart-1)' },
      { key: 'equity', label: 'Equity', value_minor: 8_000_000, pct_bps: 2857, color: 'var(--chart-2)' },
    ];
    const holdingsFromApi = buildHoldingsGaugeBuckets([
      { symbol: 'VOO', market_value_minor: 10_000_000 },
      { symbol: 'VOO', market_value_minor: 6_000_000 },
      { symbol: 'VOO', market_value_minor: 4_000_000 },
      { symbol: 'AAPL', market_value_minor: 8_000_000 },
    ]).buckets;

    // Also include a raw duplicate-key array to ensure SemiCircleGaugeImpl composite keys prevent orphaning
    const rawDuplicateBuckets: GaugeAllocationBucket[] = [
      { key: 'VOO', label: 'VOO', value_minor: 10_000_000, pct_bps: 3571, color: 'var(--chart-1)' },
      { key: 'VOO', label: 'VOO', value_minor: 10_000_000, pct_bps: 3571, color: 'var(--chart-2)' },
      { key: 'AAPL', label: 'AAPL', value_minor: 8_000_000, pct_bps: 2858, color: 'var(--chart-3)' },
    ];

    function ToggleHarness({ useRawDuplicates = false }: { useRawDuplicates?: boolean }) {
      const [lens, setLens] = useState<'asset' | 'holdings'>('asset');
      const activeBuckets =
        lens === 'asset'
          ? assetBuckets
          : useRawDuplicates
            ? rawDuplicateBuckets
            : holdingsFromApi;
      return (
        <div>
          <button
            type="button"
            data-testid="toggle-lens"
            onClick={() => setLens((v) => (v === 'asset' ? 'holdings' : 'asset'))}
          >
            {lens}
          </button>
          <SemiCircleGauge
            title="Allocation"
            buckets={activeBuckets}
            totalMinor={28_000_000}
            testId="alloc-gauge"
          />
        </div>
      );
    }

    const { rerender } = render(<ToggleHarness />);
    const gauge = screen.getByTestId('alloc-gauge');
    const toggle = screen.getByTestId('toggle-lens');

    for (let i = 0; i < 4; i++) {
      expect(gauge).toHaveTextContent('ETF');
      expect(gauge).toHaveTextContent('Equity');
      expect(gauge).not.toHaveTextContent('VOO');

      fireEvent.click(toggle);
      expect(gauge).toHaveTextContent('VOO');
      expect(gauge).toHaveTextContent('AAPL');
      expect(gauge).not.toHaveTextContent('ETF');

      fireEvent.click(toggle);
      expect(gauge).not.toHaveTextContent('VOO');
      expect(gauge).toHaveTextContent('ETF');
    }

    // Re-test with raw duplicate-key buckets passed directly to SemiCircleGaugeImpl
    rerender(<ToggleHarness useRawDuplicates />);
    for (let i = 0; i < 3; i++) {
      fireEvent.click(toggle);
      expect(gauge).toHaveTextContent('VOO');
      fireEvent.click(toggle);
      expect(gauge).not.toHaveTextContent('VOO');
      expect(gauge).toHaveTextContent('ETF');
      expect(gauge).toHaveTextContent('Equity');
    }
  });
});
