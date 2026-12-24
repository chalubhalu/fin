import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from 'react';
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { ChevronDown, Flag, Pencil, Plus, ShieldCheck, Sliders, Trash2, TrendingUp, Users } from 'lucide-react';
import { apiRequest } from '../../lib/api-client';
import {
  ForecastResponseSchema,
  MilestonesListResponseSchema,
  MonteCarloResponseSchema,
  ProjectionAssumptionsResponseSchema,
  type ForecastPoint,
  type ForecastResponse,
  type MonteCarloBand,
  type MonteCarloP90Strategy,
  type MonteCarloResponse,
} from '../../types/api';
import { useUiStore } from '../../stores/ui-store';
import { SensitiveValue } from '../../components/ui/SensitiveValue';
import { InfoTooltip } from '../../components/ui/InfoTooltip';
import { Button } from '../../components/ui/Button';
import { CurrencyInput, formatCurrencyInputDisplay } from '../../components/ui/CurrencyInput';
import { NumberInput } from '../../components/ui/NumberInput';
import { TextInput } from '../../components/ui/TextInput';
import { Select } from '../../components/ui/Select';
import { SegmentedControl } from '../../components/ui/SegmentedControl';
import {
  formatBpsPercent,
  formatMinorCompact,
  formatMinorMoney,
  formatMinorToInputString,
  parseAmountToMinor,
} from '../../lib/money';
import type { NavRoute } from '../../components/layout/AppShell';
import { AnnualGoalsTab } from './AnnualGoalsTab';
import { InsuranceEstateTab } from './InsuranceEstateTab';
import {
  AddMilestoneModal,
  type MilestoneCategory,
  type MilestoneCreatePayload,
} from './AddMilestoneModal';

const StrategiesPage = lazy(() =>
  import('../strategies/StrategiesPage').then((m) => ({ default: m.StrategiesPage })),
);
const CreditPage = lazy(() =>
  import('../credit/CreditPage').then((m) => ({ default: m.CreditPage })),
);

export type PlanWorkspaceTab = 'forecast' | 'strategies' | 'credit';

export function formatOrdinal(n: number): string {
  const abs = Math.abs(Math.trunc(n));
  const mod100 = abs % 100;
  if (mod100 >= 11 && mod100 <= 13) return `${n}th`;
  switch (abs % 10) {
    case 1:
      return `${n}st`;
    case 2:
      return `${n}nd`;
    case 3:
      return `${n}rd`;
    default:
      return `${n}th`;
  }
}

const P90_CATEGORY_LABELS: Record<string, string> = {
  compounding: 'Compounding',
  tax_efficiency: 'Tax Efficiency',
  allocation: 'Allocation',
  savings_rate: 'Savings Rate',
  risk: 'Risk Guardrail',
};

function buildFallbackP90Strategies(mc: MonteCarloResponse): MonteCarloP90Strategy[] {
  const dripOff = mc.reinvest_dividends === false;
  return [
    dripOff
      ? {
          id: 'p90-enable-drip',
          title: 'Enable Dividend Reinvestment (DRIP)',
          category: 'compounding',
          impact_label: '+1.50%/yr compounding',
          rationale:
            'Reinvesting dividends rather than taking cash payouts keeps full equity exposure compounding across market cycles.',
          advisor_prompt:
            'How much does enabling DRIP across my taxable and retirement accounts add to my 25-year P50 and P90 net worth?',
        }
      : {
          id: 'p90-mega-backdoor',
          title: 'Maximize Tax-Advantaged Mega Backdoor Roth',
          category: 'tax_efficiency',
          impact_label: '+Tax-free growth',
          rationale:
            'Sheltering surplus savings inside after-tax 401(k) → Roth conversions eliminates annual dividend tax drag on long-horizon compounding.',
          advisor_prompt:
            'Evaluate whether my household can capture additional after-tax 401(k) Mega Backdoor Roth space to push toward P90 outcomes.',
        },
    {
      id: 'p90-equity-tilt',
      title: 'Maintain Disciplined Equity Growth Tilt & Rebalance',
      category: 'allocation',
      impact_label: 'Capture upside tail',
      rationale:
        'Staying invested in low-cost broad equities while rebalancing into drawdowns captures right-tail P90 compounding without market timing.',
      advisor_prompt:
        'Review my current asset allocation and cash drag — what rebalancing adjustments improve my expected long-term return without excessive downside?',
    },
    {
      id: 'p90-savings-rate',
      title: 'Direct Bonus & RSU Vests to Automated Investments',
      category: 'savings_rate',
      impact_label: '+Savings velocity',
      rationale:
        'Routing supplemental income and tax refunds straight into diversified index ETFs accelerates early-decade principal accumulation.',
      advisor_prompt:
        'Model how investing an extra $1,000/month from RSU vests or bonuses shifts my P50 and P90 trajectory.',
    },
    {
      id: 'p90-sequence-risk',
      title: 'Hold 3–6 Months Cash Buffer to Prevent Forced Selling',
      category: 'risk',
      impact_label: 'Protect downside',
      rationale:
        'A dedicated HYSA/T-bill liquidity buffer lets equities recover during recessions instead of locking in P10 losses.',
      advisor_prompt:
        'Check if my current checking and HYSA liquidity buffer is right-sized to protect my portfolio from sequence-of-returns risk.',
    },
  ];
}

export function ForecastPage({
  onNavigate,
  externalTab = null,
}: {
  onNavigate?: (route: NavRoute) => void;
  externalTab?: 'strategies' | 'credit' | null;
} = {}) {
  const scope = useUiStore((s) => s.scope);
  const privacyMode = useUiStore((s) => s.privacyMode);
  const queryClient = useQueryClient();

  const [planTab, setPlanTab] = useState<PlanWorkspaceTab>(() => externalTab ?? 'forecast');
  const prevExternalTabRef = useRef<'strategies' | 'credit' | null>(externalTab);
  const [subTab, setSubTab] = useState<'forecast' | 'goals' | 'estate'>('forecast');

  useEffect(() => {
    if (externalTab) {
      setPlanTab(externalTab);
    } else if (prevExternalTabRef.current !== null) {
      setPlanTab('forecast');
    }
    prevExternalTabRef.current = externalTab;
  }, [externalTab]);
  const [assumptionsOpen, setAssumptionsOpen] = useState(false);
  const [reinvestDividends, setReinvestDividends] = useState(true);
  const [hoveredForecastPoint, setHoveredForecastPoint] = useState<ForecastPoint | null>(null);

  // Simplified Slider Assumptions state (v0.12.0)
  const [useCashflowSavings, setUseCashflowSavings] = useState(true);
  const [cashflowScenario, setCashflowScenario] = useState<'low' | 'typical' | 'high'>('typical');
  const [useUnifiedReturn, setUseUnifiedReturn] = useState(true);
  const [unifiedReturnPct, setUnifiedReturnPct] = useState(7.0);
  const [benchmarkMode, setBenchmarkMode] = useState<'portfolio' | 'spy'>('portfolio');
  const benchmarkModeRef = useRef<'portfolio' | 'spy'>('portfolio');
  benchmarkModeRef.current = benchmarkMode;
  const preSpyReturnRef = useRef<number | null>(null);
  const lastAssumptionsSigRef = useRef<string | null>(null);
  const prevScopeRef = useRef(scope);
  const [inflationPct, setInflationPct] = useState('2.5');
  const [horizonYears, setHorizonYears] = useState('30');
  const [detailedOpen, setDetailedOpen] = useState(false);
  const [breakdown10yView, setBreakdown10yView] = useState<'holdings' | 'asset_class' | null>(null);
  const [simulatedForecast, setSimulatedForecast] = useState<ForecastResponse | null>(null);
  const simTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const simRequestSeqRef = useRef(0);
  const simCacheRef = useRef<Map<string, ForecastResponse>>(new Map());
  const [accountEdits, setAccountEdits] = useState<
    Record<string, { returnPct: string; monthlyContrib: string }>
  >({});

  // Milestone modal state (v3.15.3)
  const [addModalOpen, setAddModalOpen] = useState(false);
  const [initialMilestonePreset, setInitialMilestonePreset] = useState<MilestoneCategory | null>(
    null,
  );

  // Milestone inline edit state (v0.13.0)
  const [editingMilestoneId, setEditingMilestoneId] = useState<string | null>(null);
  const [editMTitle, setEditMTitle] = useState('');
  const [editMYear, setEditMYear] = useState('');
  const [editMCategory, setEditMCategory] = useState('retirement');
  const [editMTarget, setEditMTarget] = useState('');
  const [editMPerson, setEditMPerson] = useState('');

  const forecastQuery = useQuery({
    queryKey: ['projections', 'forecast', scope],
    queryFn: () =>
      apiRequest(`/api/v1/projections/forecast?scope=${scope}`, {
        schema: ForecastResponseSchema,
      }),
  });

  const assumptionsQuery = useQuery({
    queryKey: ['projections', 'assumptions'],
    queryFn: () =>
      apiRequest('/api/v1/projections/assumptions', {
        schema: ProjectionAssumptionsResponseSchema,
      }),
  });

  const milestonesQuery = useQuery({
    queryKey: ['projections', 'milestones'],
    queryFn: () =>
      apiRequest('/api/v1/projections/milestones', {
        schema: MilestonesListResponseSchema,
      }),
  });

  const monteCarloYears = Math.min(40, Math.max(5, Number(horizonYears) || 20));
  const mcReturnBps = Math.round(unifiedReturnPct * 100);
  const mcInflationBps = Math.round(Math.max(0, Number(inflationPct) || 0) * 100);
  const monteCarloQuery = useQuery({
    queryKey: [
      'projections',
      'monte-carlo',
      scope,
      monteCarloYears,
      mcReturnBps,
      mcInflationBps,
      reinvestDividends,
      cashflowScenario,
      benchmarkMode,
    ],
    placeholderData: keepPreviousData,
    queryFn: () => {
      const params = new URLSearchParams({
        scope,
        years: String(monteCarloYears),
        return_bps: String(mcReturnBps),
        inflation_bps: String(mcInflationBps),
        reinvest_dividends: String(reinvestDividends),
        cashflow_scenario: cashflowScenario,
        benchmark_mode: benchmarkMode,
      });
      return apiRequest(`/api/v1/projections/monte-carlo?${params.toString()}`, {
        schema: MonteCarloResponseSchema,
      });
    },
  });

  useEffect(() => {
    const a = assumptionsQuery.data;
    if (!a) return;
    const sig = JSON.stringify({
      use_cashflow_savings: a.use_cashflow_savings,
      cashflow_scenario: a.cashflow_scenario,
      use_unified_return: a.use_unified_return,
      effective_unified_return_bps: a.effective_unified_return_bps ?? null,
      unified_return_bps: a.unified_return_bps,
      inflation_bps: a.inflation_bps,
      horizon_years: a.horizon_years,
      reinvest_dividends: a.reinvest_dividends ?? null,
      account_assumptions: a.account_assumptions.map((acc) => ({
        account_id: acc.account_id,
        expected_annual_return_bps: acc.expected_annual_return_bps,
        monthly_contribution_minor: acc.monthly_contribution_minor,
      })),
    });
    if (sig === lastAssumptionsSigRef.current) return;
    lastAssumptionsSigRef.current = sig;

    const nextPortfolioReturnPct = Number(
      (((a.effective_unified_return_bps ?? a.unified_return_bps)) / 100).toFixed(2),
    );
    setUseCashflowSavings(a.use_cashflow_savings);
    setCashflowScenario(a.cashflow_scenario);
    if (benchmarkModeRef.current === 'spy') {
      preSpyReturnRef.current = nextPortfolioReturnPct;
    } else {
      setUseUnifiedReturn(a.use_unified_return);
      setUnifiedReturnPct(nextPortfolioReturnPct);
    }
    setInflationPct((a.inflation_bps / 100).toFixed(2));
    setHorizonYears(String(a.horizon_years));
    if (a.reinvest_dividends !== undefined) {
      setReinvestDividends(a.reinvest_dividends);
    }
    const map: Record<string, { returnPct: string; monthlyContrib: string }> = {};
    for (const acc of a.account_assumptions) {
      map[acc.account_id] = {
        returnPct: (acc.expected_annual_return_bps / 100).toFixed(2),
        monthlyContrib: String(Math.round(acc.monthly_contribution_minor / 100)),
      };
    }
    setAccountEdits(map);
  }, [assumptionsQuery.data]);

  useEffect(() => {
    return () => {
      if (simTimerRef.current) clearTimeout(simTimerRef.current);
    };
  }, []);

  const invalidateProj = () => {
    if (simTimerRef.current) clearTimeout(simTimerRef.current);
    simRequestSeqRef.current += 1;
    simCacheRef.current.clear();
    lastAssumptionsSigRef.current = null;
    setSimulatedForecast(null);
    setHoveredForecastPoint(null);
    void queryClient.invalidateQueries({ queryKey: ['projections'] });
    void queryClient.invalidateQueries({ queryKey: ['advisor'] });
  };

  const simulateForecast = useMutation({
    mutationFn: (vars: {
      seq: number;
      cacheKey: string;
      scope: string;
      body: Record<string, unknown>;
    }) =>
      apiRequest(`/api/v1/projections/simulate?scope=${vars.scope}`, {
        method: 'POST',
        body: vars.body,
        schema: ForecastResponseSchema,
      }),
    onSuccess: (res, vars) => {
      simCacheRef.current.set(vars.cacheKey, res);
      if (vars.seq === simRequestSeqRef.current) {
        setSimulatedForecast(res);
      }
    },
  });

  const buildSimulatePayload = (overrides?: Partial<{
    useCashflowSavings: boolean;
    cashflowScenario: 'low' | 'typical' | 'high';
    useUnifiedReturn: boolean;
    unifiedReturnPct: number;
    inflationPct: string;
    horizonYears: string;
    reinvestDividends: boolean;
    benchmarkMode: 'portfolio' | 'spy';
  }>) => {
    const nextUseCf = overrides?.useCashflowSavings ?? useCashflowSavings;
    const nextScen = overrides?.cashflowScenario ?? cashflowScenario;
    const nextUseUni = overrides?.useUnifiedReturn ?? useUnifiedReturn;
    const nextRet = overrides?.unifiedReturnPct ?? unifiedReturnPct;
    const nextInf = overrides?.inflationPct ?? inflationPct;
    const nextHor = overrides?.horizonYears ?? horizonYears;
    const nextDrip = overrides?.reinvestDividends ?? reinvestDividends;
    const nextBenchmark = overrides?.benchmarkMode ?? benchmarkMode;
    return {
      use_cashflow_savings: nextUseCf,
      cashflow_scenario: nextScen,
      use_unified_return: nextUseUni,
      unified_return_bps: Math.round(nextRet * 100),
      inflation_bps: Math.round(Number(nextInf || 0) * 100),
      horizon_years: Number(nextHor || 30),
      reinvest_dividends: nextDrip,
      benchmark_mode: nextBenchmark,
    };
  };

  const triggerSimulate = (
    overrides?: Partial<{
      useCashflowSavings: boolean;
      cashflowScenario: 'low' | 'typical' | 'high';
      useUnifiedReturn: boolean;
      unifiedReturnPct: number;
      inflationPct: string;
      horizonYears: string;
      reinvestDividends: boolean;
      benchmarkMode: 'portfolio' | 'spy';
    }>,
    options?: { immediate?: boolean },
  ) => {
    if (simTimerRef.current) {
      clearTimeout(simTimerRef.current);
      simTimerRef.current = null;
    }
    const body = buildSimulatePayload(overrides);
    const cacheKey = JSON.stringify([scope, body]);
    const seq = ++simRequestSeqRef.current;

    const cached = simCacheRef.current.get(cacheKey);
    if (cached) {
      setSimulatedForecast(cached);
      return;
    }

    if (options?.immediate) {
      simulateForecast.mutate({ seq, cacheKey, scope, body });
      return;
    }

    simTimerRef.current = setTimeout(() => {
      simulateForecast.mutate({ seq, cacheKey, scope, body });
    }, 150);
  };

  useEffect(() => {
    if (prevScopeRef.current === scope) return;
    prevScopeRef.current = scope;
    if (simTimerRef.current) {
      clearTimeout(simTimerRef.current);
      simTimerRef.current = null;
    }
    simRequestSeqRef.current += 1;
    simCacheRef.current.clear();
    setSimulatedForecast(null);
    setHoveredForecastPoint(null);
    if (benchmarkModeRef.current === 'spy') {
      const spyRet = Number(
        (((forecastQuery.data?.historical_10y_model ?? assumptionsQuery.data?.historical_10y_model)?.spy_10y_return_bps ?? 1330) / 100).toFixed(2),
      );
      triggerSimulate(
        { benchmarkMode: 'spy', unifiedReturnPct: spyRet, useUnifiedReturn: true },
        { immediate: true },
      );
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [scope]);

  const saveAssumptions = useMutation({
    mutationFn: (body: unknown) =>
      apiRequest('/api/v1/projections/assumptions', {
        method: 'PUT',
        body,
        schema: ProjectionAssumptionsResponseSchema,
      }),
    onSuccess: () => invalidateProj(),
  });

  const addMilestone = useMutation({
    mutationFn: (body: MilestoneCreatePayload) =>
      apiRequest('/api/v1/projections/milestones', {
        method: 'POST',
        body,
      }),
    onSuccess: () => {
      setAddModalOpen(false);
      setInitialMilestonePreset(null);
      invalidateProj();
    },
  });

  const deleteMilestone = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/projections/milestones/${id}`, { method: 'DELETE' }),
    onSuccess: () => invalidateProj(),
  });

  const updateMilestone = useMutation({
    mutationFn: ({ id, body }: { id: string; body: unknown }) =>
      apiRequest(`/api/v1/projections/milestones/${id}`, {
        method: 'PATCH',
        body,
      }),
    onSuccess: () => {
      setEditingMilestoneId(null);
      invalidateProj();
    },
  });

  const forecast = simulatedForecast ?? forecastQuery.data;
  const historical10yModel =
    forecast?.historical_10y_model ?? assumptionsQuery.data?.historical_10y_model ?? null;
  const baseRet = historical10yModel
    ? Number(
        (
          Math.max(300, Math.min(1400, historical10yModel.weighted_return_10y_bps)) / 100
        ).toFixed(2),
      )
    : 7.0;
  const spy10yReturnPct = Number(((historical10yModel?.spy_10y_return_bps ?? 1330) / 100).toFixed(2));
  const divYieldPct =
    benchmarkMode === 'spy'
      ? (historical10yModel?.spy_dividend_yield_bps ?? 140) / 100
      : (historical10yModel?.weighted_dividend_yield_bps ?? 150) / 100;
  const switchBenchmarkMode = (next: 'portfolio' | 'spy') => {
    if (next === benchmarkMode) return;
    setHoveredForecastPoint(null);
    if (next === 'spy') {
      if (
        forecast &&
        !simulatedForecast &&
        forecastQuery.data &&
        lastAssumptionsSigRef.current !== null
      ) {
        const currentBody = buildSimulatePayload({ benchmarkMode: 'portfolio' });
        simCacheRef.current.set(JSON.stringify([scope, currentBody]), forecastQuery.data);
      }
      preSpyReturnRef.current = unifiedReturnPct;
      benchmarkModeRef.current = 'spy';
      setBenchmarkMode('spy');
      setUnifiedReturnPct(spy10yReturnPct);
      setUseUnifiedReturn(true);
      triggerSimulate(
        {
          benchmarkMode: 'spy',
          unifiedReturnPct: spy10yReturnPct,
          useUnifiedReturn: true,
        },
        { immediate: true },
      );
    } else {
      const restored = preSpyReturnRef.current ?? baseRet;
      benchmarkModeRef.current = 'portfolio';
      setBenchmarkMode('portfolio');
      setUnifiedReturnPct(restored);
      setUseUnifiedReturn(true);
      triggerSimulate(
        {
          benchmarkMode: 'portfolio',
          unifiedReturnPct: restored,
          useUnifiedReturn: true,
        },
        { immediate: true },
      );
    }
  };
  const effectiveGrowthPct = reinvestDividends
    ? unifiedReturnPct
    : Math.max(0, unifiedReturnPct - divYieldPct);

  const points = forecast?.points ?? [];
  const dataKey = 'real_net_worth_minor';

  const milestoneYears = new Map<number, string[]>();
  for (const pt of points) {
    if (pt.milestones_hit.length > 0) {
      milestoneYears.set(
        pt.year,
        pt.milestones_hit.map((m) => m.title),
      );
    }
  }

  const handleSaveAssumptions = (e: FormEvent) => {
    e.preventDefault();
    const list = (assumptionsQuery.data?.account_assumptions ?? []).map((acc) => {
      const ed = accountEdits[acc.account_id];
      return {
        account_id: acc.account_id,
        expected_annual_return_bps: Math.round(
          Number(ed?.returnPct ?? acc.expected_annual_return_bps / 100) * 100,
        ),
        monthly_contribution_minor:
          parseAmountToMinor(ed?.monthlyContrib ?? '0', 'USD') ?? 0,
      };
    });
    saveAssumptions.mutate({
      use_cashflow_savings: false,
      cashflow_scenario: cashflowScenario,
      use_unified_return: false,
      unified_return_bps: Math.round(unifiedReturnPct * 100),
      reinvest_dividends: reinvestDividends,
      inflation_bps: Math.round(Number(inflationPct || 2.5) * 100),
      horizon_years: Number(horizonYears || 30),
      account_assumptions: list,
    });
  };

  const inputCls =
    'w-full rounded-lg border px-3 py-1.5 text-xs text-slate-900 dark:text-slate-100 placeholder:text-slate-400';

  const handlePlanTabChange = (next: PlanWorkspaceTab) => {
    setPlanTab(next);
    if (next === 'strategies') onNavigate?.('strategies');
    else if (next === 'credit') onNavigate?.('credit');
    else if (externalTab) onNavigate?.('forecast');
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SegmentedControl
          ariaLabel="Plan workspace section"
          value={planTab}
          onChange={handlePlanTabChange}
          options={[
            { value: 'forecast', label: 'Forecast & Goals' },
            { value: 'strategies', label: 'Strategies' },
            { value: 'credit', label: 'Credit Rating' },
          ]}
        />

        {planTab === 'forecast' && (
          <SegmentedControl
            ariaLabel="Forecast and Goals section"
            value={subTab}
            onChange={setSubTab}
            options={[
              { value: 'forecast', label: 'Net Worth Forecast' },
              { value: 'goals', label: 'Annual Goals' },
              { value: 'estate', label: 'Insurance & Estate' },
            ]}
          />
        )}
      </div>

      {planTab === 'strategies' && (
        <Suspense fallback={<div className="min-h-[320px]" aria-busy="true" />}>
          <StrategiesPage onNavigate={onNavigate ?? (() => {})} />
        </Suspense>
      )}
      {planTab === 'credit' && (
        <Suspense fallback={<div className="min-h-[320px]" aria-busy="true" />}>
          <CreditPage />
        </Suspense>
      )}

      {planTab === 'forecast' && (
        <>
          {subTab === 'goals' && <AnnualGoalsTab scope={scope} />}
          {subTab === 'estate' && <InsuranceEstateTab scope={scope} />}

          {subTab === 'forecast' && (() => {
            const historical10y = historical10yModel;
            const lastPt = points.length > 0 ? points[points.length - 1] : null;
            const displayEndingRealMinor =
              lastPt?.real_net_worth_minor ?? forecast?.ending_real_net_worth_minor ?? 0;
            const activePoint = hoveredForecastPoint;
            const heroYear =
              activePoint?.year ??
              (forecast ? forecast.base_year + (Number(horizonYears) || forecast.horizon_years) : '—');
            const heroMinor = activePoint ? activePoint.real_net_worth_minor : displayEndingRealMinor;
            const deltaFromTodayMinor = forecast
              ? heroMinor - forecast.starting_net_worth_minor
              : 0;
            const weighted10yPct = historical10y
              ? (historical10y.weighted_return_10y_bps / 100).toFixed(1)
              : null;
            const monthlySavedMinor =
              forecast?.assumptions_summary?.effective_monthly_savings_minor ?? 0;
            const dripGainMinor = forecast?.projected_reinvested_dividends_minor ?? 0;

            return (
            <>
      {/* 1. Wealthfront-Style Top Hero + Chart (Above the Fold) */}
      <section
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <div className="space-y-1">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
              Projected Net Worth · {heroYear}{' '}
              {mcInflationBps > 0 ? "(today's dollars)" : '(nominal)'}
            </div>
            <div
              data-testid="forecast-benchmark-toggle"
              role="group"
              aria-label="Projection return benchmark"
              className="inline-flex rounded-lg border p-0.5 text-[11px] font-medium"
              style={{
                backgroundColor: 'var(--bg-surface-subtle)',
                borderColor: 'var(--border-subtle)',
              }}
            >
              <button
                type="button"
                data-testid="plan-mode-portfolio"
                aria-pressed={benchmarkMode === 'portfolio'}
                onClick={() => switchBenchmarkMode('portfolio')}
                className="px-2.5 py-1 rounded-md cursor-pointer transition-colors"
                style={
                  benchmarkMode === 'portfolio'
                    ? { backgroundColor: 'var(--bg-surface)', color: 'var(--text-primary)', boxShadow: 'var(--shadow-sm)' }
                    : { color: 'var(--text-secondary)' }
                }
              >
                Current Portfolio
              </button>
              <button
                type="button"
                data-testid="plan-mode-spy"
                aria-pressed={benchmarkMode === 'spy'}
                onClick={() => switchBenchmarkMode('spy')}
                className="px-2.5 py-1 rounded-md cursor-pointer transition-colors"
                style={
                  benchmarkMode === 'spy'
                    ? { backgroundColor: 'var(--brand-primary)', color: '#fff' }
                    : { color: 'var(--text-secondary)' }
                }
              >
                SPY
              </button>
            </div>
          </div>
          <div
            className="text-[36px] sm:text-[42px] leading-[1.08] font-bold tracking-[-0.03em] tabular-nums"
            data-testid="forecast-ending-real"
          >
            {forecast ? (
              <SensitiveValue
                kind="money"
                amountMinor={heroMinor}
                showCents={false}
              />
            ) : (
              '—'
            )}
          </div>
          {forecast && (
            <div className="flex flex-wrap items-center gap-x-2 gap-y-0.5 text-xs tabular-nums" style={{ color: 'var(--text-secondary)' }}>
              <span style={{ color: deltaFromTodayMinor >= 0 ? 'var(--fin-gain)' : 'var(--fin-loss)', fontWeight: 600 }}>
                <SensitiveValue kind="money" amountMinor={deltaFromTodayMinor} signed showCents={false} /> from today
              </span>
              {benchmarkMode === 'spy' ? (
                <span>· SPY 10Y ({spy10yReturnPct.toFixed(1)}%)</span>
              ) : weighted10yPct ? (
                <span>· {weighted10yPct}% 10Y mix</span>
              ) : null}
              {monthlySavedMinor !== 0 && (
                <span>
                  · <SensitiveValue kind="money" amountMinor={monthlySavedMinor} showCents={false} />/mo saved
                </span>
              )}
            </div>
          )}
        </div>

        {/* Smooth Continuous Projection Curve */}
        {points.length === 0 ? (
          <div
            data-testid="forecast-empty-state"
            className="h-[240px] flex items-center justify-center rounded-xl border border-dashed text-sm"
            style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
          >
            Add an account or savings contribution below to model your future net worth.
          </div>
        ) : (
          <div
            role="img"
            aria-label={privacyMode ? 'Net worth projection chart (hidden)' : 'Net worth projection chart'}
            className="h-[260px] w-full"
            onMouseLeave={() => setHoveredForecastPoint(null)}
          >
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={points}
                margin={{ top: 16, right: 12, left: 0, bottom: 0 }}
                onMouseMove={(state) => {
                  const pt = state?.activePayload?.[0]?.payload as ForecastPoint | undefined;
                  setHoveredForecastPoint(pt ?? null);
                }}
              >
                <defs>
                  <linearGradient id="projGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="0%" stopColor="var(--fin-gain)" stopOpacity={0.18} />
                    <stop offset="100%" stopColor="var(--fin-gain)" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                <XAxis dataKey="year" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  orientation="right"
                  width={56}
                  axisLine={false}
                  tickLine={false}
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  tickFormatter={(v: number) => (privacyMode ? '$•••' : formatMinorCompact(v))}
                />
                <Tooltip
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const pt = payload[0]?.payload as ForecastPoint | undefined;
                    if (!pt) return null;
                    return (
                      <div
                        className="rounded-xl border p-3 text-xs space-y-1"
                        style={{
                          backgroundColor: 'var(--bg-surface-elevated)',
                          borderColor: 'var(--border-strong)',
                          boxShadow: 'var(--shadow-popover)',
                        }}
                      >
                        <div className="font-semibold">{pt.year}</div>
                        <div className="tabular-nums font-semibold" style={{ color: 'var(--fin-gain)' }}>
                          {privacyMode
                            ? '$•••,•••'
                            : formatMinorMoney(pt.real_net_worth_minor, 'USD', { showCents: false })}
                        </div>
                        {pt.partner_ages.length > 0 && (
                          <div style={{ color: 'var(--text-muted)' }}>
                            {[...pt.partner_ages, ...pt.dependent_ages]
                              .map((p) => `${p.name}: ${p.age ?? '—'}`)
                              .join(' · ')}
                          </div>
                        )}
                        {pt.w2_income_active === false ? (
                          <div style={{ color: 'var(--text-muted)' }}>W-2 income off</div>
                        ) : pt.w2_income_factor_bps != null &&
                          pt.w2_income_factor_bps > 0 &&
                          pt.w2_income_factor_bps < 10000 ? (
                          <div style={{ color: 'var(--text-muted)' }}>
                            W-2 income scaled ({Math.round(pt.w2_income_factor_bps / 100)}%)
                          </div>
                        ) : null}
                        {pt.milestones_hit.map((m) => (
                          <div key={m.id} style={{ color: m.funded ? 'var(--fin-gain)' : 'var(--status-stale)' }}>
                            ★ {m.title} ({m.funded ? 'Funded' : 'Gap'})
                          </div>
                        ))}
                      </div>
                    );
                  }}
                />
                {[...milestoneYears.entries()].map(([yr, titles]) => (
                  <ReferenceLine
                    key={yr}
                    x={yr}
                    stroke="var(--scope-household)"
                    strokeDasharray="3 3"
                    label={{
                      value: titles[0] ?? String(yr),
                      position: 'top',
                      fill: 'var(--scope-household)',
                      fontSize: 10,
                    }}
                  />
                ))}
                <Area
                  type="monotone"
                  dataKey={dataKey}
                  stroke="var(--fin-gain)"
                  strokeWidth={2}
                  fill="url(#projGrad)"
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        )}
      </section>

      {/* 2. Collapsed Assumptions & Modeling Drawer (default false on mobile & desktop) */}
      <section
        className="rounded-2xl border p-4 sm:p-5 space-y-4"
        style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
      >
        <button
          type="button"
          data-testid="forecast-assumptions-toggle"
          aria-expanded={assumptionsOpen}
          onClick={() => setAssumptionsOpen((v) => !v)}
          className="w-full flex items-center justify-between text-sm font-semibold cursor-pointer"
        >
          <span className="inline-flex items-center gap-2 flex-wrap">
            <Sliders className="h-4 w-4 shrink-0" style={{ color: 'var(--brand-primary)' }} />
            <span>Assumptions &amp; Modeling</span>
            {weighted10yPct && (
              <span
                className="rounded-full px-2 py-0.5 text-[11px] font-medium"
                style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
              >
                10Y Mix: {weighted10yPct}%
              </span>
            )}
            <span
              className="rounded-full px-2 py-0.5 text-[11px] font-medium"
              style={{
                backgroundColor: reinvestDividends ? 'var(--fin-gain-bg)' : 'var(--bg-surface-subtle)',
                color: reinvestDividends ? 'var(--fin-gain)' : 'var(--text-secondary)',
              }}
            >
              DRIP: {reinvestDividends ? 'ON' : 'OFF'}
            </span>
          </span>
          <ChevronDown
            className={`h-4 w-4 shrink-0 transition-transform ${assumptionsOpen ? 'rotate-180' : ''}`}
          />
        </button>

        {assumptionsOpen && (
          <div className="space-y-5 pt-2 border-t" style={{ borderColor: 'var(--border-subtle)' }}>
            <div data-testid="forecast-sliders-card" className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-muted)' }}>
                    Forecast Controls
                  </h3>
                  {forecast?.assumptions_summary && (
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                      style={{ backgroundColor: 'var(--brand-subtle)', color: 'var(--brand-primary)' }}
                    >
                      Cashflow Savings:{' '}
                      <SensitiveValue
                        kind="money"
                        amountMinor={forecast.assumptions_summary.effective_monthly_savings_minor}
                        showCents={false}
                      />
                      /mo
                    </span>
                  )}
                  {historical10y?.historical_cagr_bps != null && (
                    <span
                      className="rounded-full px-2.5 py-0.5 text-[11px] font-medium"
                      style={{ backgroundColor: 'var(--bg-surface-subtle)', color: 'var(--text-secondary)' }}
                    >
                      Your Hist. CAGR: {formatBpsPercent(historical10y.historical_cagr_bps, true)}
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button
                    type="button"
                    data-testid="forecast-drip-toggle"
                    aria-pressed={reinvestDividends}
                    onClick={() => {
                      const next = !reinvestDividends;
                      setReinvestDividends(next);
                      triggerSimulate({ reinvestDividends: next }, { immediate: true });
                    }}
                    className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                    style={{
                      borderColor: reinvestDividends ? 'var(--fin-gain)' : 'var(--border-subtle)',
                      backgroundColor: reinvestDividends ? 'var(--fin-gain-bg)' : 'transparent',
                      color: reinvestDividends ? 'var(--fin-gain)' : 'var(--text-secondary)',
                    }}
                  >
                    Reinvest Dividends (DRIP): {reinvestDividends ? 'On' : 'Off'}
                  </button>
                  <SegmentedControl
                    ariaLabel="Cashflow savings scenario"
                    value={cashflowScenario}
                    onChange={(val) => {
                      const nextRet =
                        val === 'low'
                          ? Math.max(3, Number((baseRet - 2.0).toFixed(2)))
                          : val === 'high'
                            ? Math.min(14, Number((baseRet + 1.5).toFixed(2)))
                            : baseRet;
                      setCashflowScenario(val);
                      setUseCashflowSavings(true);
                      if (benchmarkMode === 'spy') {
                        benchmarkModeRef.current = 'portfolio';
                        setBenchmarkMode('portfolio');
                      }
                      setUnifiedReturnPct(nextRet);
                      setUseUnifiedReturn(true);
                      triggerSimulate(
                        {
                          cashflowScenario: val,
                          useCashflowSavings: true,
                          benchmarkMode: 'portfolio',
                          unifiedReturnPct: nextRet,
                          useUnifiedReturn: true,
                        },
                        { immediate: true },
                      );
                    }}
                    options={[
                      { value: 'low', label: 'Low' },
                      { value: 'typical', label: 'Typical' },
                      { value: 'high', label: 'High' },
                    ]}
                  />
                  <Button
                    type="button"
                    variant="primary"
                    size="sm"
                    loading={saveAssumptions.isPending}
                    onClick={() =>
                      saveAssumptions.mutate({
                        use_cashflow_savings: useCashflowSavings,
                        cashflow_scenario: cashflowScenario,
                        use_unified_return: useUnifiedReturn,
                        unified_return_bps: Math.round(unifiedReturnPct * 100),
                        reinvest_dividends: reinvestDividends,
                        inflation_bps: Math.round(Number(inflationPct || 0) * 100),
                        horizon_years: Number(horizonYears || 30),
                        account_assumptions: (assumptionsQuery.data?.account_assumptions ?? []).map((acc) => {
                          const ed = accountEdits[acc.account_id];
                          return {
                            account_id: acc.account_id,
                            expected_annual_return_bps: Math.round(
                              Number(ed?.returnPct ?? acc.expected_annual_return_bps / 100) * 100,
                            ),
                            monthly_contribution_minor:
                              parseAmountToMinor(ed?.monthlyContrib ?? '0', 'USD') ?? 0,
                          };
                        }),
                      })
                    }
                    data-testid="save-forecast-sliders-btn"
                  >
                    Save
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 text-xs">
                <label className="space-y-1.5">
                  <div className="flex justify-between items-baseline gap-2 font-medium">
                    <span>Annual Growth Rate</span>
                    <span className="tabular-nums font-semibold text-right">
                      <span data-testid="effective-growth-rate-value">
                        {effectiveGrowthPct.toFixed(2)}%
                      </span>
                      {!reinvestDividends && (
                        <span
                          className="block text-[10px] font-normal"
                          style={{ color: 'var(--text-muted)' }}
                        >
                          (excl. {divYieldPct.toFixed(2)}% div · DRIP off)
                        </span>
                      )}
                    </span>
                  </div>
                  <input
                    type="range"
                    min={3}
                    max={14}
                    step={0.25}
                    value={unifiedReturnPct}
                    aria-label="Annual Growth Rate"
                    data-testid="growth-rate-slider"
                    onChange={(e) => {
                      const v = Number(e.target.value);
                      setUnifiedReturnPct(v);
                      setUseUnifiedReturn(true);
                      if (benchmarkMode === 'spy') {
                        benchmarkModeRef.current = 'portfolio';
                        setBenchmarkMode('portfolio');
                      }
                      triggerSimulate({
                        unifiedReturnPct: v,
                        useUnifiedReturn: true,
                        benchmarkMode: 'portfolio',
                      });
                    }}
                    className="w-full accent-[var(--brand-primary)] cursor-pointer"
                  />
                </label>

                <label className="space-y-1.5">
                  <div className="flex justify-between font-medium">
                    <span>Inflation (0% = Nominal)</span>
                    <span className="tabular-nums font-semibold">{Number(inflationPct).toFixed(2)}%</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={5}
                    step={0.25}
                    value={Number(inflationPct) || 0}
                    aria-label="Inflation Rate"
                    onChange={(e) => {
                      const v = e.target.value;
                      setInflationPct(v);
                      triggerSimulate({ inflationPct: v });
                    }}
                    className="w-full accent-[var(--brand-primary)] cursor-pointer"
                  />
                </label>

                <label className="space-y-1.5">
                  <div className="flex justify-between font-medium">
                    <span>Horizon</span>
                    <span className="tabular-nums font-semibold">{horizonYears} yrs</span>
                  </div>
                  <input
                    type="range"
                    min={5}
                    max={40}
                    step={1}
                    value={Number(horizonYears) || 30}
                    aria-label="Forecast Horizon"
                    onChange={(e) => {
                      const v = e.target.value;
                      setHorizonYears(v);
                      triggerSimulate({ horizonYears: v });
                    }}
                    className="w-full accent-[var(--brand-primary)] cursor-pointer"
                  />
                </label>
              </div>
            </div>

            {/* 10-Year Historical Return Breakdown */}
            {historical10y && (() => {
              const hasHoldings10y = (historical10y.holdings_breakdown?.length ?? 0) > 0;
              const active10yView =
                breakdown10yView ?? (hasHoldings10y ? 'holdings' : 'asset_class');
              return (
                <div
                  data-testid="forecast-10y-breakdown"
                  className="rounded-xl border p-3.5 space-y-2.5"
                  style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <div className="text-xs font-semibold">
                        10-Year Historical Return Breakdown ({historical10y.period_label})
                      </div>
                      <div className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                        {hasHoldings10y && historical10y.benchmark_return_10y_bps != null
                          ? `Holdings 10Y Mix: ${weighted10yPct}% vs Benchmark Proxy: ${(historical10y.benchmark_return_10y_bps / 100).toFixed(1)}%`
                          : historical10y.source_citation}
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      {hasHoldings10y && (
                        <div
                          data-testid="forecast-10y-view-toggle"
                          className="inline-flex rounded-lg p-0.5 border text-[11px]"
                          style={{
                            backgroundColor: 'var(--bg-surface)',
                            borderColor: 'var(--border-subtle)',
                          }}
                        >
                          {(
                            [
                              { id: 'holdings', label: 'Holdings' },
                              { id: 'asset_class', label: 'Asset Class' },
                            ] as const
                          ).map((opt) => (
                            <button
                              key={opt.id}
                              type="button"
                              onClick={() => setBreakdown10yView(opt.id)}
                              className="px-2 py-0.5 rounded-md font-medium cursor-pointer"
                              style={
                                active10yView === opt.id
                                  ? {
                                      backgroundColor: 'var(--brand-subtle)',
                                      color: 'var(--brand-primary)',
                                    }
                                  : { color: 'var(--text-secondary)' }
                              }
                            >
                              {opt.label}
                            </button>
                          ))}
                        </div>
                      )}
                      <button
                        type="button"
                        data-testid="use-10y-mix-btn"
                        onClick={() => {
                          const pct = Number((historical10y.weighted_return_10y_bps / 100).toFixed(2));
                          if (benchmarkMode === 'spy') {
                            benchmarkModeRef.current = 'portfolio';
                            setBenchmarkMode('portfolio');
                          }
                          setUnifiedReturnPct(pct);
                          setUseUnifiedReturn(true);
                          triggerSimulate(
                            {
                              unifiedReturnPct: pct,
                              useUnifiedReturn: true,
                              benchmarkMode: 'portfolio',
                            },
                            { immediate: true },
                          );
                        }}
                        className="rounded-lg border px-2.5 py-1 text-xs font-medium cursor-pointer"
                        style={{
                          borderColor: 'var(--brand-primary)',
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        Use 10Y Mix ({weighted10yPct}%)
                      </button>
                    </div>
                  </div>

                  {active10yView === 'holdings' && hasHoldings10y ? (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs tabular-nums">
                        <thead>
                          <tr style={{ color: 'var(--text-muted)' }}>
                            <th className="text-left py-1 font-medium">Holding</th>
                            <th className="text-left py-1 font-medium">Source</th>
                            <th className="text-right py-1 font-medium">Weight</th>
                            <th className="text-right py-1 font-medium">10Y CAGR</th>
                          </tr>
                        </thead>
                        <tbody>
                          {(historical10y.holdings_breakdown ?? []).map((h) => {
                            const sourceLabel =
                              h.source === 'actual_10y'
                                ? '10Y Actual'
                                : h.source === 'reference_10y'
                                  ? '10Y Ref'
                                  : `Proxy: ${h.proxy_ticker ?? 'VOO'}`;
                            return (
                              <tr key={`${h.symbol}-${h.name}`} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                                <td className="py-1 font-medium">
                                  <span>{h.symbol}</span>
                                </td>
                                <td className="py-1">
                                  <span
                                    className="rounded-full px-1.5 py-0.5 text-[10px] font-medium"
                                    style={{
                                      backgroundColor: 'var(--bg-surface)',
                                      color: 'var(--text-secondary)',
                                    }}
                                  >
                                    {sourceLabel}
                                  </span>
                                </td>
                                <td className="py-1 text-right">{formatBpsPercent(h.weight_bps)}</td>
                                <td className="py-1 text-right font-semibold">
                                  {formatBpsPercent(h.return_10y_bps)}
                                  {h.capped && (
                                    <span className="ml-1 text-[10px] font-normal" style={{ color: 'var(--text-muted)' }}>
                                      (cap 25%)
                                    </span>
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                        </tbody>
                      </table>
                    </div>
                  ) : (
                    <div className="overflow-x-auto">
                      <table className="w-full text-xs tabular-nums">
                        <thead>
                          <tr style={{ color: 'var(--text-muted)' }}>
                            <th className="text-left py-1 font-medium">Asset Class</th>
                            <th className="text-left py-1 font-medium">Proxy</th>
                            <th className="text-right py-1 font-medium">Weight</th>
                            <th className="text-right py-1 font-medium">10Y CAGR</th>
                          </tr>
                        </thead>
                        <tbody>
                          {historical10y.buckets.map((b) => (
                            <tr key={b.asset_class} className="border-t" style={{ borderColor: 'var(--border-subtle)' }}>
                              <td className="py-1 font-medium">{b.label}</td>
                              <td className="py-1" style={{ color: 'var(--text-secondary)' }}>{b.proxy_ticker}</td>
                              <td className="py-1 text-right">{formatBpsPercent(b.weight_bps)}</td>
                              <td className="py-1 text-right font-semibold">{formatBpsPercent(b.return_10y_bps)}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              );
            })()}

            {/* US Population Benchmark */}
            {forecast?.us_benchmark && (
              <div
                data-testid="us-benchmark-card"
                className="rounded-xl border p-3.5 space-y-2"
                style={{ backgroundColor: 'var(--bg-surface-subtle)', borderColor: 'var(--border-subtle)' }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Users className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
                    <span className="text-xs font-semibold">
                      US Household Net Worth Benchmark (Ages {forecast.us_benchmark.age_bracket} · Fed SCF)
                    </span>
                  </div>
                  <span
                    className="rounded-full px-2.5 py-0.5 text-[11px] font-semibold"
                    style={{ backgroundColor: 'var(--status-fresh-bg)', color: 'var(--status-fresh)' }}
                  >
                    {forecast.us_benchmark.summary_label}
                  </span>
                </div>
                <div className="flex flex-wrap justify-between gap-2 text-[11px] tabular-nums" style={{ color: 'var(--text-secondary)' }}>
                  <span>Now: {formatOrdinal(forecast.us_benchmark.current_percentile)} %ile</span>
                  <span>
                    Projected ({forecast.base_year + forecast.horizon_years}):{' '}
                    <strong>{formatOrdinal(forecast.us_benchmark.projected_percentile)} %ile</strong>
                  </span>
                  <span>
                    P50: <SensitiveValue kind="money" amountMinor={forecast.us_benchmark.p50_minor} showCents={false} /> ·
                    P90: <SensitiveValue kind="money" amountMinor={forecast.us_benchmark.p90_minor} showCents={false} />
                  </span>
                </div>
              </div>
            )}
          </div>
        )}
      </section>

      {/* Monte Carlo Probabilistic Simulation (P10 / P50 / P90) (v2.31.0) */}
      {monteCarloQuery.data && monteCarloQuery.data.bands.length > 0 && (
        <section
          data-testid="monte-carlo-card"
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <ShieldCheck className="h-4 w-4" style={{ color: 'var(--brand-primary)' }} />
              <div>
                <h3 className="text-sm font-semibold">
                  Monte Carlo Probabilistic Simulation (P10 / P50 / P90)
                </h3>
                <p className="text-xs" style={{ color: 'var(--text-secondary)' }}>
                  {monteCarloQuery.data.simulations} stochastic market paths over {monteCarloQuery.data.years} years{' '}
                  <span style={{ color: 'var(--text-muted)' }}>
                    ({monteCarloQuery.data.basis === 'nominal' ? 'nominal' : "today's dollars"})
                  </span>
                </p>
              </div>
            </div>
            <div className="flex items-center gap-1.5">
              <span
                data-testid="mc-p90-spread"
                className="rounded-full px-3 py-0.5 text-xs font-semibold tabular-nums"
                style={{
                  backgroundColor: 'var(--fin-gain-bg)',
                  color: 'var(--fin-gain)',
                }}
              >
                Upside (P50 → P90): +
                <SensitiveValue
                  kind="money"
                  amountMinor={
                    monteCarloQuery.data.p90_spread_minor ??
                    Math.max(
                      0,
                      monteCarloQuery.data.final_p90_minor - monteCarloQuery.data.final_p50_minor,
                    )
                  }
                  showCents={false}
                />
              </span>
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-xs">
            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div style={{ color: 'var(--text-muted)' }}>Conservative (P10)</div>
              <div className="text-lg font-semibold mt-0.5" data-testid="mc-final-p10">
                <SensitiveValue
                  kind="money"
                  amountMinor={monteCarloQuery.data.final_p10_minor}
                  showCents={false}
                />
              </div>
            </div>
            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div style={{ color: 'var(--text-muted)' }}>Median (P50)</div>
              <div
                className="text-lg font-semibold mt-0.5"
                data-testid="mc-final-p50"
                style={{ color: 'var(--brand-primary)' }}
              >
                <SensitiveValue
                  kind="money"
                  amountMinor={monteCarloQuery.data.final_p50_minor}
                  showCents={false}
                />
              </div>
            </div>
            <div
              className="rounded-xl border p-3"
              style={{ borderColor: 'var(--border-subtle)', backgroundColor: 'var(--bg-surface-subtle)' }}
            >
              <div style={{ color: 'var(--text-muted)' }}>Upside (P90)</div>
              <div
                className="text-lg font-semibold mt-0.5"
                data-testid="mc-final-p90"
                style={{ color: 'var(--fin-gain)' }}
              >
                <SensitiveValue
                  kind="money"
                  amountMinor={monteCarloQuery.data.final_p90_minor}
                  showCents={false}
                />
              </div>
            </div>
          </div>

          <div
            role="img"
            aria-label={privacyMode ? 'Monte Carlo simulation fan chart (hidden)' : 'Monte Carlo simulation fan chart'}
            className="h-[240px] w-full"
          >
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart
                data={monteCarloQuery.data.bands}
                margin={{ top: 10, right: 16, left: 0, bottom: 0 }}
              >
                <CartesianGrid strokeDasharray="3 3" vertical={false} stroke="var(--border-subtle)" />
                <XAxis dataKey="year" tick={{ fill: 'var(--text-muted)', fontSize: 11 }} />
                <YAxis
                  orientation="right"
                  width={60}
                  tick={{ fill: 'var(--text-muted)', fontSize: 11 }}
                  tickFormatter={(v: number) => (privacyMode ? '$•••' : formatMinorCompact(v))}
                />
                <Tooltip
                  content={({ active, payload }) => {
                    if (!active || !payload?.length) return null;
                    const b = payload[0]?.payload as MonteCarloBand | undefined;
                    if (!b) return null;
                    return (
                      <div
                        className="rounded-xl border p-3 text-xs space-y-1 tabular-nums"
                        style={{
                          backgroundColor: 'var(--bg-surface-elevated)',
                          borderColor: 'var(--border-strong)',
                          boxShadow: 'var(--shadow-popover)',
                        }}
                      >
                        <div className="font-semibold">{b.year}</div>
                        <div>P90: {privacyMode ? '$•••,•••' : formatMinorMoney(b.p90_minor, 'USD', { showCents: false })}</div>
                        <div>P50: {privacyMode ? '$•••,•••' : formatMinorMoney(b.p50_minor, 'USD', { showCents: false })}</div>
                        <div>P10: {privacyMode ? '$•••,•••' : formatMinorMoney(b.p10_minor, 'USD', { showCents: false })}</div>
                      </div>
                    );
                  }}
                />
                <Area
                  type="monotone"
                  dataKey="p90_minor"
                  stroke="#10B981"
                  strokeWidth={1.5}
                  fill="#10B981"
                  fillOpacity={0.12}
                  isAnimationActive={false}
                />
                <Area
                  type="monotone"
                  dataKey="p50_minor"
                  stroke="var(--brand-primary)"
                  strokeWidth={2}
                  fill="var(--brand-primary)"
                  fillOpacity={0.15}
                  isAnimationActive={false}
                />
                <Area
                  type="monotone"
                  dataKey="p10_minor"
                  stroke="#F59E0B"
                  strokeWidth={1.5}
                  fill="#F59E0B"
                  fillOpacity={0.08}
                  isAnimationActive={false}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>

          <div
            data-testid="mc-p90-strategies"
            className="pt-3 border-t space-y-3"
            style={{ borderColor: 'var(--border-subtle)' }}
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h4 className="text-xs font-semibold uppercase tracking-wider" style={{ color: 'var(--text-secondary)' }}>
                Strategies to Optimize Toward P90
              </h4>
              <span className="text-[11px]" style={{ color: 'var(--text-muted)' }}>
                Actionable levers to shift outcomes toward the upper distribution
              </span>
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {(monteCarloQuery.data.p90_strategies?.length
                ? monteCarloQuery.data.p90_strategies
                : buildFallbackP90Strategies(monteCarloQuery.data)
              ).map((strategy) => (
                <div
                  key={strategy.id}
                  data-testid={`p90-strategy-${strategy.id}`}
                  className="rounded-xl border p-3.5 flex flex-col justify-between gap-2.5"
                  style={{
                    borderColor: 'var(--border-subtle)',
                    backgroundColor: 'var(--bg-surface-subtle)',
                  }}
                >
                  <div className="space-y-1.5">
                    <div className="flex flex-wrap items-center justify-between gap-1.5">
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{
                          backgroundColor: 'var(--brand-subtle)',
                          color: 'var(--brand-primary)',
                        }}
                      >
                        {P90_CATEGORY_LABELS[strategy.category] ?? strategy.category}
                      </span>
                      <span
                        className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                        style={{
                          backgroundColor: 'var(--fin-gain-bg)',
                          color: 'var(--fin-gain)',
                        }}
                      >
                        {strategy.impact_label}
                      </span>
                    </div>
                    <div className="text-xs font-semibold" style={{ color: 'var(--text-primary)' }}>
                      {strategy.title}
                    </div>
                    <p className="text-[11px] leading-relaxed line-clamp-2" style={{ color: 'var(--text-secondary)' }}>
                      {strategy.rationale}
                    </p>
                  </div>
                  <div>
                    <button
                      type="button"
                      onClick={() => {
                        useUiStore.getState().setPendingAdvisorPrompt(
                          `${strategy.advisor_prompt} Quantify with my exact household net worth, 10Y holdings return mix, and Monte Carlo P10/P50/P90 figures, rank 2–4 concrete levers by dollar impact, and call out key tradeoffs.`,
                        );
                        onNavigate?.('advisor');
                      }}
                      className="text-[11px] font-semibold cursor-pointer hover:underline"
                      style={{ color: 'var(--brand-primary)' }}
                    >
                      Explore with Advisor →
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>
      )}

      {/* Milestones & Assumptions */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-5">
        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Flag className="h-4 w-4" style={{ color: 'var(--scope-household)' }} />
              <h3 className="text-sm font-semibold">Life Milestones</h3>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              data-testid="open-add-milestone-btn"
              onClick={() => {
                setInitialMilestonePreset(null);
                setAddModalOpen(true);
              }}
            >
              <Plus className="h-3.5 w-3.5" />
              <span>Add</span>
            </Button>
          </div>

          <div className="space-y-2">
            {(() => {
              const rows =
                forecast?.milestones_summary && forecast.milestones_summary.length > 0
                  ? forecast.milestones_summary
                  : (milestonesQuery.data?.milestones ?? []).map((m) => ({
                      ...m,
                      progress_bps: 0,
                      years_remaining: Math.max(0, m.target_year - (forecast?.base_year ?? 2026)),
                      projected_hit_year: null as number | null,
                      years_ahead_or_behind: null as number | null,
                      extra_monthly_needed_minor: 0,
                      funded: false,
                      gap_minor: 0,
                    }));

              if (rows.length === 0) {
                return (
                  <div
                    data-testid="milestones-empty-state"
                    className="rounded-xl border border-dashed p-4 space-y-2.5 text-xs"
                    style={{
                      borderColor: 'var(--border-subtle)',
                      backgroundColor: 'var(--bg-surface-subtle)',
                    }}
                  >
                    <p style={{ color: 'var(--text-secondary)' }}>
                      Track long-term goals like retirement, a home purchase, or college savings.
                    </p>
                    <div className="flex flex-wrap gap-1.5">
                      {(
                        [
                          { preset: 'retirement', label: '🏖️ Retirement' },
                          { preset: 'home', label: '🏡 Home Purchase' },
                          { preset: 'college_529', label: '🎓 College 529' },
                          { preset: 'sabbatical', label: '✈️ Sabbatical' },
                        ] as const
                      ).map((item) => (
                        <button
                          key={item.preset}
                          type="button"
                          data-testid={`empty-milestone-preset-${item.preset}`}
                          onClick={() => {
                            setInitialMilestonePreset(item.preset);
                            setAddModalOpen(true);
                          }}
                          className="rounded-full border px-2.5 py-1 text-[11px] font-medium cursor-pointer hover:opacity-90"
                          style={{
                            borderColor: 'var(--border-subtle)',
                            backgroundColor: 'var(--bg-surface)',
                            color: 'var(--text-primary)',
                          }}
                        >
                          {item.label}
                        </button>
                      ))}
                    </div>
                  </div>
                );
              }

              return rows.map((m) => {
              const catIcon =
                m.category === 'retirement'
                  ? '🏖️'
                  : m.category === 'college_529'
                    ? '🎓'
                    : m.category === 'home'
                      ? '🏡'
                      : m.category === 'sabbatical'
                        ? '✈️'
                        : '🎯';
              const pct = Math.min(100, Math.round(m.progress_bps / 100));
              const modelingEffect =
                'modeling_effect' in m && typeof m.modeling_effect === 'string'
                  ? m.modeling_effect
                  : null;
              return (
                <div
                  key={m.id}
                  data-testid={`milestone-card-${m.id}`}
                  className="rounded-xl border p-3 space-y-2 text-xs"
                  style={{ borderColor: 'var(--border-subtle)' }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="font-semibold flex flex-wrap items-center gap-1.5">
                      <span>{catIcon}</span>
                      <span>
                        {m.target_year} · {m.title}
                        {m.linked_person_name ? ` (${m.linked_person_name})` : ''}
                      </span>
                      {modelingEffect && (
                        <span
                          data-testid={`milestone-effect-${m.id}`}
                          className="rounded-full px-2 py-0.5 text-[10px] font-medium"
                          style={{
                            backgroundColor: 'var(--bg-surface-subtle)',
                            color: 'var(--text-secondary)',
                          }}
                        >
                          {modelingEffect}
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2">
                      {m.years_ahead_or_behind !== null && (
                        <span
                          className="rounded-full px-2 py-0.5 text-[10px] font-semibold"
                          style={{
                            backgroundColor:
                              m.years_ahead_or_behind >= 0
                                ? 'var(--status-fresh-bg)'
                                : 'var(--status-stale-bg)',
                            color:
                              m.years_ahead_or_behind >= 0
                                ? 'var(--status-fresh)'
                                : 'var(--status-stale)',
                          }}
                        >
                          {m.years_ahead_or_behind >= 0
                            ? `${m.years_ahead_or_behind} yr(s) ahead`
                            : `${Math.abs(m.years_ahead_or_behind)} yr(s) behind`}
                        </span>
                      )}
                      <button
                        type="button"
                        onClick={() => {
                          setEditingMilestoneId(m.id);
                          setEditMTitle(m.title);
                          setEditMYear(String(m.target_year));
                          setEditMCategory(m.category);
                          setEditMTarget(
                            formatCurrencyInputDisplay(formatMinorToInputString(m.target_amount_minor)),
                          );
                          setEditMPerson(m.linked_person_name ?? '');
                        }}
                        aria-label={`Edit ${m.title}`}
                        data-testid={`edit-milestone-${m.id}`}
                        className="p-1 cursor-pointer"
                        style={{ color: 'var(--text-secondary)' }}
                      >
                        <Pencil className="h-3.5 w-3.5" />
                      </button>
                      <button
                        type="button"
                        onClick={() => deleteMilestone.mutate(m.id)}
                        aria-label={`Delete ${m.title}`}
                        className="p-1 cursor-pointer"
                        style={{ color: 'var(--status-error)' }}
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    </div>
                  </div>
                  {editingMilestoneId === m.id && (
                    <div
                      className="rounded-lg border p-2.5 space-y-2"
                      style={{
                        borderColor: 'var(--border-subtle)',
                        backgroundColor: 'var(--bg-surface-subtle)',
                      }}
                    >
                      <div className="grid grid-cols-2 gap-2">
                        <TextInput
                          compact
                          value={editMTitle}
                          onChange={(e) => setEditMTitle(e.target.value)}
                          placeholder="Title"
                        />
                        <NumberInput
                          compact
                          value={editMYear}
                          onChange={(e) => setEditMYear(e.target.value)}
                          placeholder="Year"
                        />
                        <Select
                          compact
                          value={editMCategory}
                          onChange={(e) => setEditMCategory(e.target.value)}
                        >
                          <option value="retirement">Retirement</option>
                          <option value="college_529">College 529</option>
                          <option value="home">Home Purchase</option>
                          <option value="sabbatical">Sabbatical</option>
                          <option value="custom">Custom</option>
                        </Select>
                        <CurrencyInput
                          compact
                          value={editMTarget}
                          onValueChange={setEditMTarget}
                          placeholder="Target Amount"
                        />
                        <TextInput
                          compact
                          value={editMPerson}
                          onChange={(e) => setEditMPerson(e.target.value)}
                          placeholder="Person (optional)"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button
                          type="button"
                          variant="secondary"
                          size="sm"
                          onClick={() => setEditingMilestoneId(null)}
                        >
                          Cancel
                        </Button>
                        <Button
                          type="button"
                          variant="primary"
                          size="sm"
                          loading={updateMilestone.isPending}
                          data-testid="save-edit-milestone-btn"
                          onClick={() =>
                            updateMilestone.mutate({
                              id: m.id,
                              body: {
                                title: editMTitle.trim(),
                                target_year: Number(editMYear),
                                category: editMCategory,
                                target_amount_minor:
                                  parseAmountToMinor(editMTarget || '0', 'USD') ?? 0,
                                linked_person_name: editMPerson.trim() || null,
                              },
                            })
                          }
                        >
                          Save
                        </Button>
                      </div>
                    </div>
                  )}
                  <div
                    className="h-1.5 w-full rounded-full overflow-hidden"
                    style={{ backgroundColor: 'var(--bg-surface-subtle)' }}
                  >
                    <div
                      className="h-full rounded-full"
                      style={{
                        width: `${pct}%`,
                        backgroundColor: m.funded ? 'var(--fin-gain)' : 'var(--brand-primary)',
                      }}
                    />
                  </div>
                  <div className="flex flex-wrap justify-between gap-2" style={{ color: 'var(--text-muted)' }}>
                    <span>
                      Target:{' '}
                      <SensitiveValue kind="money" amountMinor={m.target_amount_minor} showCents={false} />{' '}
                      ({formatBpsPercent(m.progress_bps)} funded)
                    </span>
                    {m.projected_hit_year && <span>Projected hit: {m.projected_hit_year}</span>}
                  </div>
                </div>
              );
            });
            })()}
          </div>
        </section>

        <section
          className="rounded-[14px] border p-5 space-y-4"
          style={{ backgroundColor: 'var(--bg-surface)', borderColor: 'var(--border-subtle)' }}
        >
          <button
            type="button"
            onClick={() => setDetailedOpen((v) => !v)}
            className="w-full flex items-center justify-between text-sm font-semibold cursor-pointer"
          >
            <span>Detailed Per-Account Tweaking (Optional Override)</span>
            <ChevronDown
              className={`h-4 w-4 transition-transform ${detailedOpen ? 'rotate-180' : ''}`}
            />
          </button>
          {detailedOpen && (
          <form onSubmit={handleSaveAssumptions} className="space-y-3">
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs font-medium mb-1">Horizon (Years)</label>
                <input
                  type="number"
                  min={1}
                  max={60}
                  value={horizonYears}
                  onChange={(e) => setHorizonYears(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)' }}
                />
              </div>
              <div>
                <label className="block text-xs font-medium mb-1">Inflation (%/yr)</label>
                <input
                  type="text"
                  inputMode="decimal"
                  value={inflationPct}
                  onChange={(e) => setInflationPct(e.target.value)}
                  className={inputCls}
                  style={{ borderColor: 'var(--border-strong)' }}
                />
              </div>
            </div>

            <div className="space-y-2 max-h-48 overflow-auto">
              {(assumptionsQuery.data?.account_assumptions ?? []).length > 0 && (
                <div
                  className="grid grid-cols-12 gap-2 items-center text-[11px] font-semibold pb-1 border-b"
                  style={{ borderColor: 'var(--border-subtle)', color: 'var(--text-muted)' }}
                >
                  <span className="col-span-6">Account</span>
                  <span className="col-span-3 text-right">Return %</span>
                  <span className="col-span-3 text-right">Monthly Contrib</span>
                </div>
              )}
              {(assumptionsQuery.data?.account_assumptions ?? []).map((acc) => {
                const ed = accountEdits[acc.account_id] ?? {
                  returnPct: (acc.expected_annual_return_bps / 100).toFixed(2),
                  monthlyContrib: String(Math.round(acc.monthly_contribution_minor / 100)),
                };
                return (
                  <div key={acc.account_id} className="grid grid-cols-12 gap-2 items-center text-xs">
                    <span className="col-span-6 truncate font-medium">{acc.account_name}</span>
                    <input
                      type="text"
                      aria-label={`${acc.account_name} return %`}
                      value={ed.returnPct}
                      onChange={(e) =>
                        setAccountEdits((prev) => ({
                          ...prev,
                          [acc.account_id]: { ...ed, returnPct: e.target.value },
                        }))
                      }
                      className="col-span-3 rounded border px-2 py-1 text-right tabular-nums text-slate-900 dark:text-slate-100"
                      style={{ borderColor: 'var(--border-strong)' }}
                    />
                    <input
                      type="text"
                      aria-label={`${acc.account_name} monthly contribution`}
                      value={ed.monthlyContrib}
                      onChange={(e) =>
                        setAccountEdits((prev) => ({
                          ...prev,
                          [acc.account_id]: { ...ed, monthlyContrib: e.target.value },
                        }))
                      }
                      className="col-span-3 rounded border px-2 py-1 text-right tabular-nums text-slate-900 dark:text-slate-100"
                      style={{ borderColor: 'var(--border-strong)' }}
                    />
                  </div>
                );
              })}
            </div>

            <div className="flex justify-end">
              <button
                type="submit"
                className="rounded-lg px-4 py-1.5 text-xs font-semibold text-white cursor-pointer"
                style={{ backgroundColor: 'var(--brand-primary)' }}
              >
                Update Forecast
              </button>
            </div>
          </form>
          )}
        </section>
      </div>
            </>
            );
          })()}
        </>
      )}

      <AddMilestoneModal
        open={addModalOpen}
        baseYear={forecast?.base_year ?? new Date().getFullYear()}
        initialPreset={initialMilestonePreset}
        isSubmitting={addMilestone.isPending}
        error={addMilestone.error instanceof Error ? addMilestone.error.message : null}
        onClose={() => {
          setAddModalOpen(false);
          setInitialMilestonePreset(null);
        }}
        onSubmit={(payload) => addMilestone.mutate(payload)}
      />
    </div>
  );
}
