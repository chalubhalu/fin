<p align="center">
  <img src="docs/marketing/fin-icon.png" width="88" alt="Fin - Personal Wealth" />
</p>

# Fin - Personal Wealth

**Sure's UX. Beancount's Math. Zero Cloud. Built-In Tax & Quant Engine.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-0F766E.svg)](https://chalubhalu.github.io/fin/)
[![Python 3.12+](https://img.shields.io/badge/Python-3.12%2B-3776AB.svg)](https://www.python.org/)
[![React 19 + TypeScript](https://img.shields.io/badge/Frontend-React%2019%20%2B%20TS-61DAFB.svg)](frontend/package.json)
[![Storage: SQLCipher AES-256](https://img.shields.io/badge/Vault-SQLCipher%20AES--256-0F766E.svg)](SECURITY.md)
[![Telemetry: Zero](https://img.shields.io/badge/Cloud%20Telemetry-Zero-16A34A.svg)](SECURITY.md)

> **Try it live (zero download):** [**Launch the interactive GitHub Pages Demo →**](https://chalubhalu.github.io/fin/) *(100% synthetic household data running in your browser)*

Fin is a privacy-first, mathematically audited personal and household wealth command center—combining **Sure/Monarch-grade UX** (customizable drag-and-drop dashboard, exact penny split transactions, bulk edit & tags, visual `IF/THEN` rules, encrypted receipts, local Naive Bayes auto-categorizer, and loan amortization simulator) with **Beancount-grade exact integer-cent math** inside a single **AES-256 SQLCipher encrypted vault** unlocked with **Argon2id** key envelopes.

### What Fin Does That Sure Doesn't

- **First-Class Couple & Partner Architecture (`Household | Mine | Partner`):** Unlike Sure's flat shared-household pool (where invited members see everything and ownership attribution / partner privacy walls remain open feature requests), Fin gives each partner **their own Argon2id passphrase & key envelope**, instant **`Household | Mine | Partner`** scoping across every screen, **Private vs. Shared visibility walls** + custom **joint split %**, **MFJ joint tax & age-aware retirement limit modeling**, **cross-partner 30-day IRA/401(k) wash-sale harvesting detection**, and **per-partner Action Checklists**.
- **Single-File AES-256 SQLCipher Vault + Argon2id:** Your entire financial life—including uploaded PDFs, paystubs, receipts, and `.finbackup` archives—is encrypted at rest on your hardware (`0600`/`0700` permissions, zero cloud DB).
- **Privacy Egress Monitor & Strict Offline Mode:** Inspect every outbound network call in real time against a strict allowlist, or flip **Strict Offline Mode** to block all external sockets before they open.
- **Privacy-Masked Monetary Inputs:** One-click Privacy Mode masks both displayed balances (`SensitiveValue`) and live typed monetary inputs (`CurrencyInput`).
- **41+ Form Tax Packet Sub-Document Parser & 2025 Linking:** Drop a multi-form Federal + CA tax packet PDF and get sub-document page citations, 110% safe harbor calculation, and automatic prior-year tax linking.
- **Quantitative Portfolio & Cross-Partner Wash-Sale TLH:** Exact `Decimal` TWRR/XIRR, `SPY`/`VTI` benchmarks, and Household Tax-Loss Harvesting that scans **both partners' IRAs/401(k)s** for 30-day wash-sale risks.
- **500-Path Monte Carlo + Balanced Double-Entry Sankey:** Probabilistic P10/P50/P90 stress testing and 4-level Cashflow Sankeys with a built-in 13-check Finance System Audit.
- **Local `fin-mcp` Server & Zero-Server GitHub Pages Demo:** Read-only `127.0.0.1` MCP server for local AI assistants, plus a 100% synthetic zero-download browser demo.

---

## Product Demo & Screenshots

<video src="docs/marketing/fin-demo.mp4" controls width="100%"></video>

> **Watch the full walkthrough:** [`docs/marketing/fin-demo.mp4`](docs/marketing/fin-demo.mp4) (`1440×900` H.264, 47s) · **Timestamped Script:** [`docs/marketing/demo-script.md`](docs/marketing/demo-script.md)
> *(All screenshots and demo data use the 100% synthetic Rivera–Chen test household.)*

| Overview Dashboard | Portfolio by Account |
| :---: | :---: |
| ![Overview Dashboard](docs/marketing/frames/01-overview-dashboard.png) | ![Portfolio by Account](docs/marketing/frames/02-portfolio-by-account.png) |
| **Cashflow Money Flow Sankey** | **Ledger Network & Data Health** |
| ![Cashflow Sankey](docs/marketing/frames/03-cashflow-sankey.png) | ![Ledger Network](docs/marketing/frames/04-cashflow-ledger-health.png) |
| **YTD Paystub Cashflow Model** | **Smart Rules & Live Dry-Run** |
| ![Cashflow Model](docs/marketing/frames/05-cashflow-model.png) | ![Smart Rules](docs/marketing/frames/06-transactions-smart-rules.png) |

<p align="center">
  <strong>Encrypted Document Vault &amp; Offline BM25 RAG</strong><br/>
  <img src="docs/marketing/frames/07-documents-vault-rag.png" alt="Encrypted Document Vault and Offline BM25 RAG" width="85%"/>
</p>

---

## Key Capabilities

- **Hardware-Local Encrypted Vault (`SQLCipher` + `Argon2id`):** Every balance, transaction, holding, paystub, tax profile, and uploaded PDF/XLSX lives encrypted at rest in `vault.sqlcipher` with per-member key envelopes in `vault.key.json`.
- **Household Privacy & Scope Isolation:** Instant switcher between **Household**, **Mine**, and **Partner** scopes, private account isolation, and one-keystroke **Privacy Mode** masking (`SensitiveValue`).
- **Exact Integer Minor-Unit Math:** Every monetary calculation uses integer cents and `decimal.Decimal` (`ROUND_HALF_EVEN`)—zero IEEE-754 floating-point drift.
- **Plaid BYOK + Universal Statement Drop + Manual Entry:** Read-only **Plaid Link** (`transactions`, `investments`, `liabilities`) as the primary automated bank/brokerage connection, paired with first-class **Universal Statement Drop** (`.pdf`, `.xlsx`, `.csv`, `.ofx`, `.qfx`) and **Manual Entry**.
- **Double-Entry Cashflow & Ledger Network:** Canonical transaction classification (`tx_classifier.py`), automatic internal transfer pairing (`transfer_matcher.py`), 4-level Cashflow Sankey, and 6-check Cashflow Data Health verification.
- **First-Principles Finance System Audit:** Built-in 13-check deterministic audit (`Settings → Run Finance Audit`) proving mathematical parity across Net Worth, Portfolio, Cashflow, and Annual Goals.

---

## Try Interactive Browser Demo (Zero Download)

Want to explore Fin immediately without cloning, installing Python/Node, or creating a local vault?

- **1-Click Browser Demo:** Open the GitHub Pages static build (deployed via [`.github/workflows/pages.yml`](.github/workflows/pages.yml) with `VITE_DEMO_MODE=true`) or click **"Explore Interactive Demo (No Setup Required)"** right on the local Vault Gate (`VaultGate.tsx`) or append `?demo=1`.
- **100% Synthetic Household Data (`SEC-01`):** Runs entirely in-browser with zero backend calls, zero telemetry, and full interactive charts, Cashflow Sankey, Tax 2025 Filed Return sub-documents, Portfolio, Checklist, and Finance Audit.

---

## Ecosystem Comparison

| Capability | **Fin** | Maybe / Sure | Actual Budget | Wealthfolio | Ghostfolio | Firefly III |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Couple / Partner Scopes & Private Walls** | **Yes** (`Mine/Partner/Household + Split %`) | Flat pool only | No | No | No | No |
| **AES-256 SQLCipher Encrypted Vault** | **Yes** | No | No | No | No | No |
| **Exact Integer-Cent / Decimal Math** | **Yes** | Partial | Yes | Partial | Partial | Partial |
| **Built-In 13-Check Finance Audit** | **Yes** | No | No | No | No | No |
| **Plaid BYOK (Encrypted Locally)** | **Yes** | Yes (server) | Plugin | No | No | Importer |
| **Universal `.pdf/.xlsx/.csv/.ofx` Drop** | **Yes** | CSV only | CSV/OFX | CSV | CSV | CSV |
| **Multi-Form Tax Packet Parser & 2025 Linking** | **Yes** | No | No | No | No | No |
| **Double-Entry Cashflow Sankey & Paystub Model** | **Yes** | Basic | No | No | No | Basic |
| **Zero-Server Static Browser Demo** | **Yes** | Hosted server | Demo | No | Demo | Demo |

---

## One-Click Local Quickstart

### Prerequisites
- [`uv`](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh` or `brew install uv`)
- **Node.js 20+** (`brew install node@22` on macOS or [nodejs.org](https://nodejs.org/))
- *(Optional for dev/tests)* `sqlcipher` and `gitleaks`

### Run Locally (macOS & Linux)

```bash
git clone <repo-url>
cd Fin
./start.sh
```

`start.sh` automatically:
1. Verifies `uv` and Node.js (`>= 20`) are installed (printing 1-line install commands if missing).
2. Copies `.env.example` to `.env` if `.env` does not exist.
3. Syncs Python backend dependencies (`uv sync`) and builds the static React SPA (`frontend/dist`) if not yet built.
4. Starts the local Fin server on `http://127.0.0.1:8420`, waits for `/api/v1/health`, and opens your browser.

Useful flags:
- `./start.sh --build` — force dependency sync and fresh frontend production build
- `./start.sh --no-browser` — start the server without launching a browser window
- `./start.sh --port 8430` — bind to a custom local port
- `make run` — build frontend via `pnpm` and run `uvicorn`
- See [`docs/DESKTOP_BUILD.md`](docs/DESKTOP_BUILD.md) for packaging the native macOS `.app` / `.dmg` (`./scripts/build_macos_app.sh`).

### Docker Alternative (Tailscale Serve / Containerized)

`docker-compose.yml` binds strictly to `127.0.0.1:8420` by default, runs as a non-root read-only container with `cap_drop: ALL`, and persists your encrypted vault in `./fin-data`:

```bash
# Tailscale Serve HTTPS remote perimeter mode:
FIN_PUBLIC_ORIGIN=https://fin.your-tailnet.ts.net docker compose up --build

# Or local-only containerized mode:
FIN_DEPLOYMENT_MODE=local FIN_PUBLIC_ORIGIN=http://127.0.0.1:8420 docker compose up --build
```

---

## Step-by-Step Plaid API Key Setup Guide

Fin uses **Bring Your Own Keys (BYOK)** for Plaid so you never share bank credentials or API tokens with any third-party server. Your Plaid `client_id`, `secret`, and access tokens are **encrypted inside your local SQLCipher vault** (`PlaidConfigRecord`), never written to plaintext `.env` files.

1. **Create a Free Plaid Developer Account:**
   - Sign up at [dashboard.plaid.com](https://dashboard.plaid.com/).
2. **Copy Your API Keys:**
   - Navigate to **Developers → Keys** in the Plaid Dashboard.
   - Copy your **`client_id`** and either your **Sandbox `secret`** (unlimited free synthetic testing) or **Production `secret`** (Plaid's Trial / Limited Production tier provides up to **10 free live institutions**).
3. **Verify Enabled Products (Read-Only):**
   - In the Plaid Dashboard, ensure your account has access to **`transactions`**, **`investments`**, and **`liabilities`**.
   - Fin enforces strict read-only scopes (`READ_ONLY_PLAID_PRODUCTS = {"transactions", "investments", "liabilities"}`) and intentionally excludes write/transfer products such as `auth` payment initiation.
4. **Enter Keys in Fin:**
   - Unlock your vault and go to **Accounts → Connect Plaid**.
   - Select **Sandbox** or **Production (Trial Plan)**, paste your **Client ID** and **Secret**, and click **Save & Continue**.
   - Each household profile (**Mine** / **Partner**) stores its own encrypted Plaid credentials and 10-item Trial allowance.
5. **OAuth Redirect Notes:**
   - Fin loads Plaid Link (`link-initialize.js`) directly in your browser.
   - For institutions that use OAuth redirects, register your Fin origin in **Plaid Dashboard → Developers → API → Allowed redirect URIs** (e.g., `http://127.0.0.1:8420` for local Sandbox, or your `https://` Tailscale Serve origin for Production OAuth banks).
6. **Non-OAuth 2FA Institutions (`my529`, etc.) — Statement Mode:**
   - Certain institutions without OAuth (such as `my529` / Utah Educational Savings Plan) require manual 2FA on sync and can lock or expire if polled in batch syncs.
   - Fin includes an automatic **7-day batch sync cooldown** for non-OAuth 2FA institutions and a one-click **Switch to Statement Mode** button on **Accounts** (`POST /api/v1/connections/{id}/switch-to-statement`), converting the connection to statement tracking (`csv_upload`) while keeping **100% of linked balances, holdings, and historical transactions intact**.

---

## Documents, `.xlsx` / `.pdf` / `.csv` & Watch Folder Guide

Fin works seamlessly with or without live aggregator connections:

- **Supported Formats:** `.pdf`, `.xlsx`, `.csv`, `.ofx`, `.qfx` (plus `.txt` and `.md` in the encrypted Document Vault).
- **YTD Paystub & W-2 Auto-Routing:**
  - Upload a PDF or text YTD paystub (including multi-column UKG / employer YTD pay summaries) in **Documents**.
  - Fin automatically parses gross earnings, RSU/GSU equity vesting, 401(k) pre-tax, 401(k) after-tax (Mega Backdoor), 401(k) employer match, and HSA contributions—populating **Cashflow → Model** with clickable source citations and feeding **Tax** projections.
- **Hardened Statement & `.xlsx` Ingestion:**
  - Brokerage, 401(k), HSA, checking, and credit card exports (`.pdf`, `.xlsx`, `.csv`, `.ofx`, `.qfx`) are scanned via `statement_scanner.py` and `xlsx_parser.py` with zip-bomb/XXE guards, CSV formula-injection neutralization, and date-gated balance updates so older statements never clobber newer Plaid balances.
- **Statement Watch-Folder Inbox (`~/FinInbox`):**
  - Configure your watch folder in **Accounts → Statement Watch-Folder Inbox** (defaults to `~/FinInbox`; protected against path traversal and system directories).
  - Drop statements into the folder and click **Scan Now** to stage, preview, deduplicate, and commit transactions/balances.
- **SHA-256 Deduplication & Offline BM25 RAG:**
  - Uploads are SHA-256 hashed to block duplicate imports while supporting explicit versioned series (`series_key`), inline document renaming (propagating automatically to linked paystub citations), and 100% local BM25 search (**Ask Your Financial Vault**).

---

## First-Principles Architecture & Finance Audit Engine

```text
Fin/
├── start.sh                              # One-click macOS/Linux setup & launcher
├── backend/app/
│   ├── main.py                           # FastAPI app, Host/Origin middleware, CSP headers, SPA serving
│   ├── config.py                         # FIN_* settings & fail-closed remote perimeter validation
│   ├── db/                               # SQLCipher AES-256 engine, models, auto-migrations, scoped queries
│   ├── routers/                          # /api/v1/* endpoints
│   └── services/
│       ├── analytics/                    # Modular analytics package (shared, net_worth, portfolio, cashflow_sankey)
│       ├── portfolio_math.py             # Backward-compatible analytics facade
│       ├── tx_classifier.py              # Single canonical transaction role classifier
│       ├── transfer_matcher.py           # Double-entry internal transfer pairing
│       ├── plaid_service.py              # Encrypted BYOK Plaid Link & read-only incremental sync
│       ├── statement_scanner.py          # Universal PDF/XLSX/CSV/OFX parser & preview/commit
│       ├── document_pipeline.py          # Document -> Tax, Cashflow, Portfolio & Transactions auto-feed
│       ├── rag_service.py                # Encrypted Document Vault + offline BM25 search
│       └── finance_audit_service.py      # 12-check deterministic First-Principles Finance Audit
├── frontend/src/features/                # Overview, Portfolio, Cashflow, Transactions, Rules, Accounts, Documents, Tax, Planning, Settings
└── tests/
    ├── invariants/                       # Cross-surface mathematical & accounting invariants
    ├── parsers/                          # Parser & formula-injection suites
    ├── connectors/                       # Aggregator contract tests
    └── security/                         # SEC-01 hygiene, auth, CSRF & perimeter tests
```

### Running the Built-In Finance System Audit
Open **Settings → First-Principles Finance System Audit** and click **Run Finance Audit** (or call `GET /api/v1/system/finance-audit?scope=household`). The engine runs **12 deterministic checks** across Net Worth, Portfolio, Cashflow, and Annual Goals—verifying cross-surface parity, cost-basis/holdings integrity, double-entry transfer reconciliation, and plan-vs-actuals consistency.

---

## Development, Testing & Security

```bash
# Run all suites (backend pytest + frontend Vitest + root QA & invariants)
make test

# Run cross-surface financial & math invariants directly
cd backend && uv run pytest ../tests/invariants/

# Run gitleaks secret scan + .gitignore hygiene checks
make security-scan
```

- See [`CONTRIBUTING.md`](CONTRIBUTING.md) for engineering standards, `SEC-01` synthetic data rules, and PR checklists.
- See [`SECURITY.md`](SECURITY.md) for the cryptographic architecture and responsible vulnerability disclosure policy.
- Released under the [`MIT License`](LICENSE).
