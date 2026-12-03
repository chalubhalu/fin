# ADR-006: Maintenance Surface Reduction, Monolith Modularization & Alembic Migration Path

- **Status:** Accepted
- **Date:** 2026-12-02
- **Owner:** Architecture
- **Related:** ADR-001 (Storage)

---

## Context

Rapid iteration through v3.4.x expanded Fin to ~4.3 MB of source code across custom PDF/bank parsers, Playwright connectors, tax tables, RAG/BM25 search, Monte Carlo projections, and React views. Several structural maintenance burdens remain for a solo maintainer:

1. **Hand-rolled schema migrations (`backend/app/db/migrate.py`)**: Convenient for auto-upgrading encrypted local vaults at unlock time, and recently anchored with `schema_migrations`, but table rebuilds are still procedural Python strings rather than versioned Alembic revisions.
2. **Residual monoliths**:
   - `backend/app/services/cashflow_service.py` (~1,686 lines)
   - `backend/app/services/document_pipeline.py` (~1,597 lines)
   - `backend/app/services/rag_service.py` (~1,500 lines) → `rag_search.py` extracted in v3.5.0
   - `backend/app/db/models.py` (~773 lines)
   - `frontend/src/types/api.ts` (~2,427 lines) → split into `frontend/src/types/schemas/*` in v3.5.0
   - `frontend/src/lib/demo-api.ts` (~3,758 lines)
3. **Parser & connector drift**: Maintaining brittle institution-specific Playwright/PDF parsers creates high ongoing churn.

---

## Decision

### 1. Phased Alembic Migration Transition (SQLCipher-Safe)
Because `migrate.py` now tracks applied legacy migrations in `schema_migrations`, we can adopt Alembic cleanly without breaking existing encrypted vaults:
1. Initialize `backend/alembic/` with `render_as_batch=True` in `env.py` (mandatory for SQLite/SQLCipher `ALTER TABLE` constraint & column changes).
2. Configure `env.py` to accept the already-unlocked SQLCipher `Connection` / `Engine` from `VaultRuntime` so Alembic never needs plaintext SQLite files or passphrase prompts during `unlock_vault()`.
3. Create baseline revision `0001_v350_baseline.py` matching current `models.py` and stamp existing vaults automatically when `ensure_schema()` detects `schema_migrations` populated.
4. Keep `migrate.py` solely as the legacy pre-v3.5 upgrader + Alembic runner (`alembic.command.upgrade(cfg, "head")` on unlocked `conn`).

### 2. Progressive Monolith Split Plan
- **Completed in v3.4.0 – v3.5.0**:
  - `cashflow_sankey.py` → `cashflow_plan.py`, `cashflow_flows.py`, `cashflow_audit.py`
  - `net_worth.py` → `net_worth_guards.py`, `net_worth_intraday.py`, `net_worth_breakdown.py`
  - `plaid_service.py` → `plaid_config.py`
  - `rag_service.py` → `rag_search.py` (tokenization, chunking, BM25 ranking)
  - `tax_service.py` → `tax_tables.py` (data-driven 50-state + DC + filing-status rules)
  - `frontend/src/types/api.ts` → domain modules under `frontend/src/types/schemas/*` with barrel re-export
- **Next Target Splits**:
  - `document_pipeline.py` → `ingestion/router.py`, `ingestion/extractors.py`, `ingestion/postprocess.py`
  - `cashflow_service.py` → `cashflow/recurring.py`, `cashflow/flex_budget.py`, `cashflow/insights.py`
  - `demo-api.ts` → `demo/fixtures.ts`, `demo/state.ts`, `demo/routes/*.ts`

### 3. Maintenance Surface Reduction for Connectors & Parsers
- **Prefer Aggregators + Standard Formats**: Prioritize Plaid, SimpleFIN Bridge, SnapTrade, and OFX/QFX/CSV imports over brittle institution-specific web scrapers (`experimental` / community-contributed adapters remain opt-in and non-blocking in CI).
- **Local LLM-Assisted Fallback Extraction**: For unfamiliar PDF/statement layouts where deterministic regex matchers fail, leverage the optional loopback LLM adapter (`app/services/llm_provider.py`, defaulting to `gemma3:4b`) to propose structured fields into the existing preview/confirmation workflow (`SEC-09`) — keeping deterministic Pydantic validation before anything commits to SQLCipher.
