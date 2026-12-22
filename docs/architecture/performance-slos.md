# Fin Performance & Latency SLOs (v3.13.0)

> **Goal:** Crisp, ultra-low-latency consumer-fintech responsiveness on both local macOS/desktop and Tailscale mobile (`390×844` / `360×800`).

---

## 1. Critical User Journey (CUJ) SLO Table

| CUJ ID | Critical User Journey | p50 Target | p95 SLO (Hard Gate) | Verification |
|---|---|---:|---:|---|
| **CUJ-01** | Health & Auth Session Check (`/api/v1/health`, `/api/v1/auth/me`) | `< 5 ms` | `< 15 ms` | `test_v3130_performance_slos.py` |
| **CUJ-02** | Overview Primary Read (`net-worth/summary`, `net-worth/realtime`, `net-worth/history`) | `< 20 ms` warm / `< 60 ms` cold | `< 50 ms` warm / `< 150 ms` cold | `Server-Timing` + pytest SLO suite |
| **CUJ-03** | Tab Switch — Taxes (`/api/v1/tax/estimate` incl. reconciliation) | `< 15 ms` warm / `< 50 ms` cold | `< 40 ms` warm / `< 120 ms` cold | `Server-Timing` + pytest SLO suite |
| **CUJ-04** | Tab Switch — Plan / Forecast (`/api/v1/projections/forecast`, `/assumptions`) | `< 15 ms` warm / `< 60 ms` cold | `< 40 ms` warm / `< 150 ms` cold | `Server-Timing` + pytest SLO suite |
| **CUJ-05** | Plan Interactive Modeling (`POST /api/v1/projections/simulate` + slider UI) | `< 16 ms` UI / `< 25 ms` API | `< 50 ms` UI / `< 100 ms` API | Client optimistic curve + pytest SLO suite |
| **CUJ-06** | Monte Carlo Bands (`/api/v1/projections/monte-carlo`) | `< 20 ms` warm / `< 60 ms` cold | `< 60 ms` warm / `< 150 ms` cold | `Server-Timing` + pytest SLO suite |
| **CUJ-07** | Portfolio & Cashflow Summary (`/api/v1/portfolio/summary`, `/api/v1/cashflow/summary`) | `< 15 ms` warm / `< 60 ms` cold | `< 40 ms` warm / `< 150 ms` cold | `Server-Timing` + pytest SLO suite |
| **CUJ-08** | Advisor Time-to-First-SSE-Event (`user_message` + `sources`) | `< 50 ms` | `< 150 ms` | Unbuffered SSE (GZip bypassed on `/stream`) |
| **CUJ-09** | Button / Toggle / Scope Switch Interaction (UI INP) | `< 16 ms` | `< 50 ms` | `keepPreviousData`, idle chunk & query prefetch |

---

## 2. Architectural Enablers

1. **Write-Invalidated Short-TTL Read Cache (`backend/app/services/read_cache.py`):**
   - Caches expensive read-only analytics (`compute_realtime_net_worth`, `compute_portfolio`, `compute_cashflow_summary`, `compute_tax_estimate`, `generate_recommendations`, `simulate_forecast`, `simulate_monte_carlo`) keyed by `(generation, household_id, user_id, scope, namespace, extra_key)` with a `30s` TTL.
   - Any mutating HTTP request (`POST`/`PUT`/`PATCH`/`DELETE`, excluding read-only `/projections/simulate`) atomically bumps the cache generation so writes are reflected **immediately** with zero stale reads.
2. **Response-Time Telemetry (`Server-Timing` & `X-Response-Time-Ms`):**
   - Every HTTP response emits `Server-Timing: app;dur=<ms>` and `X-Response-Time-Ms: <ms>` so p50/p95 can be measured directly in Chrome DevTools or automated tests.
3. **Unbuffered SSE Middleware:**
   - `_SSESafeGZipMiddleware` bypasses GZip on **all** streaming paths (`path.endswith("/stream")`), eliminating Advisor token buffering.
4. **Larger SQLCipher Decrypted Page Cache (`PRAGMA cache_size = -32000`):**
   - Keeps `32 MB` of hot decrypted pages in memory across the connection pool.
5. **Frontend Zero-Wait Navigation & 60fps Interactions:**
   - Idle preloading of primary lazy JS bundles (`Overview`, `Taxes`, `Advisor`, `Plan`) + top-4 React Query caches post-unlock.
   - Mobile bottom-nav `onPointerDown` prefetch (matching desktop `onMouseEnter`).
   - Instant client-side compound curve preview while dragging Plan sliders/DRIP toggle (`0ms` frame latency) reconciled with authoritative backend simulation.
   - Pruned redundant Net Worth view toggles (`Nominal` view & `Table` view) so both Home and Plan stay focused on one crisp, high-value Net Worth curve.
