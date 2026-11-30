---
name: add-institution-connector
description: Add or update a financial aggregator connector or institution-specific adapter (API, SimpleFIN, Plaid, SnapTrade, or CSV/OFX fallback) with contract tests, synthetic golden fixtures, and documentation updates.
---

# Skill: Add Institution Connector

Use this skill whenever adding a new financial aggregator provider, adding an institution-specific quirk handler, or implementing a CSV/OFX statement parser fallback.

## Preconditions

1. Review `docs/architecture/adr-002-connector-and-aggregator-architecture.md` to confirm the canonical `InstitutionConnector` interface and capability flags (`accounts`, `balances`, `transactions`, `holdings`, `realtime_quotes`).
2. Review `docs/security/security-checklist.md` to confirm token storage, read-only scope enforcement, and log redaction rules.
3. Verify no real account statements, live credentials, or PII are placed inside the repository.

## Workflow Steps

### 1. Define Institution Profile & Capabilities
- Register or update the institution entry in the connector registry (institution ID, display name, supported account types, primary provider, fallback provider, known quirks such as MFA re-auth cadence or pending-transaction behavior).
- Enforce **read-only** scopes explicitly (reject write/transfer/trade permissions at adapter configuration time).

### 2. Implement the Connector / Adapter
- Implement the `InstitutionConnector` contract (`authenticate` / `link`, `fetch_accounts`, `fetch_balances`, `fetch_transactions`, `fetch_holdings`, `health_check`).
- Map all currency amounts to **exact integer minor units (cents)** and all investment quantities/prices to **fixed-precision `Decimal`** (never IEEE-754 `float`).
- Normalize external IDs deterministically (`provider + external_account_id`, `provider + external_tx_id`, or canonical content hash for CSV/OFX rows) to guarantee idempotent syncs.
- Classify errors into canonical error codes (`AUTH_EXPIRED`, `MFA_REQUIRED`, `RATE_LIMITED`, `INSTITUTION_DOWN`, `PARSE_ERROR`, `UNKNOWN`) without exposing raw provider secrets or account numbers in messages or logs.

### 3. Add Synthetic Golden Fixtures & Contract Tests
- Add **100% synthetic** fixtures under `tests/fixtures/<connector_name>/` (no real account numbers, names, or real balances).
- Verify:
  1. Idempotent re-sync produces zero duplicate accounts, transactions, or holdings.
  2. Net worth & balance reconciliation matches expected exact totals.
  3. Pending-to-posted transaction transitions update cleanly without double-counting.
  4. Error paths (`MFA_REQUIRED`, malformed CSV, partial API failure) degrade gracefully and preserve last-known-good state.

### 4. Security & Documentation Updates
- Run the `security-audit` skill checks on the new connector code (no secret leakage in logs, no hardcoded tokens, encrypted credential lookup via vault service only).
- Update the compatibility matrix in `docs/architecture/adr-002-connector-and-aggregator-architecture.md` and `docs/engineering/backend-plan.md` if capabilities or fallbacks changed.

## Exit Criteria

- [ ] Connector passes all unit + contract + golden fixture tests.
- [ ] Zero floating-point arithmetic used for currency, share quantities, or cost basis.
- [ ] Zero real PII/credentials in fixtures, logs, or git diff.
- [ ] Documentation updated to reflect new institution/provider support.
