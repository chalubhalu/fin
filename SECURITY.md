# Security Policy — Fin - Personal Wealth

## Security Architecture

**Fin - Personal Wealth** is designed from first principles as a **local-first, zero-telemetry** personal and household wealth platform:

- **Encrypted Vault at Rest (AES-256 SQLCipher):** All accounts, balances, transactions, holdings, paystubs, tax profiles, and uploaded documents are stored in `vault.sqlcipher` using SQLCipher AES-256 encryption.
- **Argon2id Key Derivation & Per-Member Key Envelopes:** Each household member's passphrase derives a Key Encryption Key (KEK) via Argon2id to unwrap the vault's Data Encryption Key (DEK) stored in `vault.key.json`. Plaintext passphrases and raw DEKs are never persisted to disk.
- **Encrypted Aggregator Secrets:** Plaid API keys, access tokens, and SimpleFIN setup tokens are encrypted at rest with the vault DEK (AEAD with domain-separated associated data) inside `vault.sqlcipher` — never stored in plaintext config files.
- **Read-Only Aggregator Scopes:** Plaid Link is strictly restricted to read-only products (`transactions`, `investments`, `liabilities`). Fin cannot initiate transfers or payments.
- **Zero Telemetry & Offline Document Intelligence:** Portfolio math, double-entry ledger reconciliation, PDF/XLSX parsing, and BM25 document Q&A run 100% locally in-process. Fin never sends financial records or documents to external analytics or third-party LLM APIs.
- **Network & Browser Hardening:**
  - Loopback-only binding (`127.0.0.1:8420`) by default.
  - Strict `Host` header and `Origin` allowlisting against DNS rebinding and CSRF.
  - `HttpOnly`, `SameSite=Strict` session cookies, CSRF tokens, idle auto-lock, Content Security Policy (CSP), and `Cache-Control: no-store` on all `/api/*` responses.
  - Fail-closed remote perimeter validation (`FIN_DEPLOYMENT_MODE=remote` requires HTTPS `FIN_PUBLIC_ORIGIN` via Tailscale Serve or Cloudflare Access JWT verification).
  - Formula-injection sanitization (`csv` cell escaping), zip-bomb / XXE guards in `.xlsx` parsing, and strict `watch_dir` traversal protection.

## Supported Versions

Security fixes are applied to the latest `main` release series (`3.x`). Please ensure you run the latest tagged release.

## Reporting a Vulnerability

**Please do not open public GitHub issues for suspected security vulnerabilities.**

To report a vulnerability responsibly:

1. Use **GitHub Private Vulnerability Reporting** (`Security` tab -> `Report a vulnerability`) on this repository, if enabled, or contact the repository maintainers privately before public disclosure.
2. Include a clear description of the issue, affected component/version, reproduction steps using **synthetic data only**, and potential impact.
3. Allow reasonable time for triage, patch verification, and release before public disclosure.

Please never include real financial data, vault files, or live API credentials in any report.
