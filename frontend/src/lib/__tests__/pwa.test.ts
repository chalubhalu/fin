import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  isApiRequestPath,
  isStaticCacheableAsset,
  purgeStaticCaches,
  shouldCacheStaticResponse,
} from '../pwa';

async function loadPublicTools() {
  const fsMod = 'node:fs';
  const pathMod = 'node:path';
  const urlMod = 'node:url';
  const fs = (await import(/* @vite-ignore */ fsMod)) as {
    readFileSync: (p: string, enc: string) => string;
    existsSync: (p: string) => boolean;
  };
  const path = (await import(/* @vite-ignore */ pathMod)) as {
    dirname: (p: string) => string;
    join: (...parts: string[]) => string;
  };
  const { fileURLToPath } = (await import(/* @vite-ignore */ urlMod)) as {
    fileURLToPath: (u: string) => string;
  };
  const publicDir = path.join(path.dirname(fileURLToPath(import.meta.url)), '../../../public');
  return {
    readPublic: (relPath: string) => fs.readFileSync(path.join(publicDir, relPath), 'utf8'),
    publicExists: (relPath: string) => fs.existsSync(path.join(publicDir, relPath)),
  };
}

describe('PWA manifest & Service Worker security invariants', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('provides a valid installable manifest.webmanifest with existing icon assets', async () => {
    const { readPublic, publicExists } = await loadPublicTools();
    const raw = readPublic('manifest.webmanifest');
    const manifest = JSON.parse(raw) as {
      name: string;
      short_name: string;
      display: string;
      theme_color: string;
      icons: Array<{ src: string; type: string }>;
    };

    expect(manifest.name).toBe('Fin - Personal Wealth');
    expect(manifest.short_name).toBe('Fin');
    expect(manifest.display).toBe('standalone');
    expect(manifest.theme_color).toBe('#0f172a');
    expect(manifest.icons.length).toBeGreaterThanOrEqual(2);

    for (const icon of manifest.icons) {
      const rel = icon.src.replace(/^\/+/, '');
      expect(publicExists(rel)).toBe(true);
    }
  });

  it('enforces static-only cache policy in pwa helpers', () => {
    expect(isApiRequestPath('/api/v1/accounts')).toBe(true);
    expect(isApiRequestPath('/api')).toBe(true);
    expect(isApiRequestPath('/assets/index.js')).toBe(false);

    expect(isStaticCacheableAsset('http://localhost/assets/main-123.js', 'http://localhost')).toBe(
      true,
    );
    expect(isStaticCacheableAsset('http://localhost/fin-icon.png', 'http://localhost')).toBe(true);
    expect(isStaticCacheableAsset('http://localhost/api/v1/auth/me', 'http://localhost')).toBe(
      false,
    );
    expect(isStaticCacheableAsset('http://localhost/', 'http://localhost')).toBe(false);
    expect(isStaticCacheableAsset('http://localhost/index.html', 'http://localhost')).toBe(false);
    expect(isStaticCacheableAsset('https://evil.example/assets/a.js', 'http://localhost')).toBe(
      false,
    );

    expect(
      shouldCacheStaticResponse(
        'http://localhost/assets/main-123.js',
        'GET',
        new Headers({ 'Cache-Control': 'public, max-age=31536000, immutable' }),
      ),
    ).toBe(true);
    expect(
      shouldCacheStaticResponse(
        'http://localhost/assets/main-123.js',
        'POST',
        new Headers({ 'Cache-Control': 'public' }),
      ),
    ).toBe(false);
    expect(
      shouldCacheStaticResponse(
        'http://localhost/assets/main-123.js',
        'GET',
        new Headers({ 'Cache-Control': 'no-store' }),
      ),
    ).toBe(false);
    expect(
      shouldCacheStaticResponse(
        'http://localhost/assets/main-123.js',
        'GET',
        new Headers({ 'Cache-Control': 'private, max-age=60' }),
      ),
    ).toBe(false);
    expect(
      shouldCacheStaticResponse(
        'http://localhost/api/v1/net-worth/summary',
        'GET',
        new Headers({ 'Cache-Control': 'public' }),
      ),
    ).toBe(false);
  });

  it('purges CacheStorage entries and notifies active Service Worker controller on vault lock', async () => {
    const postMessage = vi.fn();
    const deleteMock = vi.fn().mockResolvedValue(true);
    const keysMock = vi.fn().mockResolvedValue(['fin-static-v1', 'fin-legacy']);

    Object.defineProperty(navigator, 'serviceWorker', {
      configurable: true,
      value: { controller: { postMessage } },
    });
    Object.defineProperty(window, 'caches', {
      configurable: true,
      value: { keys: keysMock, delete: deleteMock },
    });

    await purgeStaticCaches();

    expect(postMessage).toHaveBeenCalledWith({ type: 'FIN_PURGE_CACHES' });
    expect(keysMock).toHaveBeenCalledTimes(1);
    expect(deleteMock).toHaveBeenCalledWith('fin-static-v1');
    expect(deleteMock).toHaveBeenCalledWith('fin-legacy');
  });

  it('executes public/sw.js and verifies /api/*, HTML navigation, and no-store/private bypass', async () => {
    const { readPublic } = await loadPublicTools();
    const swCode = readPublic('sw.js');
    const listeners = new Map<string, (event: unknown) => void>();
    const store = new Map<string, Map<string, unknown>>();

    const openCache = async (name: string) => {
      if (!store.has(name)) store.set(name, new Map());
      const bucket = store.get(name)!;
      return {
        match: async (req: { url: string }) => bucket.get(req.url),
        put: async (req: { url: string }, res: unknown) => {
          bucket.set(req.url, res);
        },
        addAll: async () => undefined,
      };
    };

    const fetchMock = vi.fn(async (req: { url: string }) => {
      const cc = req.url.includes('nostore')
        ? 'no-store'
        : req.url.includes('private')
          ? 'private, max-age=60'
          : 'public, max-age=31536000';
      return {
        ok: true,
        type: 'basic',
        headers: new Headers({ 'Cache-Control': cc }),
        clone() {
          return this;
        },
      };
    });

    const selfMock = {
      location: { origin: 'http://localhost' },
      addEventListener: (type: string, fn: (event: unknown) => void) => {
        listeners.set(type, fn);
      },
      skipWaiting: vi.fn(),
      clients: { claim: vi.fn() },
    };

    const runSw = new Function('self', 'fetch', 'caches', swCode) as (
      selfArg: unknown,
      fetchArg: unknown,
      cachesArg: unknown,
    ) => void;
    runSw(selfMock, fetchMock, {
      open: openCache,
      keys: async () => Array.from(store.keys()),
      delete: async (k: string) => store.delete(k),
    });

    const onFetch = listeners.get('fetch')!;
    expect(onFetch).toBeTypeOf('function');

    // 1. /api/* request must bypass SW completely
    const apiRespond = vi.fn();
    onFetch({
      request: { url: 'http://localhost/api/v1/net-worth/summary', method: 'GET', mode: 'cors' },
      respondWith: apiRespond,
    });
    expect(apiRespond).not.toHaveBeenCalled();

    // 2. HTML navigation must bypass SW completely
    const navRespond = vi.fn();
    onFetch({
      request: { url: 'http://localhost/', method: 'GET', mode: 'navigate' },
      respondWith: navRespond,
    });
    expect(navRespond).not.toHaveBeenCalled();

    // 3. no-store asset must NOT be written into CacheStorage
    let pNoStore: Promise<unknown> | undefined;
    onFetch({
      request: { url: 'http://localhost/assets/nostore.js', method: 'GET', mode: 'no-cors' },
      respondWith: (p: Promise<unknown>) => {
        pNoStore = p;
      },
    });
    await pNoStore;
    expect(store.get('fin-static-v1')?.has('http://localhost/assets/nostore.js')).toBeFalsy();

    // 4. private asset must NOT be written into CacheStorage
    let pPrivate: Promise<unknown> | undefined;
    onFetch({
      request: { url: 'http://localhost/assets/private.js', method: 'GET', mode: 'no-cors' },
      respondWith: (p: Promise<unknown>) => {
        pPrivate = p;
      },
    });
    await pPrivate;
    expect(store.get('fin-static-v1')?.has('http://localhost/assets/private.js')).toBeFalsy();

    // 5. public static JS asset IS cached and subsequent request avoids fetch()
    let pStatic1: Promise<unknown> | undefined;
    onFetch({
      request: { url: 'http://localhost/assets/vendor-abc.js', method: 'GET', mode: 'no-cors' },
      respondWith: (p: Promise<unknown>) => {
        pStatic1 = p;
      },
    });
    await pStatic1;
    expect(store.get('fin-static-v1')?.has('http://localhost/assets/vendor-abc.js')).toBe(true);

    const callsBeforeHit = fetchMock.mock.calls.length;
    let pStatic2: Promise<unknown> | undefined;
    onFetch({
      request: { url: 'http://localhost/assets/vendor-abc.js', method: 'GET', mode: 'no-cors' },
      respondWith: (p: Promise<unknown>) => {
        pStatic2 = p;
      },
    });
    await pStatic2;
    expect(fetchMock.mock.calls.length).toBe(callsBeforeHit);

    // 6. FIN_PURGE_CACHES message clears CacheStorage
    const onMessage = listeners.get('message')!;
    let purgeWait: Promise<unknown> | undefined;
    onMessage({
      data: { type: 'FIN_PURGE_CACHES' },
      waitUntil: (p: Promise<unknown>) => {
        purgeWait = p;
      },
    });
    await purgeWait;
    expect(store.size).toBe(0);
  });
});
