import type { DemoScope } from '../state';

export interface DemoRouteContext {
  method: string;
  pathname: string;
  params: URLSearchParams;
  scope: DemoScope;
  options?:
    | {
        method?: string;
        body?: unknown;
        formData?: FormData;
      }
    | undefined;
}

export const DEMO_NOT_HANDLED = Symbol('DEMO_NOT_HANDLED');
