# Fin — Organic GitHub Discovery & Community Growth Playbook

This playbook outlines a **zero-spam, high-signal organic discovery strategy** for **Fin - Personal Wealth** (`v3.7.0+`). Every tactic prioritizes technical credibility, instant hands-on verification (our 10-second GitHub Pages browser demo), and genuine value for privacy-conscious individuals, couples, and self-hosters.

---

## 1. Core Positioning & Value Proposition

- **One-Line Hook:** *A free, local-first household wealth, cashflow, and multi-state tax OS—encrypted in a single SQLCipher AES-256 vault, with optional 100% local AI Q&A and zero cloud telemetry.*
- **Primary Differentiators vs. Cloud Apps & Existing OSS:**
  1. **Zero-Download Interactive Demo (`https://chalubhalu.github.io/fin/`):** Visitors experience real charts, Sankeys, multi-state tax breakdowns, and smart rules in 10 seconds without installing Docker or entering bank credentials.
  2. **Built for Couples & Individuals:** `Household | Mine | Partner` scope switching, per-member Argon2id passphrases, private vs. split-ownership accounts, and cross-partner 30-day wash-sale alerts.
  3. **Tax & Quant Depth (Not Just Expense Tracking):** All 50 US states + DC + Non-US, all 5 filing statuses, multi-page Form 1040 / YTD paystub PDF parsing, TWRR/XIRR, 500-path Monte Carlo, and a 13-check deterministic Finance Audit.
  4. **Verifiable Privacy:** AES-256 SQLCipher single-file vault, Strict Offline Mode, Egress Monitor, Privacy Mode input masking, static-only PWA (`no-store` API isolation), and loopback-only Local LLM (`Ollama` / `LM Studio` / `llama.cpp` / `MLX`, default **Gemma 3 4B**).

---

## 2. GitHub Repository Hygiene & On-Platform Discovery

Optimize every GitHub surface so organic search and referral clicks convert into stars, forks, and first-time contributors:

- **Repository Description (160 chars):**  
  `Local-first household wealth, cashflow & 50-state tax OS in an AES-256 SQLCipher vault — installable PWA, optional local AI (Ollama/MLX), zero cloud telemetry.`
- **Website Field:** `https://chalubhalu.github.io/fin/` (points straight to the live browser demo).
- **GitHub Topics (12–15 high-intent tags):**  
  `personal-finance`, `self-hosted`, `local-first`, `privacy`, `sqlcipher`, `budgeting`, `net-worth`, `wealth-management`, `tax-calculator`, `fastapi`, `react`, `pwa`, `ollama`, `open-source`, `couples-finance`
- **Social Preview Image (`1280×640`):**  
  Upload a crisp dark-slate banner (derived from `docs/marketing/fin-demo.mp4` title card + Overview/Sankey split) under **Settings → General → Social preview** so links shared on Hacker News, Reddit, X, and Bluesky unfurl cleanly.
- **GitHub Discussions (Enable with 4 focused categories):**
  - `Show & Tell` (self-hosted setups, Tailscale/Render deployments, anonymized dashboard layouts)
  - `Institution Parsers` (community-contributed synthetic CSV/OFX/PDF specs)
  - `Tax & Accounting Q&A` (state rules, wash-sale edge cases, double-entry modeling)
  - `Ideas & Roadmap`
- **Pinned Starter Issues (`good first issue` + `help wanted`):**  
  Maintain 5–8 well-scoped starter issues at all times (e.g., adding a specific brokerage CSV parser, adding offline `MerchantBadge` icons, or expanding state tax test vectors) linked directly from `CONTRIBUTING.md`.
- **Rich GitHub Releases:**  
  Publish concise, visual release notes on every minor tag (`v3.6.0`, `v3.7.0`, …) highlighting user-facing wins, migration safety, and test counts, with `fin-demo.mp4` attached to major milestone releases.

---

## 3. Curated `awesome-*` Directory PRs

Submit clean, concise, guideline-compliant PRs (one per repo, never bulk-spammed, strictly matching each repo's formatting and alphabetical order) to high-signal lists:

| Target Repository | Section | Why Fin Qualifies |
| :--- | :--- | :--- |
| `awesome-selfhosted/awesome-selfhosted` | `Money, Budgeting & Management` | MIT licensed, Docker + single-command `./start.sh`, live demo URL, zero telemetry, active releases |
| `pluja/awesome-privacy` | `Finance` | AES-256 SQLCipher at rest, Strict Offline Mode, Egress Monitor, zero cloud tracking |
| `localfirstweb/local-first-software` / `awesome-local-first` | `Applications` | Local SQLCipher vault, offline BM25 + loopback-only Local AI, portable `.finbackup` snapshots |
| `mjhea0/awesome-fastapi` | `Open Source Apps` | Modular FastAPI + SQLAlchemy + SQLCipher-safe Alembic + exact `Decimal` finance domain |
| `awesome-foss/awesome-sysadmin` / `Kickball/awesome-selfhosted` mirrors | `Personal Finance` | Check upstream sync rules before opening PRs to avoid duplicates |

**Checklist before each `awesome-*` PR:**
1. Verify `LICENSE` (MIT), live demo URL (`200 OK`), and `README.md` screenshots load cleanly.
2. Keep the entry description factual and under 120 characters (no marketing superlatives).
3. Reference the live demo and MIT license clearly in the PR description.

---

## 4. High-Signal Community Launch & Engineering Writeups

Lead with **engineering substance and transparency**, never promotional hype. Space posts out over 3–4 weeks so maintainers can respond thoughtfully to every comment:

### Wave 1 — **Show HN (Hacker News)**
- **Title angle:** `Show HN: Fin – Local-first household wealth, cashflow, and 50-state tax OS (SQLCipher + PWA)`
- **Format:** Link directly to the GitHub repo (which has the 10-second live demo link right at the top).
- **First comment (Builder's Note):** Explain the real engineering problems solved:
  - Why integer minor units + `Decimal` (`ROUND_HALF_EVEN`) and a 13-check deterministic self-audit prevent Sankey/Net Worth drift.
  - Running Alembic (`render_as_batch=True`) programmatically against an unlocked SQLCipher AES-256 connection without plaintext temp files.
  - Static-only PWA Service Worker that strictly bypasses `/api/*` and purges caches on vault lock.
  - Optional loopback-only Local LLM synthesis (`Ollama`/`LM Studio`/`MLX`, default Gemma 3 4B) layered over deterministic BM25.

### Wave 2 — **`r/selfhosted` & `r/privacy`**
- **Angle:** Self-hosting a Monarch Money alternative with zero subscription and verifiable network egress.
- **What to include:** 1-command `./start.sh`, `docker compose` behind Tailscale Serve / Cloudflare Access, Egress Monitor screenshot, Strict Offline Mode, and the zero-download browser demo so readers can click before deploying.

### Wave 3 — **`r/personalfinance`, `r/Fire` & `r/fiaustralia` (where self-promotion rules allow; check subreddit rules first)**
- **Angle:** Couples finance without merging every account (`Household | Mine | Partner`), RSU/paystub modeling, 50-state tax safe-harbor tracking, and cross-partner 30-day wash-sale detection.
- **Rule:** Always read each subreddit's self-promotion / Saturday-showcase rules first; never cross-post identically.

### Wave 4 — **Evergreen Engineering Deep-Dives (dev.to, Hashnode, Lobste.rs)**
Publish 2–3 deeply technical articles that bring steady long-tail search traffic:
1. *"Running Alembic Migrations Safely Inside an Encrypted SQLCipher Vault (`render_as_batch=True`)"*
2. *"Why Financial Apps Drift—and How We Built a 13-Check Double-Entry Self-Audit in Python"*
3. *"Designing a Privacy-First PWA Service Worker That Never Caches `/api/*` Financial Data"*

---

## 5. Sustainable Contributor Flywheel

Turn curious visitors into repeat contributors without heavy maintainer overhead:

1. **10-Second Demo → Local Run → First Issue Funnel:**
   - Browser Demo (`GitHub Pages`) → `./start.sh` → user imports a statement from a bank not yet in `statement_scanner.py` → opens `[Parser]` issue using `.github/ISSUE_TEMPLATE/institution_parser.yml` with 3 synthetic rows → submits PR or pairs with a maintainer.
2. **Modular Codebase = Low PR Friction:**
   - Splitting backend (`analytics/`, `cashflow/`, `ingestion/`, `planning/`, `alembic/`) and frontend (`lib/demo/`, `types/schemas/`, focused `settings/` cards) means a contributor only needs to understand a 200-line module to ship a clean PR.
3. **Automated Trust Guardrails:**
   - GitHub Actions CI (`pytest`, Vitest, invariants, `ruff`, `gitleaks`) + `PULL_REQUEST_TEMPLATE.md` give contributors fast, clear feedback on `SEC-01` synthetic-only compliance and exact-cent math.
4. **Zero-Spam Ethics:**
   - Never buy stars, run engagement pods, spam unrelated Discord/Reddit threads, or post synthetic testimonials. Every metric, screenshot, and demo figure remains 100% transparent and synthetic (`SEC-01`).
