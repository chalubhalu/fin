# Fin — Organic Launch Kit (`v3.8.0+` / Agentic Advisor)

Ready-to-paste, zero-spam, community-rule-compliant launch assets for **Fin - Personal Wealth**. Every snippet is strictly factual, uses 100% synthetic examples (`SEC-01`), and is tailored to each community's norms.

> **Live Demo URL:** `https://chalubhalu.github.io/fin/`  
> **Repository URL:** `https://github.com/chalubhalu/fin`  
> **License:** MIT

---

## 1. Show HN (Hacker News)

### Submission Title
`Show HN: Fin – Local-first household wealth, 50-state tax & Gemma 4 E4B advisor (SQLCipher)`

### Submission URL
`https://github.com/chalubhalu/fin`

### Builder's Note (First Comment — Post Immediately After Submitting)
```markdown
Hi HN! I built Fin because I wanted a clean household finance hub (net worth, cashflow Sankey, multi-state taxes, paystub/1040 parsing, and an AI advisor) without paying $100/yr or handing bank logins, tax PDFs, and brokerage histories to a cloud SaaS.

You can click around the full UI in 10 seconds with 100% synthetic data here (zero download, runs entirely in-browser): https://chalubhalu.github.io/fin/

A few engineering decisions I'm proud of (and happy to get feedback on):

1. **Exact integer-cent + Decimal math & 13-check self-audit:** Every monetary value is stored as integer minor units and computed with `Decimal(..., ROUND_HALF_EVEN)`—never IEEE-754 floats. A deterministic 13-check Finance Audit verifies that net worth, portfolio holdings, 5-level Cashflow Sankey nodes, and paired internal transfers reconcile to $0.00 variance.
2. **In-place SQLCipher AES-256 + Alembic migrations:** All balances, transactions, holdings, and uploaded PDFs live inside one encrypted `vault.sqlcipher` file (per-member Argon2id key envelopes in `vault.key.json`). Alembic runs programmatically (`render_as_batch=True`) against the already-unlocked `VaultRuntime` connection—never opening plaintext SQLite temp files.
3. **Static-only PWA with strict `/api/*` isolation:** Fin is installable on mobile/desktop via `manifest.webmanifest` + `sw.js`, but the Service Worker caches only static shell assets, strictly bypasses `/api/*`, honors `Cache-Control: no-store`, and purges caches when you lock the vault.
4. **Loopback-only Agentic Advisor (Gemma 4 E4B + BM25 fallback):** The dedicated Advisor workspace renders GFM Markdown tables, KPI metric cards, a transparent grounding trace, 1-click `+ Add to Checklist` actions, and conversation threads. It defaults to local Google Gemma 4 E4B (`gemma4:e4b`) over loopback (`Ollama` / `LM Studio` / `llama.cpp` / `MLX`) and falls back instantly to deterministic offline BM25 search when no local model is running—zero cloud LLM calls.
5. **Market quotes & PolicyEngine tax tables:** Uses official Finnhub / Tiingo quote APIs with a `yfinance` circuit breaker (all gated behind an Egress Monitor + Strict Offline Mode) and PolicyEngine-synced 2025–2027 IRS + 50-state/DC/Non-US tax tables.

Stack: Python 3.12 / FastAPI / SQLAlchemy / SQLCipher on the backend; React / TypeScript / Tailwind / Recharts / Vitest on the frontend. MIT licensed. Would love your thoughts on the accounting invariants, local-LLM grounding UX, or anything we should tighten!
```

---

## 2. Reddit Tailored Posts

> **Before posting:** Always verify each subreddit's current self-promotion / showcase rules (e.g., Showcase Saturdays or flair requirements) and space posts out across different weeks. Never cross-post identical text.

### A. `r/selfhosted`
**Suggested Title:** `Fin — Local-first, MIT-licensed Monarch Money alternative in a single AES-256 SQLCipher vault (Docker, Tailscale, PWA, optional local Gemma 4 E4B)`

```markdown
I've been building **Fin**, a free, open-source (MIT) personal & household finance app designed to run entirely on your own machine or home server—no cloud account, no telemetry, and no subscription.

- **Try it in 10 seconds (browser-only demo, synthetic data):** https://chalubhalu.github.io/fin/
- **GitHub:** https://github.com/chalubhalu/fin

**Why it fits a self-hosted stack:**
- **Single encrypted vault:** Everything (accounts, transactions, holdings, tax PDFs, receipts) is stored in `vault.sqlcipher` (SQLCipher AES-256) with per-partner Argon2id key envelopes (`0600`/`0700` perms) and portable `.finbackup` snapshots for Syncthing/iCloud/offsite backups.
- **1-command local run or Docker behind Tailscale/Cloudflare Access:** Run `./start.sh` locally or `docker compose up` with fail-closed `FIN_REMOTE_PROXY=tailscale_serve` / `cloudflare_access` support.
- **Installable PWA:** Works cleanly on mobile; the static-only Service Worker strictly bypasses `/api/*` (`Cache-Control: no-store`) and purges caches on vault lock.
- **Verifiable egress:** Built-in **Egress Monitor** logs every outbound call (Plaid BYOK, Finnhub/Tiingo quotes with `yfinance` circuit breaker), plus a **Strict Offline Mode** toggle if you only import PDF/XLSX/CSV/OFX statements locally.
- **Built for couples too:** Separate logins, `Household | Mine | Partner` views, private accounts, custom split %, 5-level interactive Cashflow Sankey, 50-state PolicyEngine-synced 2025–2027 tax estimates, and a 13-check math self-audit.

Happy to answer questions on the Docker/Tailscale setup, SQLCipher backup workflow, or statement parsers!
```

### B. `r/LocalLLaMA`
**Suggested Title:** `Built a local-first financial advisor workspace powered by Gemma 4 E4B (Ollama/LM Studio/MLX) over an encrypted SQLCipher vault — zero cloud calls`

```markdown
Sharing an open-source project (**Fin**, MIT) where we built a dedicated **Agentic Financial Advisor** workspace that runs **100% locally** over a SQLCipher AES-256 personal finance vault—defaulting to **Google Gemma 4 E4B (`gemma4:e4b`)** with instant offline BM25 fallback.

- **GitHub:** https://github.com/chalubhalu/fin
- **Browser Demo (synthetic household data):** https://chalubhalu.github.io/fin/

**How the local AI pipeline works:**
- **Strict loopback-only provider manager:** Connects only to `127.0.0.1` / `localhost` (`Ollama`, `LM Studio`, `llama.cpp`, or `MLX`)—non-loopback URLs are rejected by the backend validator so financial context never leaves your machine.
- **Zero-setup default + deterministic fallback:** Uses `gemma4:e4b` when available; if no local server is running, it falls back seamlessly to deterministic local BM25 search over encrypted paystubs, 1040 tax packets, statements, and notes.
- **Structured Advisor UI (not just a raw chat box):**
  - Renders **GFM Markdown tables** and **KPI metric cards** directly from vault context.
  - Shows a **transparent grounding trace** citing exact local documents/pages and ledger figures used.
  - Extracts **1-click `+ Add to Checklist`** actions into a live Tasks rail, with conversation threads and Regenerate support.
- **Progressive disclosure in Settings:** Simple Off (Exact Search) / On (Local AI Assistant) switch with a 1-click **Check Local AI** probe and collapsed Advanced Server Settings.

Would love feedback from `r/LocalLLaMA` on prompt grounding quality with `gemma4:e4b` vs. larger local models (e.g., 12B/27B) on multi-page tax PDFs and structured financial tables!
```

### C. `r/privacy`
**Suggested Title:** `Fin (MIT): Open-source household finance, tax & document vault with AES-256 SQLCipher, Strict Offline Mode, Egress Monitor, and zero telemetry`

```markdown
Most mainstream budgeting and net worth tools require handing bank credentials, transaction histories, and tax documents to third-party cloud servers. I've been building **Fin** (MIT-licensed) as a verifiable, local-first alternative:

- **GitHub:** https://github.com/chalubhalu/fin
- **Interactive Browser Demo (100% synthetic data, zero server uploads):** https://chalubhalu.github.io/fin/

**Privacy & security controls built in by default:**
- **SQLCipher AES-256 at rest:** All balances, transactions, receipts, paystubs, and tax returns live inside a single encrypted local database (`vault.sqlcipher`), unlocked with per-member Argon2id passphrases.
- **Strict Offline Mode & Egress Monitor:** Flip one toggle to block all outbound network calls and import `.pdf`, `.xlsx`, `.csv`, or `.ofx` statements locally. When online features (optional BYOK Plaid or Finnhub/Tiingo quotes) are enabled, every request is logged in the Egress Monitor.
- **Privacy Mode (`Shift+P`):** Masks both displayed balances *and* typed monetary inputs (`type="password"`) when someone is near your screen.
- **No-store PWA isolation:** The installable PWA Service Worker caches only static UI files—`/api/*` requests bypass the cache completely and caches are purged on vault lock.
- **100% local Q&A:** Offline BM25 document search out of the box, plus optional loopback-only local AI (`Gemma 4 E4B` via Ollama/LM Studio/MLX) with zero external LLM APIs.

Feedback on our threat model (`SECURITY.md`) and cryptographic/PWA boundaries is very welcome.
```

---

## 3. Curated `awesome-*` List PR Templates

> All descriptions below are strictly factual and **under 120 characters**. Check each repo's `CONTRIBUTING.md`, alphabetical placement, and formatting tags before opening a PR.

### Exact One-Line Entries
- **`awesome-selfhosted/awesome-selfhosted`** (`Money, Budgeting & Management`):
  ```markdown
  - [Fin](https://github.com/chalubhalu/fin) - Local-first household wealth, cashflow, and 50-state tax hub in an encrypted SQLCipher vault. ([Demo](https://chalubhalu.github.io/fin/), [Source Code](https://github.com/chalubhalu/fin)) `MIT` `Python/TypeScript`
  ```
  *(Description length: 95 chars)*

- **`pluja/awesome-privacy`** (`Finance`):
  ```markdown
  - [Fin](https://github.com/chalubhalu/fin) - Open-source local-first wealth, tax, and document vault using AES-256 SQLCipher with zero telemetry.
  ```
  *(Description length: 100 chars)*

- **`localfirstweb/local-first-software` / `awesome-local-first`** (`Applications`):
  ```markdown
  - [Fin](https://github.com/chalubhalu/fin) - Local-first household wealth, double-entry cashflow, and offline BM25/Gemma 4 E4B advisor in SQLCipher.
  ```
  *(Description length: 103 chars)*

- **`mjhea0/awesome-fastapi`** (`Open Source Apps`):
  ```markdown
  - [Fin](https://github.com/chalubhalu/fin) - Local-first personal wealth & 50-state tax OS built with FastAPI, SQLCipher-safe Alembic, and React.
  ```
  *(Description length: 104 chars)*

### `awesome-*` PR Checklist
- [ ] Entry placed in strict alphabetical order in the right category.
- [ ] Description is neutral, factual, and `< 120` characters (zero superlatives).
- [ ] MIT `LICENSE`, live demo (`https://chalubhalu.github.io/fin/`), and `README.md` screenshots verified `200 OK`.
- [ ] One PR per target repository; checked open/closed PRs first to avoid duplicates.

---

## 4. Three Evergreen Technical Article Outlines (dev.to / Hashnode / Lobste.rs)

### Article 1: *Running Alembic Migrations Safely Inside an Encrypted SQLCipher Vault*
- **Hook:** Standard `alembic upgrade head` assumes a plaintext SQLite file URL—which breaks (or leaks keys) when your entire database is AES-256 encrypted with SQLCipher.
- **Outline:**
  1. Why Fin uses single-file SQLCipher (`vault.sqlcipher`) + Argon2id key envelopes (`vault.key.json`).
  2. Designing `backend/alembic/env.py` to disable offline mode and accept only an already-unlocked SQLAlchemy `Connection` via `config.attributes["connection"]`.
  3. Using `render_as_batch=True` for safe SQLite/SQLCipher `ALTER TABLE` operations.
  4. Auto-stamping legacy vaults inside `ensure_schema()` without losing data, and testing both fresh and legacy encrypted vaults in `pytest`.

### Article 2: *Why Financial Apps Drift—and How We Built a 13-Check Double-Entry Self-Audit & 5-Level Sankey*
- **Hook:** Nothing destroys trust in a finance app faster than a Net Worth chart, Portfolio page, and Cashflow Sankey disagreeing by $47.12.
- **Outline:**
  1. Integer minor units (cents) + `Decimal(..., ROUND_HALF_EVEN)` vs. IEEE-754 float drift.
  2. Canonical transaction role classification (`tx_classifier.py`) and paired double-entry transfer matching (`transfer_matcher.py`) so credit card autopays and brokerage transfers never inflate spending.
  3. Enforcing exact node conservation (`in_sum == node == out_sum`) across a 5-level interactive Cashflow Sankey (Income → Hub → Major Buckets → Categories → Merchants/Holdings).
  4. Running a deterministic 13-check Finance Audit + `tests/invariants/` on every CI push.

### Article 3: *Building a Zero-Cloud Agentic Financial Advisor with Loopback Gemma 4 E4B and Offline BM25*
- **Hook:** Financial PDFs (1040 tax packets, paystubs, brokerage statements) are the last documents you want to paste into a cloud chatbot—yet they're the exact documents where structured AI Q&A shines.
- **Outline:**
  1. Hardening loopback-only LLM calls (`127.0.0.1` / `localhost` validation in `llm_provider.py` + `EgressMonitor`).
  2. Pairing zero-setup Google Gemma 4 E4B (`gemma4:e4b`) with deterministic offline BM25 search over encrypted SQLCipher chunks.
  3. Designing a trustworthy Advisor UI: GFM Markdown tables, KPI metric cards, transparent grounding traces (citing exact local docs/pages), and 1-click `+ Add to Checklist` actions.
  4. Progressive disclosure in Settings so non-technical users get a simple Off/On switch instead of raw endpoint URLs.

---

## 5. Four Scoped `good first issue` Templates

Copy these directly into GitHub Issues labeled `good first issue` + `help wanted`:

### Issue 1 — `[Parser]: Add Synthetic CSV Preset for Fidelity / Ally / Custom Brokerage`
- **Labels:** `good first issue`, `help wanted`, `parser`
- **Scope:** Add a new institution CSV preset in `backend/app/services/import_service.py` (or `statement_scanner.py`) handling date/amount normalization and formula-injection sanitization, plus a 100% synthetic golden fixture and unit test under `tests/parsers/`.
- **Acceptance Criteria:** Parses synthetic CSV cleanly, handles duplicate re-import idempotently, `make test-backend` and `make security-scan` pass (`SEC-01` synthetic data only).

### Issue 2 — `[UI]: Add Curated Offline Merchant Badges for Common Utilities & Grocery Chains`
- **Labels:** `good first issue`, `help wanted`, `frontend`
- **Scope:** Extend the offline monogram/color map in `frontend/src/components/ui/MerchantBadge.tsx` with 15–20 additional common grocery, transit, and utility merchants (strictly offline—zero external icon/logo URLs).
- **Acceptance Criteria:** Deterministic monogram & accessible color contrast in both Light and Dark modes; Vitest unit test covering new entries; `pnpm run lint && pnpm test -- --run` pass.

### Issue 3 — `[Tax]: Add 2025–2027 State Tax Bracket & Filing-Status Vector Tests`
- **Labels:** `good first issue`, `help wanted`, `tax`
- **Scope:** Expand synthetic test vectors in `backend/tests/` verifying PolicyEngine-synced `backend/app/services/tax_tables.py` outputs across high-tax, flat-tax, and no-income-tax states (e.g., `CA`, `NY`, `NJ`, `IL`, `TX`, `WA`, `NONE`) and all 5 filing statuses (`Single`, `MFJ`, `MFS`, `HOH`, `Non-US`), including `CA`/`NJ` HSA non-conformity.
- **Acceptance Criteria:** Exact integer minor-unit assertions (no floats); `uv run ruff check app && uv run pytest -q` pass.

### Issue 4 — `[Demo]: Add a Synthetic Single-Filer or Early-Career Demo Scenario`
- **Labels:** `good first issue`, `help wanted`, `demo`
- **Scope:** Add an optional synthetic fixture profile under `frontend/src/lib/demo/fixtures.ts` (100% fake names, accounts, transactions, and 5-level Sankey conservation) while preserving the default Rivera–Chen household demo.
- **Acceptance Criteria:** Exact cent-for-cent Sankey & Net Worth parity verified in `frontend/src/lib/__tests__/demo-api.test.ts`; `VITE_DEMO_MODE=true VITE_BASE_PATH="./" pnpm --dir frontend build` succeeds with 0 errors.
