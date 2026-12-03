/**
 * Static-asset-only Service Worker for Fin PWA (ADR-005 Phase 1).
 *
 * Security invariants:
 * - Strictly BYPASSES all `/api/*` requests (never reads, intercepts, or caches API responses).
 * - Never caches `Cache-Control: no-store` or `private` responses.
 * - Never caches HTML navigations so SPA upgrades and vault lock state remain fresh.
 */

const CACHE_NAME = 'fin-static-v1';
const STATIC_ASSET_EXT_RE = /\.(?:js|mjs|css|png|jpg|jpeg|svg|webp|woff2?|ico)$/i;
const ALLOWLIST_PATHS = new Set(['/fin-icon.png', '/favicon.svg', '/manifest.webmanifest']);

function isApiPath(pathname) {
  return pathname === '/api' || pathname.startsWith('/api/');
}

function isCacheableStaticPath(pathname) {
  if (isApiPath(pathname)) return false;
  if (pathname === '/' || pathname.endsWith('.html')) return false;
  if (pathname.startsWith('/assets/')) return true;
  if (ALLOWLIST_PATHS.has(pathname)) return true;
  return STATIC_ASSET_EXT_RE.test(pathname);
}

function hasNoStoreOrPrivate(response) {
  const cc = (response.headers && response.headers.get('Cache-Control')) || '';
  const lower = cc.toLowerCase();
  return lower.includes('no-store') || lower.includes('private');
}

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME).then((cache) =>
      cache.addAll(['/fin-icon.png', '/favicon.svg', '/manifest.webmanifest']).catch(() => undefined),
    ),
  );
  self.skipWaiting();
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k))),
      )
      .then(() => self.clients.claim()),
  );
});

self.addEventListener('message', (event) => {
  if (event.data && event.data.type === 'FIN_PURGE_CACHES') {
    event.waitUntil(
      caches.keys().then((keys) => Promise.all(keys.map((k) => caches.delete(k)))),
    );
  }
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (!req || req.method !== 'GET') return;
  if (req.mode === 'navigate') return;

  let url;
  try {
    url = new URL(req.url);
  } catch {
    return;
  }

  if (url.origin !== self.location.origin) return;
  if (!isCacheableStaticPath(url.pathname)) return;

  event.respondWith(
    caches.open(CACHE_NAME).then(async (cache) => {
      const cached = await cache.match(req);
      if (cached) return cached;

      const res = await fetch(req);
      if (res && res.ok && res.type === 'basic' && !hasNoStoreOrPrivate(res)) {
        await cache.put(req, res.clone());
      }
      return res;
    }),
  );
});
