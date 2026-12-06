# Fin — Organic GitHub Discovery & Community Growth Playbook

This playbook outlines a **zero-spam, high-signal organic discovery strategy** for **Fin - Personal Wealth** (`v3.8.0+` / Agentic Advisor release). Every tactic prioritizes technical credibility, instant hands-on verification (our 10-second GitHub Pages browser demo), and genuine value for privacy-conscious individuals, couples, self-hosters, and local-AI enthusiasts.

---

## 1. Core Positioning & Value Proposition

- **One-Line Hook:** *A free, local-first household wealth, cashflow, and multi-state tax OS—encrypted in a single SQLCipher AES-256 vault, with a dedicated local Agentic Advisor (Gemma 4 E4B) and zero cloud telemetry.*
- **Primary Differentiators vs. Cloud Apps & Existing OSS:**
  1. **Zero-Download Interactive Demo (`https://chalubhalu.github.io/fin/`):** Visitors explore a **5-level interactive Cashflow Sankey** (drillable from Income → Major Buckets → Categories → Merchants/Holdings), continuous solid **Net Worth** chart, multi-state tax breakdowns, and the Agentic Advisor in 10 seconds without installing Docker or entering bank credentials.
  2. **Dedicated Agentic Advisor Workspace (`v3.9.1`):** A clean, Claude/Gemini/Muse-inspired financial advisor workspace featuring GFM Markdown tables, structured KPI metric cards, transparent grounding traces, 1-click `+ Add to Checklist` actions, Regenerate, persistent conversation threads, and a live Tasks rail—powered by **zero-setup Google Gemma 4 E4B (`gemma4:e4b`)** on loopback (`Ollama` / `LM Studio` / `llama.cpp` / `MLX`) with instant deterministic offline **BM25** fallback.
  3. **Built for Couples & Individuals:** `Household | Mine | Partner` scope switching, per-member Argon2id passphrases, private vs. split-ownership accounts, and cross-partner 30-day wash-sale alerts.
  4. **Tax, Market Data & Quant Depth (Not Just Expense Tracking):** All 50 US states + DC + Non-US, all 5 filing statuses, **PolicyEngine-synced 2025–2027 IRS/CA tax tables**, multi-page Form 1040 / YTD paystub PDF parsing, official **Finnhub / Tiingo** quote APIs with a `yfinance` circuit breaker, TWRR/XIRR, 500-path Monte Carlo, and a 13-check deterministic Finance Audit.
  5. **Verifiable Privacy:** AES-256 SQLCipher single-file vault, Strict Offline Mode, Egress Monitor, Privacy Mode input masking, and a static-only installable PWA (`sw.js` strictly bypassing `/api/*` and honoring `Cache-Control: no-store`).

---

## 2. GitHub Repository Hygiene & On-Platform Discovery

Optimize every GitHub surface so organic search and referral clicks convert into stars, forks, and first-time contributors:

- **Repository Description (160 chars):**  
  `Local-first household wealth, cashflow & 50-state tax OS in an AES-256 SQLCipher vault — installable PWA, local Gemma 4 E4B Advisor, zero cloud telemetry.`
- **Website Field:** `https://chalubhalu.github.io/fin/` (points straight to the live 5-level Sankey & Advisor browser demo).
- **GitHub Topics (12–15 high-intent tags):**  
  `personal-finance`, `self-hosted`, `local-first`, `privacy`, `sqlcipher`, `budgeting`, `net-worth`, `wealth-management`, `tax-calculator`, `fastapi`, `react`, `pwa`, `ollama`, `gemma`, `local-llm`, `open-source`, `couples-finance`
- **Social Preview Image (`1280×640`):**  
  Upload a crisp dark-slate banner (derived from `docs/marketing/fin-demo.mp4` title card + Overview/5-level Sankey/Advisor split) under **Settings → General → Social preview** so links shared on Hacker News, Reddit, X, and Bluesky unfurl cleanly.
- **GitHub Discussions (Enable with 4 focused categories):**
  - `Show & Tell` (self-hosted setups, Tailscale/Render deployments, anonymized dashboard layouts)
  - `Institution Parsers` (community-contributed synthetic CSV/OFX/PDF specs)
  - `Tax & Accounting Q&A` (PolicyEngine 2025–2027 state rules, wash-sale edge cases, double-entry modeling)
  - `Local AI & Advisor Prompts` (Gemma 4 E4B setups across Ollama/LM Studio/MLX and custom workflow prompts)
- **Pinned Starter Issues (`good first issue` + `help wanted`):**  
  Maintain 4–8 well-scoped starter issues at all times (templates ready in [`docs/marketing/launch-kit.md`](./launch-kit.md)) linked directly from `CONTRIBUTING.md`.
- **Rich GitHub Releases:**  
  Publish concise, visual release notes on every minor tag (`v3.7.0`, `v3.8.0`, `v3.9.1`, …) highlighting user-facing wins, migration safety, and test counts, with `fin-demo.mp4` attached to major milestone releases.

---

## 3. Curated `awesome-*` Directory PRs

Submit clean, concise, guideline-compliant PRs (one per repo, never bulk-spammed, strictly matching each repo's formatting and alphabetical order) to high-signal lists. Ready-to-paste `< 120 char` entries live in [`docs/marketing/launch-kit.md`](./launch-kit.md):

| Target Repository | Section | Why Fin Qualifies |
| :--- | :--- | :--- |
| `awesome-selfhosted/awesome-selfhosted` | `Money, Budgeting & Management` | MIT licensed, Docker + single-command `./start.sh`, live demo URL, zero telemetry, active releases |
| `pluja/awesome-privacy` | `Finance` | AES-256 SQLCipher at rest, Strict Offline Mode, Egress Monitor, zero cloud tracking |
| `localfirstweb/local-first-software` / `awesome-local-first` | `Applications` | Local SQLCipher vault, offline BM25 + loopback Gemma 4 E4B Advisor, portable `.finbackup` snapshots |
| `mjhea0/awesome-fastapi` | `Open Source Apps` | Modular FastAPI + SQLAlchemy + SQLCipher-safe Alembic + exact `Decimal` finance domain |

**Checklist before each `awesome-*` PR:**
1. Verify `LICENSE` (MIT), live demo URL (`200 OK`), and `README.md` screenshots load cleanly.
2. Keep the entry description factual and under 120 characters (no marketing superlatives).
3. Reference the live demo and MIT license clearly in the PR description.

---

## 4. High-Signal Community Launch & Engineering Writeups

Lead with **engineering substance and transparency**, never promotional hype. Space posts out over 3–4 weeks so maintainers can respond thoughtfully to every comment. Copy-ready drafts are maintained in [`docs/marketing/launch-kit.md`](./launch-kit.md):

### Wave 1 — **Show HN (Hacker News)**
- **Focus:** Local-first household wealth, 50-state tax, and loopback Gemma 4 E4B Advisor running inside an AES-256 SQLCipher vault.
- **Builder's Note highlights:** Integer-cent/`Decimal` (`ROUND_HALF_EVEN`) math, 13-check deterministic self-audit, programmatic SQLCipher+Alembic (`render_as_batch=True`) migrations, static-only PWA `no-store` API isolation, official Finnhub/Tiingo quotes with `yfinance` circuit breaker, and transparent grounding traces.

### Wave 2 — **`r/selfhosted`, `r/LocalLLaMA` & `r/privacy`**
- **`r/selfhosted`:** Monarch Money alternative with 1-command `./start.sh`, `docker compose` behind Tailscale Serve / Cloudflare Access, Egress Monitor, and 10-second live demo.
- **`r/LocalLLaMA`:** Zero-setup **Google Gemma 4 E4B (`gemma4:e4b`)** private RAG over an encrypted SQLCipher financial vault with structured Advisor workspace (GFM tables, KPI cards, grounding trace, 1-click checklist actions) and instant offline BM25 fallback.
- **`r/privacy`:** Verifiable zero-telemetry finance—AES-256 SQLCipher single-file vault, Strict Offline Mode, Privacy Mode input masking, and static-only PWA bypassing `/api/*`.

### Wave 3 — **Evergreen Engineering Deep-Dives (dev.to, Hashnode, Lobste.rs)**
Publish 3 deeply technical articles (full outlines in [`docs/marketing/launch-kit.md`](./launch-kit.md)) for steady long-tail search traffic:
1. *"Running Alembic Migrations Safely Inside an Encrypted SQLCipher Vault (`render_as_batch=True`)"*
2. *"Why Financial Apps Drift—and How We Built a 13-Check Double-Entry Self-Audit & 5-Level Sankey in Python"*
3. *"Building a Zero-Cloud Agentic Financial Advisor with Loopback Gemma 4 E4B, Transparent Grounding Traces, and Offline BM25 Fallback"*

---

## 5. Sustainable Contributor Flywheel

Turn curious visitors into repeat contributors without heavy maintainer overhead:

1. **10-Second Demo → Local Run → First Issue Funnel:**
   - Browser Demo (`GitHub Pages`, 5-level Sankey + continuous Net Worth chart + Advisor) → `./start.sh` → user imports a statement from a bank not yet in `statement_scanner.py` → opens `[Parser]` issue using `.github/ISSUE_TEMPLATE/institution_parser.yml` with 3 synthetic rows → submits PR or pairs with a maintainer.
2. **Modular Codebase = Low PR Friction:**
   - Splitting backend (`analytics/`, `cashflow/`, `ingestion/`, `planning/`, `alembic/`) and frontend (`lib/demo/`, `types/schemas/`, focused `settings/` and `advisor/` components) means a contributor only needs to understand a ~200-line module to ship a clean PR.
3. **Automated Trust Guardrails:**
   - GitHub Actions CI (`pytest`, Vitest, invariants, `ruff`, `gitleaks`) + `PULL_REQUEST_TEMPLATE.md` give contributors fast, clear feedback on `SEC-01` synthetic-only compliance and exact-cent math.
4. **Zero-Spam Ethics:**
   - Never buy stars, run engagement pods, spam unrelated Discord/Reddit threads, or post synthetic testimonials. Every metric, screenshot, and demo figure remains 100% transparent and synthetic (`SEC-01`).
