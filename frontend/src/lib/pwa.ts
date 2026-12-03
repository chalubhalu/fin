/**
 * PWA registration & CacheStorage policy helpers (ADR-005 Phase 1).
 * Strictly enforces static-only caching and complete `/api/*` + `no-store` bypass.
 */

const STATIC_ASSET_EXT_RE = /\.(?:js|mjs|css|png|jpg|jpeg|svg|webp|woff2?|ico)$/i;
const ALLOWLIST_PATHS = new Set(['/fin-icon.png', '/favicon.svg', '/manifest.webmanifest']);

export function isApiRequestPath(pathname: string): boolean {
  return pathname === '/api' || pathname.startsWith('/api/');
}

export function isStaticCacheableAsset(urlString: string, origin = 'http://localhost'): boolean {
  let url: URL;
  try {
    url = new URL(urlString, origin);
  } catch {
    return false;
  }
  if (url.origin !== origin) return false;
  if (isApiRequestPath(url.pathname)) return false;
  if (url.pathname === '/' || url.pathname.endsWith('.html')) return false;
  if (url.pathname.startsWith('/assets/')) return true;
  if (ALLOWLIST_PATHS.has(url.pathname)) return true;
  return STATIC_ASSET_EXT_RE.test(url.pathname);
}

export function shouldCacheStaticResponse(
  urlString: string,
  method: string,
  headers: Pick<Headers, 'get'> | Record<string, string | undefined>,
  origin = 'http://localhost',
): boolean {
  if (method.toUpperCase() !== 'GET') return false;
  if (!isStaticCacheableAsset(urlString, origin)) return false;
  const rawCc =
    typeof (headers as Pick<Headers, 'get'>).get === 'function'
      ? (headers as Pick<Headers, 'get'>).get('Cache-Control') ?? ''
      : (headers as Record<string, string | undefined>)['Cache-Control'] ??
        (headers as Record<string, string | undefined>)['cache-control'] ??
        '';
  const cc = rawCc.toLowerCase();
  if (cc.includes('no-store') || cc.includes('private')) return false;
  return true;
}

export function registerStaticServiceWorker(): void {
  if (typeof window === 'undefined' || !('serviceWorker' in navigator)) return;
  const isProd = (() => {
    try {
      return Boolean(import.meta.env.PROD);
    } catch {
      return false;
    }
  })();
  if (!isProd) return;

  window.addEventListener('load', () => {
    const base = (() => {
      try {
        return import.meta.env.BASE_URL || '/';
      } catch {
        return '/';
      }
    })();
    const normBase = base.endsWith('/') ? base : `${base}/`;
    void navigator.serviceWorker
      .register(`${normBase}sw.js`, { scope: normBase })
      .catch(() => {
        // Non-fatal in desktop WebView or restricted environments
      });
  });
}

export async function purgeStaticCaches(): Promise<void> {
  if (typeof window === 'undefined') return;
  try {
    if ('serviceWorker' in navigator && navigator.serviceWorker.controller) {
      navigator.serviceWorker.controller.postMessage({ type: 'FIN_PURGE_CACHES' });
    }
    if ('caches' in window) {
      const keys = await window.caches.keys();
      await Promise.all(keys.map((k) => window.caches.delete(k)));
    }
  } catch {
    // Ignore CacheStorage access errors in restricted modes
  }
}
