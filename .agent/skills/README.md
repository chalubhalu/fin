# Workspace Agentic Skills (`.agent/skills/`)

This directory contains reusable, composable agentic workflows built as standard `SKILL.md` packages so recurring engineering, security, and release operations are deterministic, auditable, and decomposable.

## Skill Catalog

| Skill | Path | Purpose | Primary Trigger |
| --- | --- | --- | --- |
| `add-institution-connector` | `.agent/skills/add-institution-connector/SKILL.md` | Add or update a financial aggregator connector or institution-specific adapter (API or CSV/OFX) with golden fixtures and reconciliation tests | Adding/fixing support for any institution (e.g., SFCU, Robinhood, Schwab, Vanguard, my529, HealthEquity, Chase) |
| `security-audit` | `.agent/skills/security-audit/SKILL.md` | Execute repeatable pre-merge / pre-release security verification against `docs/security/security-checklist.md` | Before every release gate, after auth/crypto/connector changes |
| `cut-release` | `.agent/skills/cut-release/SKILL.md` | Execute the gated release checklist across QA, Security, Director approval, tagging, and PgM tracker archiving | Cutting `v0.1`, `v0.2`, ... |
| `update-architecture-docs` | `.agent/skills/update-architecture-docs/SKILL.md` | Audit code/schema drift against `docs/architecture/` and author or supersede ADRs | Any structural, schema, connector, or deployment change |
| `financial-advisor` | `.agent/skills/financial-advisor/SKILL.md` | Evaluate/extend the local-only, read-only 4-pillar financial advisor (Portfolio, CA MFJ Tax, Cashflow, Forecast) | Adding advisory rules or running financial health diagnostics |

## Authoring Standards

1. **Single Responsibility**: Each skill encapsulates one repeatable workflow with clear inputs, preconditions, step-by-step verification, and outputs.
2. **No Hardcoded Secrets or Real Financial Data**: Skills must only reference synthetic test fixtures under `tests/fixtures/` and never log tokens, account numbers, or balances.
3. **Verifiable Exit Criteria**: Every skill ends with objective pass/fail verification commands or checklist items.
4. **Cross-Role Alignment**: Skills reference canonical governance and verification docs (`docs/security/security-checklist.md`, `docs/qa/test-strategy.md`, `docs/governance/decisions-log.md`, `docs/program/scrum-tracker.md`).
