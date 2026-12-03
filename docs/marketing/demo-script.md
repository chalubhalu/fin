# Fin - Personal Wealth — Product Demo Script & Marketing Highlights

**Video Deliverable:** [`fin-demo.mp4` (`v3.3.1` release asset)](https://github.com/chalubhalu/fin/releases/download/v3.3.1/fin-demo.mp4) (`1440×900` H.264, `30 fps`, `~46.7s` / `1,401` frames)  
**Key Journey Frames:** [`docs/marketing/frames/`](./frames/) (`01`–`07`, `1440×900` PNG)  
**Synthetic Demo Household:** *Rivera–Chen Household* (`Alex Rivera` & `Jordan Chen`, 100% synthetic data across 8 accounts — `$894,780` net worth)

---

## Core Privacy & Architecture Differentiators

- **SQLCipher AES-256 Local Vault:** Every balance, transaction, holding, paystub, and uploaded document stays encrypted at rest on the user's machine (`vault.sqlcipher`), unlocked via per-member Argon2id key envelopes (`vault.key.json`).
- **Zero Cloud Telemetry & Zero External LLM Calls:** All analytics, double-entry reconciliation, YTD paystub extraction, and BM25 document Q&A run 100% locally in-process.
- **Exact Integer Minor-Unit Math:** Monetary calculations use integer cents and `Decimal` (`ROUND_HALF_EVEN`) — zero floating-point rounding drift across multi-custodian accounts.
- **Household Privacy & Scope Isolation:** Instant toggle between **Household**, **Mine**, and **Partner** views, plus one-keystroke **Privacy Mode** masking (`Shift+P` / `Cmd+Shift+P`).

---

## Timestamped Video Walkthrough (`fin-demo.mp4`)

### `00:00.0 – 00:04.0` · Title Card — *Local-First Household Wealth & Cashflow OS*
- **Visual:** Dark-slate Fin `v2.17.0` title card introducing the *Rivera–Chen* synthetic household (`$894,780` net worth across 8 accounts).
- **Voiceover / Narrative:**  
  *"Meet Fin — a local-first household wealth and cashflow operating system. Everything you see runs inside a hardware-local SQLCipher encrypted vault with zero cloud telemetry."*

---

### `00:04.4 – 00:09.4` · Journey 01 — **Overview Dashboard**
- **Frame:** [`01-overview-dashboard.png`](./frames/01-overview-dashboard.png)
- **What's Shown:**
  - **Net Worth History (`1Y`):** Smooth interpolated wealth curve rising from `$724,600` to `$894,780` (`+23.49%` YoY), with Assets (`$887,750` / `$898,200`) vs. Liabilities (`-$3,420`).
  - **Twin 180° Allocation Gauges:** Side-by-side *Allocation by Asset type* and *Allocation by Account type* across `$805K` invested assets.
  - **Advisor Spotlight & Household Scope:** Live *Household / Mine / Partner* switcher, proactive CA MFJ tax guidance (*California HSA State Non-Conformity*), and upcoming tax deadlines.
- **Voiceover / Narrative:**  
  *"Start on the Overview Dashboard: track net worth history across every account, inspect asset and account-type allocation gauges at a glance, and switch seamlessly between Household, Mine, and Partner views."*

---

### `00:09.8 – 00:14.8` · Journey 02 — **Portfolio → By Account**
- **Frame:** [`02-portfolio-by-account.png`](./frames/02-portfolio-by-account.png)
- **What's Shown:**
  - **Multi-Custodian Portfolio Coverage:** Checking, High-Yield Savings, Rewards Card, Robinhood Brokerage (`VTI`, `GOOGL`), Charles Schwab RSU (`GOOG`), Vanguard 401(k) (`VTSAX`, `VTIAX`, `VBTLX`), HealthEquity HSA (`VTI`, `SWVXX`), and `my529` Education Savings (`UT529`).
  - **Single Account Focus (`Vanguard 401(k)`):** Market Value (`$312,000`, `38.76%` of portfolio), Cost Basis (`$254,000`), Unrealized Gain (`+$58,000 / +22.83%`), per-account **Account Asset Mix** semi-circle gauge (`69.23%` US Equity, `17.31%` Intl Equity, `13.46%` Fixed Income), and lot-level holdings table.
- **Voiceover / Narrative:**  
  *"Drill into Portfolios by Account to inspect any single account—like this Vanguard 401(k)—complete with its own asset-mix gauge, cost basis, unrealized gains, and exact share quantities."*

---

### `00:15.2 – 00:20.2` · Journey 03 — **Cashflow → Money Flow Sankey**
- **Frame:** [`03-cashflow-sankey.png`](./frames/03-cashflow-sankey.png)
- **What's Shown:**
  - **4-Level Cashflow Sankey (`November 2026`):** Flows from Income Sources (*Salary & Payroll `$27,180`*, *RSU / Equity Vesting `$10,000`*, *Investments & Dividends `$254`*) through **Total Income** (`$37,434`) into **Total Expenses** (`$5,591 / 14.9%`) and **Investments & Savings** (`$31,842 / 85.1%`).
  - **Interactive Views & Month Picker:** Switch between `Groups`, `All Categories`, `Account Flow`, and `Table` views with click-to-drill transaction inspection.
- **Voiceover / Narrative:**  
  *"In Cashflow Sankey, trace every dollar from paycheck, RSU vest, and dividends through expenses and into long-term investments and savings—with click-to-drill inspection on every node."*

---

### `00:20.6 – 00:25.6` · Journey 04 — **Cashflow → Ledger Network & Data Health**
- **Frame:** [`04-cashflow-ledger-health.png`](./frames/04-cashflow-ledger-health.png)
- **What's Shown:**
  - **6-Check Data Health Banner:** Green **`All 6 integrity checks passed`** badge confirming zero uncategorized outflows, zero duplicate imports, zero one-sided transfers, and plan-vs-actuals alignment.
  - **Internal vs. External Double-Entry Network:** External Inflows (`$37,434`), External Outflows (`$5,591`), Paired Internal Transfers (`$6,580` with **`$0.00 Reconciled`**, `1-sided out: $0 · in: $0`), **`8 / 8 accounts with ledgers`**, and Depository & Credit Variance **`$0.00 Balanced`**.
- **Voiceover / Narrative:**  
  *"Switch to Ledger Network to audit the math: Fin automatically pairs internal transfers across checking, savings, credit cards, brokerage, and 529 accounts—proving $0.00 variance across all 8 accounts."*

---

### `00:26.0 – 00:31.0` · Journey 05 — **Cashflow → YTD Paystub Model & Source Citations**
- **Frame:** [`05-cashflow-model.png`](./frames/05-cashflow-model.png)
- **What's Shown:**
  - **Modeled from Uploaded YTD Summary (`v2.17.0`):** Automatically derives monthly run-rates from the uploaded *Google YTD Paystub Summary (Oct 2026)* (`10 mo YTD`): Base Salary (`$20,000/mo`), RSU / GSU Vesting (`$10,000/mo`), 401(k) Pre-Tax (`$2,300/mo`), 401(k) After-Tax / Mega Backdoor (`$1,200/mo`), 401(k) Employer Match (`$1,150/mo`), and HSA Employee (`$430/mo`).
  - **Clickable Source Citations & Manual Overrides:** Each modeled stream links directly back to its source document (`Google YTD Paystub Summary (Oct 2026)`), while manual adjustments display an **`Overridden`** badge so re-syncs never clobber custom assumptions.
- **Voiceover / Narrative:**  
  *"Upload a single YTD paystub and Fin's Cashflow Modeler extracts monthly salary, RSU vesting, 401(k) pre-tax, mega-backdoor, employer match, and HSA contributions—complete with clickable source citations and sticky manual overrides."*

---

### `00:31.4 – 00:36.4` · Journey 06 — **Transactions & Smart Rules**
- **Frame:** [`06-transactions-smart-rules.png`](./frames/06-transactions-smart-rules.png)
- **What's Shown:**
  - **Category-Filtered Ledger + Smart Rule Builder:** Filtered to `Groceries` behind an open **Categorization Rules** modal launched directly from a transaction.
  - **Account-Scoped & `AND`/`OR` Combo Rules + Live Dry-Run Preview:** Scoped to `Chase Sapphire Rewards (••9304)` and `Outflows only (-)` with `WHOLE FOODS` **`OR`** `TRADER JOES`, showing a real-time **`Dry Run: 4 matched · 0 would be updated (4 already match)`** table before saving.
- **Voiceover / Narrative:**  
  *"Clean up transactions in seconds with Smart Rules: scope rules to a specific account and direction, combine conditions with AND or OR, and verify every match in a live dry-run preview before applying."*

---

### `00:36.8 – 00:41.8` · Journey 07 — **Encrypted Document Vault & Local RAG**
- **Frame:** [`07-documents-vault-rag.png`](./frames/07-documents-vault-rag.png)
- **What's Shown:**
  - **Ask Your Financial Vault (100% Local BM25 RAG):** Natural-language query *"What is my 401k employer match and GOOG stock unit YTD?"* answered locally with 3 clickable document citations (*Google YTD Paystub Summary*, *Vanguard 401(k) Q3 Statement*, *Schwab GOOG RSU Vesting Summary*).
  - **Deduplicated Upload & Inline Rename (`v2.17.0`):** SHA-256 deduplicated encrypted storage with version series keys, inline document renaming that propagates across linked paystub citations, and zero external API calls.
- **Voiceover / Narrative:**  
  *"Finally, store paystubs, tax forms, and equity schedules inside the encrypted Document Vault—with deduplicated uploads, inline renaming, and offline BM25 search that cites exact passages without ever leaving your machine."*

---

### `00:42.2 – 00:46.7` · Closing Card — *Your Financial Truth. 100% Local. Zero Telemetry.*
- **Visual:** 4-pillar summary card (*SQLCipher AES-256 Vault*, *Exact Minor-Unit Math*, *Double-Entry Verified*, *Offline BM25 Vault RAG*).
- **Voiceover / Narrative:**  
  *"Fin v2.17.0. Your financial truth—100% local, mathematically verified, and completely yours."*
