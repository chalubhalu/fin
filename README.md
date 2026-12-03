<p align="center">
  <img src="docs/marketing/fin-icon.png" width="88" alt="Fin - Personal Wealth" />
</p>

# Fin - Personal Wealth

**A free, private finance hub for you and your partner—built for couples, taxes, cashflow, and long-term planning on your own device.**

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Live Demo](https://img.shields.io/badge/Live%20Demo-GitHub%20Pages-0F766E.svg)](https://chalubhalu.github.io/fin/)
[![Local & Encrypted](https://img.shields.io/badge/Storage-Encrypted%20Local%20Vault-0F766E.svg)](SECURITY.md)
[![Telemetry: Zero](https://img.shields.io/badge/Cloud%20Tracking-Zero-16A34A.svg)](SECURITY.md)

> **Try it right in your browser (nothing to install):** [**Open the Live Interactive Demo →**](https://chalubhalu.github.io/fin/) *(uses 100% sample data with zero uploads)*

Most finance apps force a trade-off: pay a yearly subscription to hand your bank logins and tax life to a cloud service, or juggle messy spreadsheets by hand.

**Fin** gives you a clean, modern interface that runs **100% on your own computer**. Everything—balances, transactions, investments, tax returns, paystubs, and receipts—is stored in one password-protected, encrypted file you own and control.

---

## Why People Use Fin

### 1. Built From the Ground Up for Couples
Sharing money doesn't mean losing your privacy or having to merge every single account.
- **One-Click View Switcher (`Household` | `Mine` | `Partner`):** See your combined picture together or filter every screen down to just one partner's accounts, spending, investments, and taxes.
- **Separate Logins & Privacy Controls:** Each partner sets their own passphrase. Keep individual checking, credit cards, or personal goals **Private**, or mark joint accounts as **Shared** with a custom ownership split (e.g., 50/50 or 70/30).
- **Joint Checklists & Goals:** Assign shared financial tasks and long-term milestones so you both stay aligned without constant spreadsheet check-ins.

### 2. Real Tax & Paystub Planning (Not Just Budgeting)
Seeing how much you spent last month is only half the story—especially if equity (RSUs), bonuses, or two incomes push your withholding off track.
- **Drop Your Tax Returns & Paystubs:** Upload a prior-year tax return PDF (including multi-page Federal 1040 + state packets) or a recent YTD paystub. Fin reads your income, RSUs, 401(k)/HSA contributions, and taxes withheld automatically.
- **Know Where You Stand Before April:** Track estimated Federal + state tax liability, safe-harbor payment targets, and annual 401(k)/HSA contribution limits—without uploading sensitive PDFs to any third-party AI or cloud service.
- **Household Wash-Sale Alerts:** When rebalancing investments or harvesting tax losses, Fin checks **both partners' accounts** (including IRAs and 401(k)s) for 30-day wash-sale risks.

### 3. Calm, Everyday Money Management
- **Customizable Overview:** Drag, drop, and toggle the cards you care about across net worth, spending, accounts, taxes, and upcoming milestones.
- **Visual Money Flow (Sankey) & Plan Mode:** See exactly where each dollar goes—from gross paychecks through taxes, fixed bills, everyday spending, savings, and employer match.
- **Flexible Transactions:** Split a single purchase across categories down to the exact cent, attach encrypted receipt photos/PDFs, bulk-edit with tags, create visual `IF / THEN` auto-rules, or let the built-in local auto-categorizer learn your habits.
- **Forecasts & Loan Paydown:** Stress-test retirement and college goals with a 30-year projection and 500-path Monte Carlo simulation, or model extra payments on a mortgage or auto loan.

### 4. True Privacy You Can Verify
- **Your Data Never Leaves Your Machine:** All numbers and uploaded documents live in a single AES-256 encrypted SQLCipher vault (`0600`/`0700` file permissions) with zero analytics or tracking.
- **Privacy Mode & Strict Offline Mode:** Tap **Privacy Mode** (or press `Shift+P`) to mask balances and typed amounts when someone walks by. Turn on **Strict Offline Mode** to block all internet requests if you only import statements locally.

---

## Fin vs. Monarch Money

Monarch Money is a great paid app (`$99.99/year`) if you want a managed cloud service. Fin is built for people who want that polish while keeping full ownership of their financial and tax data:

| Feature | **Fin** | **Monarch Money** |
| :--- | :--- | :--- |
| **Price** | **Free & open source** (MIT) | Paid annual subscription |
| **Where Your Data Lives** | **Encrypted on your own device** (no cloud account) | Monarch's cloud servers |
| **Couple Controls** | **Household / Mine / Partner views**, private accounts, custom split %, separate passphrases | Shared household access |
| **Tax & Paystub Tools** | **Built-in:** PDF tax return & YTD paystub reader, safe-harbor check, 401(k)/HSA caps, joint wash-sale alerts | Basic transaction tagging only |
| **Document Vault & Receipts** | **Built-in encrypted vault** for tax packets, statements, and receipts with local search | Receipt/transaction attachments only |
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

Click [**Open the Live Interactive Demo**](https://chalubhalu.github.io/fin/) to explore charts, cashflow Sankeys, tax breakdowns, investments, and checklists right inside your browser with sample data. Nothing is downloaded or saved to a server.

*(When running Fin locally, you can also click **"Explore Interactive Demo"** on the unlock screen or add `?demo=1` to the URL.)*

---

## Run on Your Own Computer

### Quickstart (macOS & Linux)

Make sure you have [`uv`](https://docs.astral.sh/uv/) and **Node.js 20+** installed, then run:

```bash
git clone https://github.com/chalubhalu/fin.git
cd fin
./start.sh
```

`start.sh` installs dependencies, builds the app, starts your private local server at `http://127.0.0.1:8420`, and opens your browser automatically.

**Helpful options:**
- `./start.sh --build` — rebuild after pulling updates
- `./start.sh --port 8430` — run on a different port
- See [`docs/DESKTOP_BUILD.md`](docs/DESKTOP_BUILD.md) if you'd like to package Fin as a native macOS `.app` / `.dmg` (`./scripts/build_macos_app.sh`).

### One-Click Private Cloud Deploy (Render)

Want your own managed HTTPS instance with an encrypted persistent SSD disk for `vault.sqlcipher` without keeping a home computer turned on?

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/chalubhalu/fin)

Using [`render.yaml`](render.yaml), Render builds directly from this repository's non-root `Dockerfile`, attaches a persistent `2 GB` disk at `/data`, configures HTTPS origin protection automatically (`FIN_REMOTE_PROXY=render`), and uses Render's **Starter** plan (`$7/month` for persistent disk support). *(Running on your own Mac/Linux via `./start.sh` and the browser demo remain completely free.)*

### Docker Option (Self-Hosted / Home Server)

If you prefer Docker (for example, behind private Tailscale HTTPS on a home server):

```bash
FIN_DEPLOYMENT_MODE=local FIN_PUBLIC_ORIGIN=http://127.0.0.1:8420 docker compose up --build
```

---

## Ways to Bring In Your Data

Fin works equally well with automatic bank syncing, uploaded statements, or manual entry:

1. **Drop Bank / Brokerage Statements or Tax PDFs (No Bank Logins Needed):**
   - Drag and drop **`.pdf`, `.xlsx`, `.csv`, `.ofx`, or `.qfx`** files directly into **Documents** or **Accounts**, or drop them into your local **`~/FinInbox`** folder.
   - Works great for 529 plans, RSUs, paystubs, tax returns, or any institution you don't want linked.
2. **Connect Banks Automatically via Plaid (Free Personal Keys):**
   - Create a free developer account at [dashboard.plaid.com](https://dashboard.plaid.com/) (Plaid's Trial / Limited Production tier supports up to **10 free live bank/brokerage connections per partner**).
   - Enable read-only **`transactions`**, **`investments`**, and **`liabilities`** products, then paste your **`Client ID`** and **`Secret`** in **Accounts → Connect Plaid**.
   - Your Plaid keys stay encrypted inside your own vault—never shared with any third-party app server. For banks that require 2FA codes on every sync, click **Switch to Statement Mode** anytime without losing your history.
3. **Encrypted Backups:**
   - Export or schedule portable `.finbackup` vault snapshots in **Settings** to save in iCloud Drive, Syncthing, or an external drive.

---

## For Developers & Contributors

<details>
<summary>Architecture, Automated Tests, Benchmarks & Security Details</summary>

```text
Fin/
├── start.sh                              # One-click macOS/Linux setup & launcher
├── scripts/
│   ├── benchmark_fin.py                  # Synthetic 18-view latency benchmark & SLO checker (--check-slos)
│   └── build_macos_app.sh                # Native macOS .app / .dmg builder
├── backend/app/
│   ├── main.py                           # FastAPI app, security headers, CSP, SPA serving
│   ├── config.py                         # Settings & remote perimeter checks
│   ├── db/                               # SQLCipher AES-256 engine, models, migrations, scoped queries
│   ├── routers/                          # /api/v1/* endpoints
│   └── services/
│       ├── analytics/                    # Net worth, portfolio, and Cashflow Sankey engines
│       ├── projection_service.py         # Deterministic forecast + 500-path Monte Carlo
│       ├── tax_service.py                # Federal & state MFJ tax estimation + packet parser
│       ├── tx_classifier.py              # Double-entry transaction & transfer matching
│       ├── statement_scanner.py          # Hardened PDF/XLSX/CSV/OFX parser
│       ├── rag_service.py                # Encrypted Document Vault + offline BM25 search
│       └── finance_audit_service.py      # 13-check deterministic Finance System Audit
├── frontend/src/features/                # Overview, Portfolio, Cashflow, Transactions, Rules, Accounts, Documents, Tax, Plan, Settings
└── tests/
    ├── invariants/                       # Cross-surface accounting & exact minor-unit invariants
    ├── parsers/                          # Parser & spreadsheet injection tests
    ├── connectors/                       # Aggregator contract tests
    └── security/                         # SEC-01 hygiene, auth, CSRF & encryption tests
```

```bash
# Run all suites (backend pytest, frontend Vitest, root invariants & security)
make test

# Run the synthetic latency benchmark & check all 18 endpoint SLOs
cd backend && uv run python ../scripts/benchmark_fin.py --json --check-slos

# Run gitleaks secret scan + .gitignore hygiene checks
make security-scan
```

- See [`CONTRIBUTING.md`](CONTRIBUTING.md) for engineering standards, exact-cent `Decimal` conventions, and synthetic test rules.
- See [`SECURITY.md`](SECURITY.md) for cryptographic architecture details (Argon2id + SQLCipher AES-256).

</details>

Released under the [`MIT License`](LICENSE).
