<p align="center">
  <img src="docs/marketing/fin-icon.png" width="88" alt="Fin - Personal Wealth" />
</p>

# Fin - Personal Wealth

**A free, private, local-first wealth & cashflow OS—built for individuals and couples, all 50 US states & global users, optional 100% local AI Q&A, and installable mobile PWA access.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-0F766E.svg)](https://chalubhalu.github.io/fin/)
[![Local & Encrypted](https://img.shields.io/badge/Storage-SQLCipher%20AES--256-0F766E.svg)](SECURITY.md)
[![Local AI](https://img.shields.io/badge/Local%20AI-Ollama%20%7C%20LM%20Studio%20%7C%20MLX-2563EB.svg)](#3-encrypted-document-vault--optional-100-local-ai-qa)
[![Telemetry: Zero](https://img.shields.io/badge/Cloud%20Tracking-Zero-16A34A.svg)](SECURITY.md)

> **Try it right in your browser (nothing to install):** [**Open the Live Interactive Demo →**](https://chalubhalu.github.io/fin/) *(uses 100% synthetic sample data with zero server uploads)*

Most finance apps force a trade-off: pay a yearly subscription to hand your bank logins and tax life to a cloud service, or juggle brittle spreadsheets by hand.

**Fin** gives you a calm, modern interface that runs **100% on your own device** (or your own private home server / Render container). Everything—balances, transactions, investments, tax returns, paystubs, and receipts—lives in one password-protected, **AES-256 SQLCipher encrypted vault** you own and control.

---

## Why People Use Fin

### 1. Built From the Ground Up for Individuals & Couples
Sharing money doesn't mean losing your privacy or having to merge every single account.
- **One-Click View Switcher (`Household` | `Mine` | `Partner`):** View your combined picture together or filter every screen down to one partner's accounts, spending, investments, and taxes.
- **Separate Logins & Privacy Controls:** Each member sets their own Argon2id passphrase. Keep individual checking, cards, or goals **Private**, or mark joint accounts as **Shared** with custom ownership splits (e.g., 50/50 or 70/30).
- **Joint Checklists & Milestones:** Track shared financial tasks, recurring events, and 30-year retirement or college goals without spreadsheet drift.

### 2. Multi-State & Global Tax + Paystub Planning (Not Just Budgeting)
Seeing how much you spent last month is only half the story—especially when RSUs, bonuses, or dual incomes shift your withholding.
- **All 50 US States + DC + Non-US & All 5 Filing Statuses:** Configure household tax defaults across **Single**, **Married Filing Jointly (`MFJ`)**, **Married Filing Separately (`MFS`)**, **Head of Household (`HOH`)**, or **Non-US (`NONE`)**—including automatic **`CA` / `NJ` HSA state non-conformity** awareness.
- **Drop Your Tax Returns & Paystubs:** Upload a prior-year tax return PDF (including multi-page IRS Form 1040 + state packets) or a recent YTD paystub. Fin automatically extracts income, RSUs, 401(k)/HSA contributions, safe-harbor targets, and taxes withheld—with clickable source-document citations.
- **Household Wash-Sale Alerts & Quant Analytics:** Track TWRR/XIRR, SPY/VTI benchmarks, projected dividends, and **cross-partner 30-day wash-sale risks** across taxable accounts, IRAs, and 401(k)s.

### 3. Encrypted Document Vault & Zero-Setup Local AI Q&A
- **Google Gemma 4 E4B Enabled Out of the Box:** `./start.sh` automatically provisions local **Ollama** and **Gemma 4 E4B (`gemma4:e4b`)** on `127.0.0.1:11434` (pass `--no-ai` to skip) so private document synthesis works right away with **zero cloud LLM calls**—plus support for **LM Studio**, **llama.cpp**, or **MLX** in **Settings → Local AI**.
- **Deterministic Offline BM25 Search & Instant Fallback:** Ask questions across your encrypted paystubs, tax packets, brokerage statements, and notes with exact page/section citations; if local Ollama isn't running yet, Fin automatically falls back to offline BM25 search.

### 4. Calm Everyday Money Management & Installable Mobile PWA
- **Installable PWA & Mobile-Friendly UI:** Add Fin to your home screen on iOS, Android, or desktop. The static-only Service Worker (`manifest.webmanifest` + `sw.js`) caches only app shell assets, **strictly bypasses `/api/*`**, honors `Cache-Control: no-store`, and purges caches automatically when you lock your vault.
- **Customizable Overview & Balanced Money Flow:** Drag, drop, and toggle dashboard cards; trace every dollar through a 4-level **Cashflow Sankey** and **Double-Entry Ledger Network**; split transactions down to the exact cent; attach encrypted receipts; build visual `IF / THEN` rules; or stress-test retirement with a **500-path Monte Carlo simulation** and **Loan Amortization simulator**.
- **True Privacy You Can Verify:** Press `Shift+P` for **Privacy Mode** (masks displayed figures *and* typed monetary inputs), inspect every outbound call in the **Egress Monitor**, or toggle **Strict Offline Mode** to block all network traffic.

---

## Fin vs. Monarch Money

Monarch Money is a great paid app (`$99.99/year`) if you want a managed cloud service. Fin is built for people who want that polish while keeping full ownership of their financial and tax life:

| Feature | **Fin** | **Monarch Money** |
| :--- | :--- | :--- |
| **Price** | **Free & open source** (MIT) | Paid annual subscription |
| **Where Your Data Lives** | **Encrypted on your own device** (SQLCipher AES-256) | Monarch's cloud servers |
| **Couple Controls** | **Household / Mine / Partner views**, private accounts, custom split %, separate passphrases | Shared household access |
| **Multi-State & Global Tax** | **Built-in:** 50 US states + DC + Non-US, 5 filing statuses, PDF 1040/paystub reader, safe-harbor check, `CA`/`NJ` HSA rules, joint wash-sale alerts | Basic transaction tagging only |
| **Document Vault & Local AI** | **Built-in encrypted vault**, offline BM25 fallback, zero-setup Local LLM (`Ollama` / `LM Studio` / `llama.cpp` / `MLX`, default **Gemma 4 E4B**) | Receipt/transaction attachments only |
| **Mobile & Deployment** | **Installable PWA** (`no-store` API isolation), macOS `.app`/`.dmg`, Docker, Tailscale, Cloudflare Access, or 1-click Render | Cloud web & mobile apps |
| **Bank Connections** | **Read-only Plaid (your own free keys)** + PDF, Excel (`.xlsx`), CSV, OFX/QFX, & watch folder | Managed Plaid / Finicity / MX |
| **Built-In Math Audit** | **13-check self-audit** confirming accounts, cashflow, and portfolio totals balance | Not included |

---

## Screenshots & Video Walkthrough

<video src="https://github.com/chalubhalu/fin/releases/download/v3.3.1/fin-demo.mp4" controls width="100%"></video>

> **Full 47s walkthrough:** [Download `fin-demo.mp4` (`v3.3.1` release asset)](https://github.com/chalubhalu/fin/releases/download/v3.3.1/fin-demo.mp4) *(100% synthetic Rivera–Chen household data)*

| Overview Dashboard | Portfolio by Account |
| :---: | :---: |
| ![Overview Dashboard](docs/marketing/frames/01-overview-dashboard.png) | ![Portfolio by Account](docs/marketing/frames/02-portfolio-by-account.png) |
| **Cashflow Money Flow Sankey** | **Transfer Matching & Data Health** |
| ![Cashflow Sankey](docs/marketing/frames/03-cashflow-sankey.png) | ![Ledger Network](docs/marketing/frames/04-cashflow-ledger-health.png) |
| **Paystub-Backed Cashflow Model** | **Rules & Categorization** |
| ![Cashflow Model](docs/marketing/frames/05-cashflow-model.png) | ![Smart Rules](docs/marketing/frames/06-transactions-smart-rules.png) |

<p align="center">
  <strong>Encrypted Document Vault &amp; Local Document Search</strong><br/>
  <img src="docs/marketing/frames/07-documents-vault-rag.png" alt="Encrypted Document Vault and Local Document Search" width="85%"/>
</p>

---

## Try It in 10 Seconds (Zero Download)

Click [**Open the Live Interactive Demo**](https://chalubhalu.github.io/fin/) to explore charts, cashflow Sankeys, multi-state tax breakdowns, investments, and checklists right inside your browser with sample data. Nothing is downloaded or saved to a server.

*(When running Fin locally, you can also click **"Explore Interactive Demo"** on the unlock screen or append `?demo=1` to the URL.)*

---

## Run on Your Own Computer or Private Server

### 1. Quickstart (macOS & Linux)

Make sure you have [`uv`](https://docs.astral.sh/uv/) and **Node.js 20+** installed, then run: *(Note: Python dependencies pin `sqlcipher3>=0.6.5` with self-contained prebuilt binary wheels on macOS, Linux, and Windows—so no manual `libsqlcipher` C build setup is needed on standard platforms.)*

```bash
git clone https://github.com/chalubhalu/fin.git
cd fin
./start.sh
```

`start.sh` installs dependencies, builds the frontend, sets up local **Ollama + Google Gemma 4 E4B (`gemma4:e4b`)** in the background (with instant offline BM25 search fallback), starts your private local server at `http://127.0.0.1:8420`, and opens your browser automatically.

**Helpful options:**
- `./start.sh --build` — rebuild after pulling updates
- `./start.sh --port 8430` — run on a different port
- `./start.sh --no-ai` — skip automatic local Ollama / Gemma 4 E4B setup
- See [`docs/DESKTOP_BUILD.md`](docs/DESKTOP_BUILD.md) to package Fin as a native macOS `.app` / `.dmg` (`./scripts/build_macos_app.sh`).

### 2. One-Click Private Cloud Deploy (Render)

Want your own managed HTTPS instance (installable as a mobile PWA on your phone) with an encrypted persistent SSD disk for `vault.sqlcipher` without keeping a home computer turned on?

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/chalubhalu/fin)

Using [`render.yaml`](render.yaml), Render builds directly from this repository's non-root `Dockerfile`, attaches a persistent `2 GB` disk at `/data`, configures HTTPS origin protection automatically (`FIN_REMOTE_PROXY=render`), and uses Render's **Starter** plan (`$7/month` for persistent disk support). *(Running locally via `./start.sh` and the browser demo remain completely free.)*

### 3. Docker, Tailscale Serve & Cloudflare Access

Run Fin in Docker on a home server or behind private HTTPS tunnels (**Tailscale Serve** or **Cloudflare Access** — fail-closed perimeter verification built into `backend/app/config.py`):

```bash
# Local Docker
FIN_DEPLOYMENT_MODE=local FIN_PUBLIC_ORIGIN=http://127.0.0.1:8420 docker compose up --build

# Private remote HTTPS behind Tailscale Serve (or Cloudflare Access)
FIN_DEPLOYMENT_MODE=remote FIN_REMOTE_PROXY=tailscale_serve FIN_PUBLIC_ORIGIN=https://fin.your-tailnet.ts.net docker compose up -d
```

---

## Ways to Bring In Your Data

1. **Connect Banks Automatically via Plaid (Personal Keys + Tested E2E Workflows):**
   - Fin's Plaid integration and end-to-end sync workflows (`accounts`, `transactions`, `investments`, `liabilities`, `recurring`, OAuth re-auth, transfer matching, and duplicate prevention) are tested across major US bank and brokerage schemas using personal-key credentials.
   - Create a free developer account at [dashboard.plaid.com](https://dashboard.plaid.com/), enable read-only **`transactions`**, **`investments`**, and **`liabilities`** products, and paste your **`Client ID`** and **`Secret`** in **Accounts → Connect Plaid** (keys stay encrypted inside your vault).
   - **Important note on Plaid Limited Production:** Plaid's personal Limited Production tier caps active connections (typically up to **10 live items**) and may restrict certain major US OAuth banks (such as Chase or Capital One) or hit rate/consent limits unless full Plaid Production review is approved. If an institution is unavailable in Limited Production or forces 2FA on every sync, switch that connection to **Statement Mode** (PDF/XLSX/CSV/OFX/QFX drop or `~/FinInbox`) anytime with zero history loss.
2. **Drop Bank / Brokerage Statements or Tax PDFs (No Bank Logins Needed):**
   - Drag and drop **`.pdf`, `.xlsx`, `.csv`, `.ofx`, or `.qfx`** files directly into **Documents** or **Accounts**, or drop them into your local **`~/FinInbox`** folder.
   - For SoFi Checking or Savings and Marcus High-Yield Savings, choose the matching CSV preset or upload an OFX statement. Review the posted dates, signed amounts and duplicate flags before confirming. The CSV reader supports a single amount or separate withdrawal and deposit columns.
3. **Encrypted Backups & Multi-Device Sync:**
   - Export or schedule portable `.finbackup` vault snapshots in **Settings** to sync via iCloud Drive, Syncthing, or an external drive.

---

## Contributing & Developers

We welcome bug reports, institution statement parsers, state tax refinements, and UI polish! Read [**`CONTRIBUTING.md`**](CONTRIBUTING.md) for local setup, exact-cent `Decimal` conventions, `SEC-01` synthetic-only test rules, and good-first-issue ideas, and see [`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).

<details>
<summary>Modular Architecture, SQLCipher Alembic Migrations, Tests &amp; Security Details</summary>

Fin uses **SQLCipher-safe Alembic migrations** (`backend/alembic/env.py` with `render_as_batch=True` operating strictly on the unlocked `VaultRuntime` connection—never opening plaintext SQLite files) and focused domain packages behind backward-compatible facades:

```text
Fin/
├── start.sh                              # One-click macOS/Linux setup & launcher
├── scripts/
│   ├── benchmark_fin.py                  # Synthetic 18-view latency benchmark & SLO checker (--check-slos)
│   └── build_macos_app.sh                # Native macOS .app / .dmg builder
├── backend/
│   ├── alembic/                          # SQLCipher-safe Alembic migrations (render_as_batch=True)
│   └── app/
│       ├── main.py                       # FastAPI app, security headers, CSP, SPA serving
│       ├── config.py                     # Settings & fail-closed remote perimeter checks
│       ├── db/                           # SQLCipher AES-256 engine, models/ package, migrate.py, legacy_backfills.py, scoped queries
│       ├── data/tax_tables/              # Year-versioned IRS tables synced from PolicyEngine/policyengine-us (2025–2027)
│       ├── routers/                      # Versioned /api/v1/* endpoints
│       └── services/
│           ├── analytics/                # Net worth, portfolio, quant/TLH, loan amortization & Cashflow Sankey
│           ├── cashflow/                 # Modular recurring, flex budget & insights (facade: cashflow_service.py)
│           ├── ingestion/                # Modular router, extractors & postprocess (facade: document_pipeline.py)
│           ├── plaid/                    # Modular Plaid accounts/txns & holdings/liabilities (facade: plaid_service.py)
│           ├── planning/                 # Modular calendar, goals & estate strategies (facade: planning_service.py)
│           ├── market_data.py            # Finnhub / Tiingo / yfinance (breaker) / Stooq / CoinGecko (`FIN_QUOTE_PROVIDER`)
│           ├── tax_tables.py & tax_service.py   # 50 states + DC + Non-US, 5 filing statuses, PolicyEngine-synced IRS brackets
│           ├── llm_provider.py           # Loopback-only Local LLM manager (Ollama auto-discovery & pull / LM Studio / llama.cpp / MLX)
│           ├── rag_search.py & rag_service.py   # Encrypted Document Vault, preview & offline BM25 RAG
│           ├── projection_service.py     # Deterministic forecast + 500-path Monte Carlo
│           ├── statement_scanner.py      # Hardened PDF/XLSX/CSV/OFX parser
│           └── finance_audit_service.py  # 13-check deterministic Finance System Audit
├── frontend/
│   ├── public/                           # PWA manifest.webmanifest & static-only sw.js (/api/* bypassed)
│   └── src/
│       ├── features/                     # Overview, Portfolio, Cashflow, Transactions, Accounts, Documents, Tax, Forecast, Settings
│       ├── lib/demo/                     # Modular zero-download browser demo (facade: demo-api.ts)
│       └── types/schemas/                # Split Zod API schemas (facade: types/api.ts)
└── tests/
    ├── invariants/                       # Cross-surface accounting & exact minor-unit invariants
    ├── parsers/                          # Parser & spreadsheet injection tests
    ├── connectors/                       # Aggregator contract tests
    └── security/                         # SEC-01 hygiene, auth, CSRF, encryption & SW tests
```

```bash
# Run all suites (backend pytest, frontend Vitest, root invariants & security)
make test

# Run backend lint (all configured ruff rules) & frontend lint/typecheck
cd backend && uv run ruff check app
cd frontend && pnpm run lint

# Run the synthetic latency benchmark & check all 18 endpoint SLOs
cd backend && uv run python ../scripts/benchmark_fin.py --json --check-slos

# Run gitleaks secret scan + .gitignore hygiene checks
make security-scan
```

- See [`CONTRIBUTING.md`](CONTRIBUTING.md) for engineering standards, optional **Finnhub / Tiingo** market quote keys (`FIN_FINNHUB_API_KEY`, `FIN_TIINGO_API_KEY`, `FIN_QUOTE_PROVIDER`), automated **PolicyEngine / IRS tax table sync**, Alembic workflow, and synthetic test rules.
- See [`SECURITY.md`](SECURITY.md) for cryptographic architecture details (Argon2id + SQLCipher AES-256).

</details>

Released under the [`MIT License`](LICENSE).
