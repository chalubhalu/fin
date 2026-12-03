import { handleAccountsAndPortfolioDemoRoute } from './demo/routes/accounts_and_portfolio';
import { handleAuthAndSystemDemoRoute } from './demo/routes/auth_and_system';
import { handlePlanningAndTaxDemoRoute } from './demo/routes/planning_and_tax';
import { handleTransactionsAndCashflowDemoRoute } from './demo/routes/transactions_and_cashflow';
import { DEMO_NOT_HANDLED, type DemoRouteContext } from './demo/routes/types';
import type { DemoScope } from './demo/state';

export {
  disableBrowserDemoMode,
  enableBrowserDemoMode,
  isBrowserDemoMode,
  isDemoModeLocked,
} from './demo-mode';

const DEMO_ROUTE_HANDLERS = [
  handleAuthAndSystemDemoRoute,
  handleAccountsAndPortfolioDemoRoute,
  handleTransactionsAndCashflowDemoRoute,
  handlePlanningAndTaxDemoRoute,
] as const;

export async function handleDemoApiRequest(
  path: string,
  options?: {
    method?: string;
    body?: unknown;
    formData?: FormData;
  },
): Promise<unknown> {
  const method = (options?.method ?? 'GET').toUpperCase();
  const parsedUrl = new URL(path, 'http://demo.local');
  const pathname = parsedUrl.pathname;
  const params = parsedUrl.searchParams;
  const scopeParam = (params.get('scope') ?? 'household') as DemoScope;
  const scope: DemoScope = ['household', 'mine', 'partner'].includes(scopeParam)
    ? scopeParam
    : 'household';

  const ctx: DemoRouteContext = {
    method,
    pathname,
    params,
    scope,
    options,
  };

  for (const handler of DEMO_ROUTE_HANDLERS) {
    const result = handler(ctx);
    if (result !== DEMO_NOT_HANDLED) {
      return result;
    }
  }

  return {};
}
