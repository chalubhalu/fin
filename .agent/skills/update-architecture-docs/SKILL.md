---
name: update-architecture-docs
description: Audit implementation changes against docs/architecture/ and update system-design.md, ADRs, and README.md so living architecture documentation never drifts from code.
---

# Skill: Update Architecture Docs

Use this skill after any change to tech stack, database schema, connector contracts, security boundaries, household data model, or deployment topology.

## Workflow Steps

### 1. Detect Drift
- Compare current codebase structure (`backend/`, `frontend/`, `tests/`, `.agent/skills/`) against:
  - `README.md`
  - `docs/architecture/system-design.md`
  - `docs/architecture/adr-*.md`

### 2. Update Living Docs & ADRs
- For incremental refinements (new endpoint, table column, or connector adapter): update `docs/architecture/system-design.md` and the relevant ADR's implementation notes.
- For major architectural reversals or new structural decisions:
  1. Do **not** silently rewrite history — create a new numbered ADR (`adr-00N-<slug>.md`) with Context, Decision, Alternatives Considered, and Consequences.
  2. Mark the superseded ADR status as `Superseded by ADR-00N`.
  3. Request `@director` approval if the change impacts security posture, aggregator strategy, or milestone scope.

### 3. Verify Links & Consistency
- Confirm all referenced file paths exist and align with `docs/engineering/backend-plan.md`, `docs/engineering/frontend-plan.md`, and `docs/security/threat-model.md`.

## Exit Criteria

- [ ] `docs/architecture/system-design.md` reflects current components, data flows, and schemas.
- [ ] New or amended ADRs have accurate status (`Proposed` / `Accepted` / `Superseded`) and date.
- [ ] Cross-references in `README.md` are valid.
