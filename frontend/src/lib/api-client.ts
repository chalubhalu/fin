import { z } from 'zod';
import { isBrowserDemoMode } from './demo-mode';

let inMemoryCsrfToken: string | null = null;
let onUnauthorizedCallback: (() => void) | null = null;

export function setOnUnauthorized(cb: () => void): void {
  onUnauthorizedCallback = cb;
}

export function clearInMemoryCsrfToken(): void {
  inMemoryCsrfToken = null;
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

export async function ensureCsrfToken(): Promise<string> {
  if (inMemoryCsrfToken) return inMemoryCsrfToken;
  const res = await fetch('/api/v1/auth/csrf', {
    method: 'GET',
    credentials: 'same-origin',
    headers: { 'X-Requested-With': 'FinClient' },
  });
  if (!res.ok) {
    throw new ApiError(res.status, 'CSRF_FETCH_FAILED', 'Failed to obtain CSRF token');
  }
  const data = (await res.json()) as { csrf_token?: string };
  if (!data.csrf_token) {
    throw new ApiError(500, 'CSRF_MISSING', 'Server did not return a CSRF token');
  }
  inMemoryCsrfToken = data.csrf_token;
  return inMemoryCsrfToken;
}

export async function apiRequest<T>(
  path: string,
  options?: {
    method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
    body?: unknown;
    formData?: FormData;
    schema?: z.ZodType<T>;
    skipAuthRedirect?: boolean;
    timeoutMs?: number;
  },
): Promise<T> {
  if (isBrowserDemoMode()) {
    const { handleDemoApiRequest } = await import('./demo-api');
    const demoJson = await handleDemoApiRequest(path, {
      ...(options?.method !== undefined ? { method: options.method } : {}),
      ...(options?.body !== undefined ? { body: options.body } : {}),
      ...(options?.formData !== undefined ? { formData: options.formData } : {}),
    });
    if (options?.schema) {
      return options.schema.parse(demoJson);
    }
    return demoJson as T;
  }

  const method = options?.method ?? 'GET';
  const headers: Record<string, string> = {
    'X-Requested-With': 'FinClient',
  };

  if (method !== 'GET') {
    headers['X-CSRF-Token'] = await ensureCsrfToken();
  }

  let bodyInit: BodyInit | undefined;
  if (options?.formData) {
    bodyInit = options.formData;
  } else if (options?.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    bodyInit = JSON.stringify(options.body);
  }

  const controller = options?.timeoutMs ? new AbortController() : null;
  const timer =
    controller && options?.timeoutMs
      ? setTimeout(() => controller.abort(), options.timeoutMs)
      : null;

  let res: Response;
  try {
    res = await fetch(path, {
      method,
      credentials: 'same-origin',
      headers,
      ...(bodyInit !== undefined ? { body: bodyInit } : {}),
      ...(controller ? { signal: controller.signal } : {}),
    });
  } finally {
    if (timer) clearTimeout(timer);
  }

  if ((res.status === 401 || res.status === 423) && !options?.skipAuthRedirect) {
    clearInMemoryCsrfToken();
    onUnauthorizedCallback?.();
  }

  if (!res.ok) {
    let code = 'HTTP_ERROR';
    let message = `Request failed (${res.status})`;
    try {
      const errJson = (await res.json()) as { error?: { code?: string; message?: string }; detail?: string };
      if (errJson.error) {
        code = errJson.error.code ?? code;
        message = errJson.error.message ?? message;
      } else if (typeof errJson.detail === 'string') {
        message = errJson.detail;
      }
    } catch {
      // ignore non-JSON error body
    }
    throw new ApiError(res.status, code, message);
  }

  if (res.status === 204) {
    return undefined as T;
  }

  const json: unknown = await res.json();
  if (options?.schema) {
    return options.schema.parse(json);
  }
  return json as T;
}

export async function apiDownloadBlob(
  path: string,
  method: 'GET' | 'POST' = 'POST',
): Promise<{ blob: Blob; filename: string }> {
  const headers: Record<string, string> = {
    'X-Requested-With': 'FinClient',
  };
  if (method !== 'GET') {
    headers['X-CSRF-Token'] = await ensureCsrfToken();
  }
  const res = await fetch(path, {
    method,
    credentials: 'same-origin',
    headers,
  });
  if (!res.ok) {
    throw new ApiError(res.status, 'DOWNLOAD_FAILED', `Backup export failed (${res.status})`);
  }
  const disp = res.headers.get('Content-Disposition') ?? '';
  const match = /filename="?([^"]+)"?/.exec(disp);
  const filename = match?.[1] ?? `fin-backup-${new Date().toISOString().slice(0, 10)}.finbackup`;
  const blob = await res.blob();
  return { blob, filename };
}
