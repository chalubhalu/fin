# ADR-004: Local-First to Secure Remote Access Evolution

- **Status:** Proposed v2 — Gate 2 Locked Target (Windows Server + Docker Compose + Tailscale Serve per User `#70`)
- **Date:** 2026-11-25
- **Owner:** Tech Lead (`tech-lead`)
- **Reviewers:** `@sec-eng`, `@backend`, `@frontend`, `@director`

---

## Context

Fin starts as a **local-first** application running on the user's own macOS machine (`v0.1–v0.4`), then evolves to **secure remote access** (`v0.5`) so both partners can check net worth, portfolio performance, and expenses from phones or laptops away from home — without compromising financial-grade security.

Exposing a self-hosted financial vault directly to the public internet introduces severe threats (credential stuffing, zero-day exploits, TLS misconfiguration, DDoS, webhook abuse). We need a first-principles deployment progression that keeps local mode dead-simple and remote mode hardened by default.

---

## Decision

We adopt a **3-Stage Progressive Deployment Architecture** governed by an explicit `FIN_DEPLOYMENT_MODE` environment flag (`local` | `remote`) and a mandatory Director + Security **Remote Exposure Gate** (`DEC-000`).

### Stage 1 (v0.1–v0.4): Local-First Loopback Mode (`FIN_DEPLOYMENT_MODE=local`, Default)
- **Network Binding**: FastAPI/Uvicorn binds strictly to `127.0.0.1:8420`. The application refuses to bind `0.0.0.0` in `local` mode.
- **Same-Origin Static Serving**: Built frontend assets are served directly by FastAPI on `http://127.0.0.1:8420` (in dev mode, Vite proxies `/api` strictly to `127.0.0.1:8420`).
- **Local Attack Defenses**:
  - `Host` header allowlist (`127.0.0.1:8420`, `localhost:8420`) to block **DNS rebinding**.
  - Strict `Origin` + CSRF protection to block **localhost CSRF** from malicious browser tabs.
  - **Vault Unlock vs. HTTP Session Separation (`SEC-06`)**: Vault DEK unseal uses the user's individual slot in `vault.key.json` (Argon2id) or optional macOS Keychain auto-unseal, plus configurable idle auto-lock (default 15 min). **Critical invariant**: optional macOS Keychain auto-unseal unlocks the SQLCipher DB engine only and **NEVER bypasses the authenticated HTTP session / vault-unlock cookie (`SEC-06`)**.
- **Data Portability & Backups**: Encrypted local backups (`fin backup create`) export an already-encrypted SQLCipher snapshot + checksum so users can safely copy backups to iCloud Drive, Time Machine, or external media without exposing plaintext.

### Stage 2 (v0.5 — Locked Target Deployment): Windows 10 (Docker Desktop/WSL2) + Tailscale Serve / Sidecar
Per user infrastructure (`#70`, `#92`: existing **Windows 10** home server running Home Assistant in a VM and media apps on **Docker**, with **Tailscale** already deployed across all devices), we lock the production deployment target to:

- **Host Packaging: Windows 10 (Docker Compose via Docker Desktop / WSL2)**
  - Single `docker-compose.yml` running `fin-app` (FastAPI + static SPA + SQLCipher) as an isolated non-root user (`cap_drop: ALL`, `no-new-privileges`, **no Docker socket mount**, `SEC-35`) with a persistent encrypted data volume (`FIN_DATA_DIR=/data`) and scheduled encrypted backup task (`SEC-34`).
  - **Co-Hosted Service Isolation (`SEC-28`, `#77`)**: Because the Windows 10 host also runs media apps in Docker, a Home Assistant VM, and SMB shares, `FIN_DATA_DIR` on the host MUST enforce strict **Windows NTFS `icacls` ACLs** (granting access solely to the dedicated Fin service/container user, since POSIX `chmod 0600` does not protect against co-hosted Windows services).
  - Binds strictly to `127.0.0.1:8420` on the Windows 10 host — **zero open LAN or router ports**.
- **Remote Perimeter: Tailscale Serve or Tailscale Sidecar (`https://fin.<tailnet>.ts.net` -> `127.0.0.1:8420`)**
  - Automatic Let's Encrypt TLS certificates managed by Tailscale (`tailscale serve` on host or a `tailscale/tailscale` sidecar container sharing the network namespace); mutual WireGuard device authentication across both partners' laptops and phones.
  - Tailscale ACLs restrict access strictly to the couple's authorized devices.
- *(Cloudflare Tunnel + Cloudflare Access remains an optional supported alternative if browser access from non-Tailscale devices is ever needed.)*

---

## Mandatory Application-Layer Hardening in `FIN_DEPLOYMENT_MODE=remote`

Even behind Tailscale or Cloudflare Access (defense in depth — never rely solely on the network perimeter), `FIN_DEPLOYMENT_MODE=remote` enforces **fail-closed startup invariants**. The server **refuses to start** unless ALL of the following are configured:

1. **TLS, Host & Trusted Proxy Enforcement (`SEC-28`, `SEC-29`)**:
   - `FIN_PUBLIC_ORIGIN` must use `https://`; TLS 1.3 (min TLS 1.2 strong ciphers); session cookies enforce `Secure; HttpOnly; SameSite=Strict`; `Strict-Transport-Security: max-age=31536000; includeSubDomains` enabled.
   - Remote `TrustedHostMiddleware` restricts `Host` headers strictly to the exact hostname of `FIN_PUBLIC_ORIGIN`.
   - `X-Forwarded-For` and `X-Forwarded-Proto` headers are trusted **strictly from `127.0.0.1`** (the exact local Tailscale/cloudflared/Caddy proxy process — never arbitrary peers).
   - When `FIN_REMOTE_PROXY=cloudflare_access`, the backend MUST verify the `Cf-Access-Jwt-Assertion` header on every request against the configured Cloudflare Access team JWKS, validating cryptographic signature, `aud`, and `exp` claims at the application layer (`SEC-28`).
2. **Strong User Authentication (`SEC-30`)**: Passkey (WebAuthn) and/or Argon2id password + mandatory TOTP/WebAuthn MFA required for all remote user logins.
3. **Hardened Session Management (`SEC-32`)**: >= 256-bit cryptographically random opaque session tokens stored **SHA-256 hashed** in DB (never raw), rotated on auth, idle timeout (15–30 min), absolute max lifetime (<= 24h), and a "Revoke All Sessions" UI control.
4. **Rate Limiting & Lockout (`SEC-31`)**: Strict rate limiting keyed on **both** verified client IP AND account/user ID on `/api/v1/auth/*`, vault-unlock, and MFA endpoints (e.g., max 5 failed attempts / 15 min) with exponential backoff and `audit_logs` security alerts.
5. **Webhook Isolation — Conditional (`SEC-20`, `SEC-33`)**: Zero inbound webhooks are mounted in local mode. If Plaid/SnapTrade webhooks are ever enabled remotely in `v0.5+`, ONLY the dedicated signed webhook endpoint (`/api/v1/webhooks/<provider>`) may be exposed, every request MUST verify cryptographic signature (e.g., Plaid `Plaid-Verification` ES256 JWT + constant-time `request_body_sha256` + <= 5 min `iat` window), and webhooks act strictly as pull triggers.
6. **Encrypted Off-Site Backups & Container Least Privilege (`SEC-34`, `SEC-35`)**: Automated backups are client-side encrypted (`age` or encrypted SQLCipher snapshot) with recovery key stored offline and verified via clean restore drills; remote containers run as non-root with `cap_drop: ALL` and `no-new-privileges`.

---

## Alternatives Considered

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **Public Internet + Router Port Forwarding** | No client VPN app needed. | Exposes personal financial vault directly to automated scanners, brute-force, and zero-day attacks; requires Dynamic DNS & firewall maintenance. | Rejected |
| **Cloud SaaS Backend (AWS/Supabase/Firebase)** | Always-on remote access out of the box. | Violates local-first requirement; places sensitive financial DB on third-party infrastructure; ongoing cloud security & cost overhead. | Rejected |
| **Tailscale (`tailscale serve`) + App-Layer Auth/MFA** | Zero open ports, automatic HTTPS, device identity + app MFA defense-in-depth, free personal tier for couples, works on macOS/iOS/Android. | Requires Tailscale client on partner devices. | **Recommended** |
| **Cloudflare Tunnel + Cloudflare Access** | Zero open ports, browser-accessible without VPN client. | Relies on Cloudflare TLS termination (edge sees decrypted HTTP unless mTLS/tunnel-only). | **Supported Alternative** |

---

## Consequences

### Positive
- Zero code rewrite between `v0.1` local usage and `v0.5` remote access — the same FastAPI + React + SQLCipher binary runs in both modes.
- Fail-closed `remote` startup checks make accidental insecure exposure structurally impossible.
- Local-first polling avoids needing any public webhook URL during `v0.1–v0.4`.

### Negative / Mitigations
- **Local machine must be awake for remote access in Stage 2**: Mitigated by optional migration to a low-power home Mac Mini / Raspberry Pi / encrypted self-hosted VPS running the exact same Tailscale + Docker setup in Stage 3.
