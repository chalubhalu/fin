import type { QueryClient } from '@tanstack/react-query';
import { apiRequest } from './api-client';
import type { NavRoute } from '../components/layout/AppShell';
import {
  AccountsListResponseSchema,
  AdvisorRecommendationsResponseSchema,
  CashflowSummarySchema,
  CategoriesListSchema,
  ChecklistResponseSchema,
  ConnectionsListResponseSchema,
  CreditSummaryResponseSchema,
  DemographicsResponseSchema,
  DocumentsListResponseSchema,
  FlexBudgetResponseSchema,
  ForecastResponseSchema,
  HoldingsListSchema,
  HouseholdSummaryResponseSchema,
  MilestonesListResponseSchema,
  NetWorthHistoryResponseSchema,
  NetWorthSummarySchema,
  PaystubsListResponseSchema,
  PortfolioGrowthInflowsResponseSchema,
  PortfolioPerformanceResponseSchema,
  PortfolioSummarySchema,
  ProjectionAssumptionsResponseSchema,
  RealtimeNetWorthSchema,
  TaxEstimateResponseSchema,
  TaxProfileSchema,
  TransactionsListSchema,
  type ViewScope,
} from '../types/api';

const PREFETCH_STALE_MS = 60_000;

interface PrefetchSpec {
  queryKey: readonly unknown[];
  queryFn: () => Promise<unknown>;
}

function warm(queryClient: QueryClient, specs: PrefetchSpec[]): void {
  for (const spec of specs) {
    void queryClient.prefetchQuery({
      queryKey: spec.queryKey,
      queryFn: spec.queryFn,
      staleTime: PREFETCH_STALE_MS,
    });
  }
}

/**
 * Warms the primary React Query entries for a target navigation route so page transitions
 * render cached data immediately on click.
 */
export function prefetchRouteData(
  queryClient: QueryClient,
  route: NavRoute,
  scope: ViewScope,
): void {
  const now = new Date();
  const currentMonth = now.toISOString().slice(0, 7);
  const taxYear = 2026;

  switch (route) {
    case 'overview':
      warm(queryClient, [
        {
          queryKey: ['net-worth', 'summary', scope],
          queryFn: () =>
            apiRequest(`/api/v1/net-worth/summary?scope=${scope}`, {
              schema: NetWorthSummarySchema,
            }),
        },
        {
          queryKey: ['net-worth', 'realtime', scope],
          queryFn: () =>
            apiRequest(`/api/v1/net-worth/realtime?scope=${scope}`, {
              schema: RealtimeNetWorthSchema,
            }),
        },
        {
          queryKey: ['net-worth', 'history', scope, '1Y', false],
          queryFn: () =>
            apiRequest(
              `/api/v1/net-worth/history?scope=${scope}&range=1Y&include_projection=false`,
              { schema: NetWorthHistoryResponseSchema },
            ),
        },
        {
          queryKey: ['accounts', scope],
          queryFn: () =>
            apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
        },
      ]);
      break;

    case 'accounts':
      warm(queryClient, [
        {
          queryKey: ['accounts', scope],
          queryFn: () =>
            apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
        },
        {
          queryKey: ['connections'],
          queryFn: () =>
            apiRequest('/api/v1/connections', { schema: ConnectionsListResponseSchema }),
        },
        {
          queryKey: ['net-worth', 'realtime', scope],
          queryFn: () =>
            apiRequest(`/api/v1/net-worth/realtime?scope=${scope}`, {
              schema: RealtimeNetWorthSchema,
            }),
        },
      ]);
      break;

    case 'portfolio':
      warm(queryClient, [
        {
          queryKey: ['portfolio', 'summary', scope],
          queryFn: () =>
            apiRequest(`/api/v1/portfolio/summary?scope=${scope}`, {
              schema: PortfolioSummarySchema,
            }),
        },
        {
          queryKey: ['portfolio', 'holdings', scope],
          queryFn: () =>
            apiRequest(`/api/v1/portfolio/holdings?scope=${scope}`, { schema: HoldingsListSchema }),
        },
        {
          queryKey: ['portfolio', 'performance', scope],
          queryFn: () =>
            apiRequest(`/api/v1/portfolio/performance?scope=${scope}`, {
              schema: PortfolioPerformanceResponseSchema,
            }),
        },
        {
          queryKey: ['portfolio', 'growth-inflows', scope],
          queryFn: () =>
            apiRequest(`/api/v1/portfolio/growth-inflows?scope=${scope}`, {
              schema: PortfolioGrowthInflowsResponseSchema,
            }),
        },
      ]);
      break;

    case 'transactions':
      warm(queryClient, [
        {
          queryKey: ['transactions', scope, '', '', ''],
          queryFn: () =>
            apiRequest(`/api/v1/transactions?scope=${scope}&limit=200&offset=0`, {
              schema: TransactionsListSchema,
            }),
        },
        {
          queryKey: ['accounts', scope],
          queryFn: () =>
            apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
        },
        {
          queryKey: ['categories'],
          queryFn: () => apiRequest('/api/v1/categories', { schema: CategoriesListSchema }),
        },
      ]);
      break;

    case 'cashflow':
      warm(queryClient, [
        {
          queryKey: ['budgets', 'flex', scope, currentMonth, 'monthly'],
          queryFn: () =>
            apiRequest(`/api/v1/budgets/flex?month=${currentMonth}&scope=${scope}&period=monthly`, {
              schema: FlexBudgetResponseSchema,
            }),
        },
        {
          queryKey: ['cashflow', scope, currentMonth, 1, 'auto', false],
          queryFn: () =>
            apiRequest(
              `/api/v1/cashflow/summary?scope=${scope}&month=${currentMonth}&months=1&source=auto&include_transfers=false`,
              { schema: CashflowSummarySchema },
            ),
        },
        {
          queryKey: ['transactions', scope, '', '', ''],
          queryFn: () =>
            apiRequest(`/api/v1/transactions?scope=${scope}&limit=200&offset=0`, {
              schema: TransactionsListSchema,
            }),
        },
        {
          queryKey: ['categories'],
          queryFn: () => apiRequest('/api/v1/categories', { schema: CategoriesListSchema }),
        },
      ]);
      break;

    case 'tax':
      warm(queryClient, [
        {
          queryKey: ['tax', 'profile', taxYear],
          queryFn: () =>
            apiRequest(`/api/v1/tax/profile?tax_year=${taxYear}`, { schema: TaxProfileSchema }),
        },
        {
          queryKey: ['tax', 'estimate', taxYear],
          queryFn: () =>
            apiRequest(`/api/v1/tax/estimate?tax_year=${taxYear}`, {
              schema: TaxEstimateResponseSchema,
            }),
        },
        {
          queryKey: ['tax', 'paystubs'],
          queryFn: () => apiRequest('/api/v1/tax/paystubs', { schema: PaystubsListResponseSchema }),
        },
      ]);
      break;

    case 'forecast':
      warm(queryClient, [
        {
          queryKey: ['projections', 'forecast', scope],
          queryFn: () =>
            apiRequest(`/api/v1/projections/forecast?scope=${scope}`, {
              schema: ForecastResponseSchema,
            }),
        },
        {
          queryKey: ['projections', 'assumptions'],
          queryFn: () =>
            apiRequest('/api/v1/projections/assumptions', {
              schema: ProjectionAssumptionsResponseSchema,
            }),
        },
        {
          queryKey: ['projections', 'milestones'],
          queryFn: () =>
            apiRequest('/api/v1/projections/milestones', { schema: MilestonesListResponseSchema }),
        },
        {
          queryKey: ['credit', 'summary', scope],
          queryFn: () =>
            apiRequest(`/api/v1/credit/summary?scope=${scope}`, {
              schema: CreditSummaryResponseSchema,
            }),
        },
        {
          queryKey: ['advisor', 'recommendations', scope],
          queryFn: () =>
            apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
              schema: AdvisorRecommendationsResponseSchema,
            }),
        },
      ]);
      break;

    case 'credit':
      warm(queryClient, [
        {
          queryKey: ['credit', 'summary', scope],
          queryFn: () =>
            apiRequest(`/api/v1/credit/summary?scope=${scope}`, {
              schema: CreditSummaryResponseSchema,
            }),
        },
        {
          queryKey: ['accounts', scope],
          queryFn: () =>
            apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
        },
      ]);
      break;

    case 'checklist':
      warm(queryClient, [
        {
          queryKey: ['checklist', 'all'],
          queryFn: () => apiRequest('/api/v1/checklist', { schema: ChecklistResponseSchema }),
        },
      ]);
      break;

    case 'documents':
      warm(queryClient, [
        {
          queryKey: ['documents', scope, 'all', ''],
          queryFn: () =>
            apiRequest(`/api/v1/documents?scope=${scope}`, { schema: DocumentsListResponseSchema }),
        },
        {
          queryKey: ['accounts', 'household'],
          queryFn: () =>
            apiRequest('/api/v1/accounts?scope=household', { schema: AccountsListResponseSchema }),
        },
      ]);
      break;

    case 'advisor':
      warm(queryClient, [
        {
          queryKey: ['advisor', 'recommendations', scope],
          queryFn: () =>
            apiRequest(`/api/v1/advisor/recommendations?scope=${scope}`, {
              schema: AdvisorRecommendationsResponseSchema,
            }),
        },
      ]);
      break;

    case 'household':
      warm(queryClient, [
        {
          queryKey: ['household', 'summary'],
          queryFn: () =>
            apiRequest('/api/v1/household/summary', { schema: HouseholdSummaryResponseSchema }),
        },
        {
          queryKey: ['accounts', scope],
          queryFn: () =>
            apiRequest(`/api/v1/accounts?scope=${scope}`, { schema: AccountsListResponseSchema }),
        },
        {
          queryKey: ['household', 'demographics'],
          queryFn: () =>
            apiRequest('/api/v1/household/demographics', { schema: DemographicsResponseSchema }),
        },
      ]);
      break;

    default:
      break;
  }
}
