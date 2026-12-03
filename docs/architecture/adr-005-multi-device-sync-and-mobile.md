# ADR-005: Multi-Device Sync and Native Mobile Architecture

- **Status:** Accepted (Roadmap Blueprint)
- **Date:** 2026-12-02
- **Owner:** Architecture
- **Related:** ADR-001 (Storage), ADR-004 (Local-to-Remote Deployment)

---

## Context

Fin currently supports single-host loopback execution, native macOS WebView packaging (`app/desktop.py`), Docker, Render Blueprint deployment (`render.yaml`), and remote access via Tailscale Serve or Cloudflare Access. Users frequently ask for:

1. Accessing the same household vault seamlessly across laptop, phone, and a partner's device.
2. Offline-capable mobile usage (viewing budgets, balances, or uploading a receipt/paystub PDF from iOS/Android).

Directly syncing `vault.sqlcipher` across cloud drives (iCloud Drive, Dropbox, OneDrive) is **explicitly rejected**: SQLite WAL mode (`vault.sqlcipher-wal`, `-shm`) corrupts deterministically when two machines append pages before cloud sync converges.

---

## Decision: 3-Phase Multi-Device & Mobile Strategy

### Phase 1: Remote Vault + Installable PWA + Capacitor Shell (Low Maintenance)
- **Single-Writer Vault Server (`FIN_DEPLOYMENT_MODE=remote`)**: A home mini-PC, NAS, Tailscale node, or private Cloud/Render container holds the authoritative encrypted `vault.sqlcipher`.
- **Responsive PWA + Mobile Web**:
  - Ship a web manifest + service worker restricted to static assets only (**never cache `/api/*` responses on disk** to preserve `Cache-Control: no-store` guarantees).
  - Add mobile bottom navigation / condensed cards and biometric WebAuthn unlock over TLS (`public_origin` HTTPS).
- **Thin Native Shell (Capacitor / Tauri Mobile)**:
  - Wraps the same Vite/React bundle without rewriting business logic.
  - Bridges iOS Face ID / Android BiometricPrompt to unlock a locally stored session passphrase or passkey.
  - Registers an OS **Share Sheet target** so users can share PDF statements/paystubs directly into `/api/v1/documents/upload`.

### Phase 2: End-to-End Encrypted Event-Log Sync (True Offline Multi-Device)
To support genuine offline writes on multiple devices without a central always-on SQLCipher server:
- **Append-Only Encrypted Change Log (`sync_oplog`)**:
  - Every mutating repository operation assigns a monotonically ordered Hybrid Logical Clock (`hlc_ts`, `device_id`) and emits a logical mutation record (`entity_type`, `entity_id`, `op`, `field_deltas_json`).
  - Change-log batches are compressed and sealed client-side with a dedicated sub-key derived via HKDF from the household DEK (`AEAD / AES-256-GCM`, AAD bound to `household_id + device_id + seq_range`).
- **Zero-Knowledge Relay / Blob Store**:
  - Any dumb storage backend (S3/R2, WebDAV, iCloud Drive container, or self-hosted relay) stores only ciphertext delta segments (`deltas/<device_id>/<seq>.enc`) + signed compact snapshots.
  - Conflict resolution follows Last-Writer-Wins per field (`max(hlc_ts, device_id)`) for metadata/edits, idempotent `(external_tx_id, source)` deduplication for aggregator/CSV imports, and append-only merge for transactions, notes, and documents.
  - Read-only / derived analytics caches (`document_chunks`, `advisor_recommendations`) are recomputed locally after replay rather than synced.

### Phase 3: Native Mobile Capabilities & Background Fetch
- Local Keychain / Android Keystore storage of per-device wrapping keys (`vault.key.json` extended with `device_slots`).
- Background push wakeups (silent APNs/FCM containing zero financial data — only `"sync_available"`) triggering delta pull on app foreground.

---

## Consequences
- Zero risk of SQLCipher WAL corruption from file-level cloud syncing.
- Solo-maintainer leverage: ~95% of UI and analytics logic remains shared in TypeScript + Python/SQLite (with `sqlcipher` native bindings on mobile only needed in Phase 2, e.g., `@capacitor-community/sqlite` with SQLCipher).
