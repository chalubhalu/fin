# ADR-001: Tech Stack, Encrypted Storage & Exact Financial Arithmetic

- **Status:** Proposed (Pending Gate 1 Review)
- **Date:** 2026-11-25
- **Owner:** Tech Lead (`tech-lead`)
- **Reviewers:** `@sec-eng`, `@backend`, `@frontend`, `@director`

---

## Context

We are building **Fin**, a local-first personal and couple portfolio, net worth, and expense tracker inspired by Monarch Money. The system must:
1. Run locally on a personal macOS machine with minimal operational friction (no mandatory cloud infra or always-on database cluster).
2. Store highly sensitive financial data (bank/credit balances, transactions, investment holdings, aggregator credentials) with strong encryption at rest.
3. Guarantee **exact financial arithmetic** (zero floating-point rounding drift across balances, transactions, fractional shares, crypto, and net worth totals).
4. Integrate cleanly with financial aggregator SDKs (Plaid, SnapTrade, SimpleFIN, Schwab direct OAuth), CSV/OFX/QFX statement parsers, and market data feeds.
5. Deliver a responsive, Monarch-quality web UI with strict client-side security and clean evolution toward remote access.

---

## Decision

### 1. Backend Stack: Python 3.12+ with FastAPI, Pydantic v2, SQLAlchemy 2.0 & Alembic
- **Runtime & Package Manager**: Python 3.12+ managed via `uv` (`uv.lock` pinned).
- **Web / API Framework**: FastAPI + Uvicorn (async I/O for concurrent aggregator syncs and Server-Sent Events).
- **Validation & Contracts**: Pydantic v2 generating an OpenAPI 3.1 schema, from which TypeScript frontend API clients/types are generated.
- **HTTP Client & Scheduler**: `httpx` (strict TLS verification, explicit timeouts, retry with backoff) and in-process `APScheduler` for periodic sync jobs.
- **Cryptography**: `cryptography` (OpenSSL-backed AES-256-GCM, HKDF-SHA256) and `argon2-cffi` (Argon2id memory-hard KDF).

### 2. Local-First Encrypted Database: SQLCipher (SQLite 3 + AES-256)
- **Engine**: SQLCipher (`libsqlcipher` via `sqlcipher3` / `pysqlcipher3`), configured with:
  - AES-256-CBC page encryption + HMAC-SHA512 integrity verification (SQLCipher 4 defaults: 256,000 PBKDF2 iterations or raw 256-bit key derived via Argon2id).
  - `PRAGMA journal_mode = WAL;` and `PRAGMA foreign_keys = ON;`.
  - `PRAGMA cipher_memory_security = ON;` to zero freed memory pages.
- **Location**: Stored outside the git repository (default `~/.local/share/fin/vault.sqlcipher`, configurable via `FIN_DATA_DIR`), with file permissions `0600` (directory `0700`).
- **Multi-Slot Key Management (`SEC-03`, `SEC-23`)**:
  - A random 256-bit Data Encryption Key (DEK) encrypts the SQLCipher database, passed to SQLCipher as a raw hex key (`PRAGMA key = "x'<64-hex>'";`).
  - `vault.key.json` (`0600`) implements a **multi-slot key envelope**: each household member's individual passphrase (via **Argon2id**, `time_cost >= 3`, `memory_cost >= 64 MiB`, `parallelism >= 1`) AND an offline recovery key each independently wrap the 256-bit DEK via **AES-256-GCM** (with per-slot salt, 96-bit nonce, and slot AAD). This guarantees `v0.4` Couple Mode never requires partners to share a passphrase.
  - Optional macOS Keychain integration (`keyring` / Keychain Services) may store a local user's slot unwrap material to unseal the SQLCipher DB engine on startup, but **NEVER bypasses the authenticated HTTP session / vault-unlock cookie (`SEC-06`)**.
- **Credential Defense-in-Depth (`SEC-13`)**: Aggregator access tokens, refresh tokens, SimpleFIN Access URLs, SnapTrade user secrets, and Teller mTLS client private keys (if enabled) are encrypted with a dedicated HKDF-derived subkey (`AES-256-GCM` with per-record random 96-bit nonce and **AAD explicitly bound to `(connection_id, provider, owner_user_id)`** to prevent ciphertext swapping across users or connections).
- **Migrations**: Alembic with mandatory pre-migration encrypted backup copy.

### 3. Frontend Stack: React 19 + Strict TypeScript + Vite 6 + Tailwind CSS v4
- **Architecture**: Decoupled Single-Page Application (SPA) built with **pnpm** (`--frozen-lockfile`), **TanStack Router**, **TanStack Query v5**, **TanStack Table v8 + Virtual**, **Radix UI / shadcn**, **Recharts**, and **d3-sankey**, compiled to static assets and served by FastAPI on the same origin in local production mode (`http://127.0.0.1:8420`).
- **Type Safety**: `strict: true`, `noUncheckedIndexedAccess: true`, `exactOptionalPropertyTypes: true`, OpenAPI-generated request/response types + Zod runtime response parsing.
- **No SSR**: Eliminates server-side rendering secret boundary leaks and keeps the frontend strictly a presentation layer over the hardened REST/SSE API.
- **Self-Hosted Assets (`SEC-07`)**: Fonts (Inter + JetBrains Mono WOFF2) and institution monogram SVGs are bundled locally — zero remote font/image CDNs.

### 4. Exact Financial Arithmetic Invariant (Non-Negotiable)
- **Currency Amounts**: Always stored as signed 64-bit integer minor units (`BIGINT`, e.g., USD cents: `$123.45` = `12345`) paired with ISO-4217 `currency` code.
  - Sign convention: Cash inflows/credits are positive (`> 0`), outflows/debits are negative (`< 0`). Account balances are positive in their natural class (`asset` or `liability`), so `Net Worth = SUM(asset_balance_minor) - SUM(liability_balance_minor)`.
- **Share Quantities, Unit Prices & Ratios**: Stored as canonical exact decimal strings (`TEXT`) in SQLCipher and loaded as Python `decimal.Decimal` (up to 10 fractional digits to support crypto & mutual funds).
- **Rounding Policy**: Intermediate portfolio math stays in full `Decimal` precision; conversion to currency minor units occurs only at final valuation/display boundaries using deterministic `ROUND_HALF_EVEN` (banker's rounding).
- **Wire Serialization**: API responses serialize currency as integer `amount_minor` (and optional formatted/decimal string `"123.45"`) and quantities as decimal strings (`"12.345678"`). IEEE-754 JSON floats are prohibited for monetary values.

---

## Alternatives Considered

| Option | Pros | Cons | Verdict |
| --- | --- | --- | --- |
| **Unified TypeScript (Node/Fastify + `better-sqlite3-multiple-ciphers` + React)** | Single language across stack; shared Zod schemas. | JS lacks native arbitrary-precision `Decimal` (high risk of accidental float coercion); weaker OFX/financial parsing & brokerage SDK ecosystem; native C++ SQLCipher addon ABI fragility across Node upgrades. | Rejected |
| **Next.js Full-Stack Monolith** | Integrated routing/SSR. | SSR blurs security boundary between DB/aggregator secrets and frontend runtime; heavier operational footprint for a local-first tool. | Rejected |
| **PostgreSQL + Docker from Day 1** | Concurrent multi-writer scale; native `NUMERIC` type. | Heavy local-first onboarding friction (requires Docker/Postgres daemon); lacks transparent single-file encryption at rest without complex disk/TDE setup. SQLAlchemy 2.0 + Alembic keeps Postgres as a clean future option if ever needed. | Deferred |
| **Plain SQLite + Column-Only Encryption** | Built into macOS Python without `libsqlcipher`. | Leaks table metadata, amounts, merchants, balances, and transaction patterns on disk/backups unless nearly every column is encrypted (which breaks SQL aggregation/indexing). | Rejected |

---

## Consequences

### Positive
- Single encrypted file on disk makes local backups, vault locking, and machine migration straightforward and secure.
- Python's native `decimal.Decimal` + integer-cent storage eliminates floating-point bugs by construction.
- Rich Python ecosystem accelerates Plaid, SnapTrade, SimpleFIN, Schwab API, and CSV/OFX parser development.
- OpenAPI-generated TypeScript types preserve end-to-end contract safety despite a polyglot backend/frontend.

### Negative / Mitigations
- **Requires `libsqlcipher` native library on macOS**: Mitigated with a single deterministic bootstrap command (`brew install python@3.12 sqlcipher uv node pnpm`) and startup self-test verifying SQLCipher encryption is active (app refuses to run against unencrypted SQLite).
- **Single-writer lock in SQLite/SQLCipher**: Mitigated via WAL mode, `busy_timeout = 5000`, short write transactions, and per-connection sync locking — more than sufficient for 1–2 household users.
