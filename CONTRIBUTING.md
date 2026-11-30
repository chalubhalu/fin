# Contributing to Fin - Personal Wealth

Thank you for helping make **Fin - Personal Wealth** a rock-solid, privacy-preserving, first-principles financial command center.

## Development Setup

### Prerequisites
- **Python 3.12+** and [`uv`](https://docs.astral.sh/uv/)
- **Node.js 20+** (Node 22 recommended) and `pnpm` (`corepack enable`)
- **SQLCipher** (`brew install sqlcipher` on macOS; `sudo apt-get install -y sqlcipher libsqlcipher-dev` on Debian/Ubuntu)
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

## Modular Repository Architecture

```text
Fin/
├── start.sh                        # One-click macOS/Linux bootstrap & launcher
├── backend/app/
│   ├── main.py                     # FastAPI app, Host/Origin middleware, CSP headers, static SPA serving
│   ├── config.py                   # Runtime Settings (FIN_* env vars, loopback/remote guardrails)
│   ├── db/                         # SQLCipher engine, SQLAlchemy models, idempotent migrations, scoped queries
│   ├── routers/                    # Versioned /api/v1/* endpoints
│   └── services/
│       ├── analytics/              # Modular net worth, portfolio, and cashflow Sankey math (facade: portfolio_math.py)
│       ├── tx_classifier.py        # Canonical transaction role classifier
│       ├── transfer_matcher.py     # Double-entry internal transfer pairing
│       ├── plaid_service.py        # Read-only encrypted Plaid Link & sync
│       ├── statement_scanner.py    # PDF/CSV/OFX/XLSX statement parser & commit pipeline
│       ├── document_pipeline.py    # Document -> Tax, Cashflow, Portfolio & Transactions routing
│       ├── rag_service.py          # Local BM25 search & SHA-256 deduplicated document vault
│       └── finance_audit_service.py# 12-check deterministic first-principles finance audit
├── frontend/src/
│   ├── features/                   # Feature modules (overview, portfolio, cashflow, accounts, documents, rules, tax, planning, settings)
│   └── components/                 # Shared UI primitives & SensitiveValue (privacyMode masking)
└── tests/
    ├── connectors/                 # Aggregator & connector contract tests
    ├── invariants/                 # Cross-surface mathematical & accounting invariant suites
    ├── parsers/                    # CSV/OFX/PDF/XLSX parser & formula-injection tests
    └── security/                   # SEC-01 hygiene, auth, CSRF, host-header & remote-mode tests
```

## Engineering & Security Rules (`SEC-01`)

1. **100% Synthetic Data Only (`SEC-01`)**:
   - **Never** commit real names, real account numbers, real statement exports, personal email addresses, API tokens, or real financial figures in code, fixtures, docs, screenshots, or commit messages.
   - Use clearly synthetic personas (e.g., *Alex Rivera*, *Jordan Chen*) and synthetic amounts/institutions in all tests and fixtures.
   - **Never** read or modify `~/.local/share/fin/` from tests or developer scripts — always use isolated temporary `FIN_DATA_DIR` paths.
2. **Exact Financial Math**:
   - Store and compute all currency amounts as **integer minor units (cents)**.
   - Use `decimal.Decimal` with `ROUND_HALF_EVEN` for conversions, share quantities, prices, and percentages. Never use IEEE-754 `float` for money math.
3. **Frontend Privacy & Accessibility**:
   - Wrap all monetary and sensitive account figures in `SensitiveValue` so `privacyMode` masking works consistently.
   - Use existing CSS design tokens and include Vitest coverage for new components and calculations.
4. **Canonical Source of Truth**:
   - Route transaction role classification through `tx_classifier.py` and keep `backend/app/services/analytics/` aligned with `tests/invariants/`.

## Verification Commands

Run all verification suites before opening a pull request:

```bash
# Full backend, frontend, and QA suite
make test

# Individual suites
make test-backend
make test-frontend
make test-qa

# Cross-surface financial & math invariants
cd backend && uv run pytest ../tests/invariants/

# Production frontend build
make build-frontend

# Secret scan + .gitignore hygiene verification
make security-scan
```

## Pull Request Checklist

- [ ] All tests pass (`make test` and `cd backend && uv run pytest ../tests/invariants/`).
- [ ] Frontend production build succeeds (`make build-frontend`).
- [ ] Secret & hygiene scan passes (`make security-scan`).
- [ ] Zero real PII, credentials, or production vault references (`SEC-01`).
- [ ] All money math uses integer minor units + `Decimal` (no floats).
- [ ] Relevant documentation (`README.md`, `docs/architecture/`, `CHANGELOG.md`) is updated if behavior or endpoints changed.
