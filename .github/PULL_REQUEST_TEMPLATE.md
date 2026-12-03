## Summary

<!-- Briefly describe what this PR changes and why. Link related issues (e.g., Closes #123). -->

## Changes
- 

## Verification
- [ ] `make test` passes (backend `pytest`, frontend Vitest, root QA & invariants)
- [ ] `cd backend && uv run ruff check app` passes with 0 errors
- [ ] `cd frontend && pnpm run lint && pnpm run build` passes with 0 errors
- [ ] `make security-scan` (`gitleaks` + `.gitignore` hygiene) passes with 0 leaks
- [ ] If schema changed: SQLCipher-safe Alembic migration added under `backend/alembic/versions/` (`render_as_batch=True`) and tested on both fresh & legacy vaults

## Privacy & Accounting Checklist (`SEC-01`)
- [ ] **100% Synthetic Data Only:** Zero real names, emails, account numbers, statements, or `~/.local/share/fin/` references.
- [ ] **Exact Money Math:** All monetary values use integer minor units (cents) and `Decimal` (`ROUND_HALF_EVEN`) — zero IEEE-754 floats.
- [ ] **Frontend Privacy:** All monetary and sensitive fields use `SensitiveValue` or privacy-masked inputs (`privacyMode`).
- [ ] **Network & PWA Isolation:** No unlogged outbound calls; `/api/*` remains strictly `Cache-Control: no-store` and bypassed by `sw.js`.
- [ ] **Docs Updated:** Updated `README.md`, `CONTRIBUTING.md`, or `docs/architecture/` if architecture or user-facing behavior changed.
