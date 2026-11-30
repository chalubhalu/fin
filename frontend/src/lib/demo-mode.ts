const DEMO_STORAGE_KEY = 'fin_browser_demo';

export function isDemoModeLocked(): boolean {
  try {
    return import.meta.env.VITE_DEMO_MODE === 'true';
  } catch {
    return false;
  }
}

export function isBrowserDemoMode(): boolean {
  if (isDemoModeLocked()) return true;
  if (typeof window === 'undefined') return false;
  try {
    const params = new URLSearchParams(window.location.search);
    const param = params.get('demo');
    if (param === '1' || param === 'true') return true;
    return window.sessionStorage.getItem(DEMO_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

export function enableBrowserDemoMode(): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.setItem(DEMO_STORAGE_KEY, '1');
  } catch {
    // ignore storage errors
  }
}

export function disableBrowserDemoMode(): void {
  if (typeof window === 'undefined') return;
  try {
    window.sessionStorage.removeItem(DEMO_STORAGE_KEY);
    const url = new URL(window.location.href);
    if (url.searchParams.has('demo')) {
      url.searchParams.delete('demo');
      window.history.replaceState({}, '', url.toString());
    }
  } catch {
    // ignore storage/history errors
  }
}
