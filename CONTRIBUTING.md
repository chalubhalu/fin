# Contributing to Fin - Personal Wealth

Thank you for helping make **Fin - Personal Wealth** a rock-solid, privacy-preserving, first-principles financial command center! By participating in this repository, you agree to abide by our [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

---

## Development Setup

### Prerequisites
- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/) *(uses `sqlcipher3>=0.6.5` prebuilt binary wheels on macOS/Linux/Windows; system `sqlcipher`/`libsqlcipher-dev` is only needed when building from source on unsupported architectures)*
- **Node.js 20+** (Node 22 recommended) and `pnpm` (`corepack enable`)
- **Gitleaks** (`brew install gitleaks` on macOS) for secret scanning

### Quick Install & Local Dev Servers

```bash
# Install backend + frontend dependencies
make setup

# Terminal 1: FastAPI backend with hot reload (127.0.0.1:8420)
make dev-backend

# Terminal 2: Vite React frontend dev server (proxies /api to 127.0.0.1:8420)
make dev-frontend
```

Or build and run everything in a single command:

```bash
./start.sh
```

---

## Modular Repository Architecture (`v3.8.0`)

Fin organizes core domain logic into focused packages behind backward-compatible facades so contributors can work in small, isolated modules without touching unrelated code:

```text
Fin/
├── start.sh                              # One-click macOS/Linux bootstrap & launcher
├── backend/
│   ├── alembic/                          # SQLCipher-safe Alembic migrations (render_as_batch=True)
│   │   ├── env.py                        # Accepts unlocked VaultRuntime SQLCipher connection only
│   │   └── versions/                     # Ordered schema revisions (starting from 0001_v350_baseline.py)
│   └── app/
│       ├── main.py                       # FastAPI app, Host/Origin middleware, CSP headers, static SPA serving
│       ├── config.py                     # Runtime Settings (FIN_* env vars, FIN_QUOTE_PROVIDER, loopback/remote guardrails)
│       ├── data/tax_tables/              # Year-versioned IRS federal tax JSON tables (2025.json, 2026.json)
│       ├── db/                           # SQLCipher engine, models/ package, migrate.py, legacy_backfills.py, scoped queries
│       ├── routers/                      # Versioned /api/v1/* endpoints
│       └── services/
│           ├── analytics/                # Net worth, portfolio, quant/TLH, loan amortization & Cashflow Sankey (facade: portfolio_math.py)
│           ├── cashflow/                 # recurring.py, flex_budget.py, insights.py (facade: cashflow_service.py)
│           ├── ingestion/                # router.py, extractors.py, postprocess.py (facade: document_pipeline.py)
│           ├── plaid/                    # accounts_and_txns.py, investments_and_liabilities.py (facade: plaid_service.py)
│           ├── planning/                 # calendar.py, goals.py, estate_strategies.py (facade: planning_service.py)
│           ├── market_data.py            # Quote & history chain (yfinance w/ circuit breaker -> Stooq -> CoinGecko)
│           ├── tax_tables.py & tax_service.py   # 50 states + DC + Non-US, 5 filing statuses, year-versioned JSON IRS tables
│           ├── llm_provider.py           # Loopback-only Local LLM manager (Ollama / LM Studio / llama.cpp / MLX)
│           ├── rag_search.py & rag_service.py   # Local BM25 search, document vault CRUD & previews
│           ├── tx_classifier.py & transfer_matcher.py # Canonical transaction roles & double-entry transfer pairing
│           ├── plaid_service.py & statement_scanner.py # Encrypted Plaid sync & PDF/CSV/OFX/XLSX parsers
│           └── finance_audit_service.py  # 13-check deterministic first-principles finance audit
├── frontend/
│   ├── public/                           # PWA manifest.webmanifest & static-only sw.js (/api/* strictly bypassed)
│   └── src/
│       ├── features/                     # Overview, Portfolio, Cashflow, Transactions, Accounts, Documents, Tax, Forecast, Settings
│       ├── components/                   # Shared UI primitives, SensitiveValue & privacy-masked inputs
│       ├── lib/demo/                     # fixtures.ts, state.ts, routes/*.ts (facade: demo-api.ts)
│       └── types/schemas/                # Domain-split Zod schemas (facade: types/api.ts)
└── tests/
    ├── connectors/                       # Aggregator & connector contract tests
    ├── invariants/                       # Cross-surface mathematical & accounting invariant suites
    ├── parsers/                          # CSV/OFX/PDF/XLSX parser & formula-injection tests
    └── security/                         # SEC-01 hygiene, auth, CSRF, host-header, SW & remote-mode tests
```

---

## SQLCipher-Safe Alembic Migrations

Fin encrypts its SQLite database with **SQLCipher AES-256**, so standard offline Alembic CLI commands cannot open `vault.sqlcipher` directly. Instead, migrations run programmatically inside `ensure_schema()` (`backend/app/db/migrate.py`) against the already-unlocked `VaultRuntime` connection using `render_as_batch=True`:

1. Update the SQLAlchemy model in the appropriate module under `backend/app/db/models/` (`core.py`, `ledger.py`, `planning.py`, or `documents.py`) and ensure `models/__init__.py` exports any new model class.
2. Add a new revision file under `backend/alembic/versions/` (e.g., `0002_<short_description>.py`) setting `down_revision` to the previous revision ID.
3. Always use `with op.batch_alter_table("...") as batch_op:` for SQLite/SQLCipher column modifications so `render_as_batch=True` works cleanly.
4. Keep `upgrade()` idempotent or guarded against existing columns where legacy vaults are auto-stamped.
5. **Never** open plaintext SQLite temp files or pass passphrases on CLI flags.
6. Add a synthetic test in `backend/tests/` verifying both:
   - A **fresh vault** initializes cleanly at Alembic `head`.
   - A **legacy pre-migration vault** upgrades cleanly to `head` with zero data loss.

---

## Good First Issues & High-Impact Ways to Contribute

New to the codebase? These self-contained areas are great starting points:

- **Institution Statement Parsers (`parser` / `good first issue`):** Add CSV, OFX/QFX, XLSX, or PDF presets in `backend/app/services/statement_scanner.py` or `import_service.py` with 100% synthetic golden fixtures under `tests/parsers/`. Use our [Institution Parser Request](.github/ISSUE_TEMPLATE/institution_parser.yml) template to propose one.
- **Annual Tax Tables & State Refinements (Formal Source of Truth):**
  - Federal brackets and standard deductions are sourced cleanly from [`PolicyEngine/policyengine-us`](https://github.com/PolicyEngine/policyengine-us) (`gov/irs/income/bracket.yaml` & `gov/irs/deductions/standard/amount.yaml`), which cross-references official **IRS Revenue Procedures** (`rp-24-40.pdf`, `rp-25-32.pdf`, `rp-26-35.pdf`).
  - Run `cd backend && uv run python ../scripts/sync_tax_tables.py --years 2025 2026 2027` to regenerate or verify `backend/app/data/tax_tables/<year>.json`, or `--check` in CI.
  - [`.github/workflows/sync-tax-tables.yml`](.github/workflows/sync-tax-tables.yml) automatically checks every **November 1** (and via manual `workflow_dispatch`) and opens a PR for reviewer sign-off against the published IRS Revenue Procedure PDFs.
- **Optional Official Market Data APIs (`FIN_FINNHUB_API_KEY` / `FIN_TIINGO_API_KEY`):**
  - Out of the box, Fin uses `yfinance` (guarded by a 3-failure / `600s` circuit breaker) → **Stooq CSV** → **CoinGecko** with zero keys.
  - For higher availability and official REST endpoints without Yahoo scraping fragility, set optional free-tier keys (`FIN_FINNHUB_API_KEY` for `60 req/min` real-time US stock/ETF quotes via `finnhub.io`; `FIN_TIINGO_API_KEY` for `50 req/hr` batched IEX quotes & 30+ yr weekly history via `api.tiingo.com`), or override `FIN_QUOTE_PROVIDER` (`auto` | `finnhub` | `tiingo` | `stooq` | `offline`). Both hosts remain blocked when **Strict Offline Mode** is toggled on.
- **Offline Merchant Badges:** Add curated offline merchant monogram/color rules to `frontend/src/components/ui/MerchantBadge.tsx` (zero external network calls).
- **Mobile & PWA Polish:** Improve `360×800` / `390×844` responsive layouts, keyboard navigation, and dark-mode contrast across `frontend/src/features/`.
- **Cross-Surface Accounting Invariants:** Add new invariant assertions under `tests/invariants/` verifying zero drift between Net Worth, Portfolio, Cashflow, and Ledger Network.

---

## Engineering & Security Rules (`SEC-01`)

1. **100% Synthetic Data Only (`SEC-01`):**
   - **Never** commit real names, real account numbers, real statement exports, personal email addresses, API tokens, or real financial figures in code, fixtures, docs, screenshots, or commit messages.
   - Use clearly synthetic personas (e.g., *Alex Rivera*, *Jordan Chen*) and synthetic amounts/institutions in all tests and fixtures.
   - **Never** read or modify `~/.local/share/fin/` from tests or developer scripts — always use isolated temporary `FIN_DATA_DIR` paths.
2. **Exact Financial Math:**
   - Store and compute all currency amounts as **integer minor units (cents)**.
   - Use `decimal.Decimal` with `ROUND_HALF_EVEN` for conversions, share quantities, prices, and percentages. Never use IEEE-754 `float` for money math.
3. **Frontend Privacy & PWA Isolation:**
   - Wrap all monetary and sensitive account figures in `SensitiveValue` (and use privacy-masked inputs) so `privacyMode` works consistently.
   - Keep `frontend/public/sw.js` static-only — `/api/*` must **always** bypass the Service Worker cache and honor `Cache-Control: no-store`.
   - Use existing CSS design tokens and include Vitest coverage for new components.
4. **Canonical Source of Truth:**
   - Route transaction role classification through `tx_classifier.py` and keep `backend/app/services/analytics/` aligned with `tests/invariants/`.

---

## Verification Commands

Run all verification suites before opening a pull request:

```bash
# Full backend, frontend, and QA suite
make test

# Backend lint (all configured ruff rules)
cd backend && uv run ruff check app

# Frontend lint, tests & production build
cd frontend && pnpm run lint && pnpm test -- --run && pnpm run build

# Cross-surface financial & math invariants
cd backend && uv run pytest ../tests/invariants/

# Secret scan + .gitignore hygiene verification
make security-scan
```

## Pull Request Checklist

- [ ] All tests pass (`make test` and `cd backend && uv run pytest ../tests/invariants/`).
- [ ] Backend lint (`cd backend && uv run ruff check app`) and frontend lint/build (`cd frontend && pnpm run lint && pnpm run build`) pass with 0 errors.
- [ ] Secret & hygiene scan passes (`make security-scan`).
- [ ] Zero real PII, credentials, or production vault references (`SEC-01`).
- [ ] All money math uses integer minor units + `Decimal` (no floats).
- [ ] Relevant documentation (`README.md`, `CONTRIBUTING.md`, `docs/architecture/`, `CHANGELOG.md`) is updated if behavior or endpoints changed.
