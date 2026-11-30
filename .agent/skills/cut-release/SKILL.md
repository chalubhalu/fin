---
name: cut-release
description: Execute the gated release process (QA sign-off, Security audit, Director formal approval, version tagging, release notes, and PgM scrum tracker archive update) for Fin releases.
---

# Skill: Cut Release

Use this skill when preparing and cutting any versioned release (`v0.1`, `v0.2`, etc.). Never bypass the Director approval gate.

## Preconditions

1. All milestone scope items are implemented and merged on `main` (or the release candidate branch).
2. `docs/program/scrum-tracker.md`, `docs/qa/test-strategy.md`, `docs/security/security-checklist.md`, and `docs/governance/decisions-log.md` are up to date.

## Workflow Steps

### 1. Pre-Release Verification Gate
- **First-Principles Finance System Audit (`v2.24.0+` Mandatory Gate)**: Confirm `@fin-auditor` has executed the first-principles methodology audit across Portfolio, Net Worth, Cashflow, and Goals (`run_first_principles_audit` / `tests/invariants/test_first_principles_finance_audit.py` + vault verification after user inputs, data syncs, and deployments) and issued explicit `@tech-lead [audit-pass]` sign-off with zero unresolved `fail` checks.
- **QA Verification**: Confirm `@qa` has executed the full regression suite (financial math invariants, reconciliation tests, connector contract tests, household isolation tests, and visual UI checks) and issued explicit release sign-off.
- **Security Verification**: Run the `security-audit` skill and confirm `@sec-eng` has verified all P0 controls for this milestone.
- **Documentation Sync**: Run `update-architecture-docs` to ensure `README.md`, `docs/architecture/system-design.md`, and ADRs reflect the exact shipped system.

### 2. Formal Director Approval
- Present a concise release candidate summary to `@director`:
  - Version tag (`vX.Y.Z`) and commit SHA
  - Included features & closed Scrum items
  - QA test report & Security audit status
  - Known limitations / rollback plan
- **STOP and WAIT** until `@director` records formal approval in `docs/governance/decisions-log.md`.

### 3. Tag & Publish Local Release
- Bump version identifiers consistently (backend, frontend, `CHANGELOG.md`).
- Verify clean working tree (`git status`) and zero untracked secrets or databases.
- Create an annotated git tag:
  ```bash
  git tag -a vX.Y.Z -m "Release vX.Y.Z: <short summary>"
  ```
- Perform local deployment / startup verification (fresh vault bootstrap or migration test from prior version + health check).
- Push to remote ONLY if explicitly requested by the user.

### 4. Post-Release Bookkeeping
- Notify `@pgm` to:
  1. Move delivered items from the active Scrum List into **Recent Launches & Delivered Archive** in `docs/program/scrum-tracker.md` (recording version, date, delivered scope, and Director approval reference).
  2. Update the **Last Updated** timestamp in `docs/program/scrum-tracker.md`.

## Exit Criteria

- [ ] `@fin-auditor` First-Principles Finance System Audit sign-off (`@tech-lead [audit-pass]`) recorded (`v2.24.0+`).
- [ ] QA sign-off recorded.
- [ ] Security sign-off recorded.
- [ ] Director formal approval recorded in `docs/governance/decisions-log.md`.
- [ ] Annotated git tag created and local deployment smoke-tested.
- [ ] `docs/program/scrum-tracker.md` archived and timestamped by `@pgm`.
