---
name: security-audit
description: Run a repeatable first-principles security audit across the repository, database encryption, secret hygiene, authorization boundaries, and client/server hardening before merges or release gates.
---

# Skill: Security Audit

Use this skill before cutting any release (`v0.1+`) or after modifying authentication, vault encryption, aggregator connectors, household authorization, or remote access configuration.

## Preconditions

1. Read `docs/security/threat-model.md` and `docs/security/security-checklist.md` to confirm all P0 controls for the target release milestone.

## Audit Checklist & Commands (Aligned with `SEC-01`–`SEC-35`)

### 1. Git & Secret Hygiene (`SEC-01`, `SEC-08`, `SEC-18`)
- Verify `.gitignore` blocks `.env*`, `*.db`, `*.sqlite*`, `*.sqlcipher`, `*.key`, `*.pem`, `*.csv`/`*.ofx`/`*.qfx` (outside `tests/fixtures/`), `data/`, `backups/`, `secrets/`, and `logs/`.
- Run `git check-ignore` on sample sensitive filenames and scan tracked files/history with `gitleaks` -> 0 findings.
- Verify centralized log redaction strips canary tokens/secrets/account numbers from logs and HTTP error bodies.

### 2. Storage, Cryptography & Aggregator Safety (`SEC-02`, `SEC-03`, `SEC-09`, `SEC-13`–`SEC-21`)
- Confirm the database file is encrypted at rest (SQLCipher AES-256, dir `0700`, file `0600`) and fails `sqlite3` open + `strings` scan.
- Confirm master KEK uses OS Keychain or Argon2id (>= 64 MiB, >= 3 iterations) with zero plaintext keys on disk.
- Confirm aggregator tokens use AES-256-GCM envelope encryption with AAD bound to `(connection_id, provider, owner_user_id)` (`SEC-13`), strict read-only scopes (`SEC-14`), zero raw institution credential collection (`SEC-15`), OAuth PKCE `S256` + single-use `state` (`SEC-16`), post-DNS SSRF blocking on user-supplied bridge URLs (`SEC-17`), and pull-only sync locally (`SEC-20`).
- Confirm OFX/QFX parsing is XXE-safe, uploads cap at <= 10 MB, and CSV exports escape formula prefixes (`SEC-09`).

### 3. Network, Transport & Browser Hardening (`SEC-04`–`SEC-07`, `SEC-10`, `SEC-27`–`SEC-32`)
- Local mode: confirm backend binds strictly to `127.0.0.1` (`lsof -i`), enforces `Host` allowlist (`403` on DNS rebinding), strict CORS, `HttpOnly; SameSite=Strict` cookies + CSRF + 15-min idle auto-lock, strict CSP + `Cache-Control: no-store`, zero tokens/PII in `localStorage`/`sessionStorage`, XSS escaping, and clean client cache purge on Lock/Switch User.
- Remote mode (`v0.5+`): verify Zero-Trust Tailscale/Cloudflare Access perimeter (`SEC-28`), TLS 1.3 + HSTS + `Secure` cookies (`SEC-29`), Passkey/MFA (`SEC-30`), auth rate limiting (`SEC-31`), SHA-256-hashed opaque sessions (`SEC-32`), encrypted backup restore drill (`SEC-34`), and non-root container (`SEC-35`).

### 4. Couple / Household Authorization Isolation (`SEC-12`, `SEC-22`–`SEC-26`)
- Verify default `visibility = 'private'` on new accounts, UUID primary keys, and append-only `audit_log` coverage.
- Run Cross-User IDOR suite proving Partner A gets uniform `404` on Partner B's `private` resources, owner-only visibility/connection mutations are enforced, and Partner B's `private` balances never leak into Partner A's Combined totals.

### 5. Dependency & Supply-Chain Hygiene (`SEC-11`)
- Verify lockfiles (`uv.lock`, `pnpm-lock.yaml`) are committed and enforced (`--frozen-lockfile`), and run `pip-audit` / `pnpm audit` / `osv-scanner` -> 0 Critical / 0 High unmitigated CVEs.

## Exit Criteria

- [ ] Every applicable P0 item in `docs/security/security-checklist.md` has recorded pass evidence.
- [ ] Zero unresolved Critical or High findings.
- [ ] Security sign-off recorded before proceeding to `cut-release`.
