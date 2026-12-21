"""Cryptographic primitives for multi-slot vault key envelope, Argon2id, and session tokens."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from argon2 import PasswordHasher
from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

ARGON2_TIME_COST = 3
ARGON2_MEMORY_COST = 65536  # 64 MiB (ADR-001 / SEC-03)
ARGON2_PARALLELISM = 1
KEY_LEN = 32  # 256-bit

_password_hasher = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_COST,
    parallelism=ARGON2_PARALLELISM,
    hash_len=KEY_LEN,
)


def _b64e(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def _b64d(value: str) -> bytes:
    return base64.urlsafe_b64decode(value.encode("ascii"))


def hash_passphrase(passphrase: str) -> str:
    """Hash a user passphrase with Argon2id for user authentication."""
    return _password_hasher.hash(passphrase)


def verify_passphrase(stored_hash: str, passphrase: str) -> bool:
    """Verify a user passphrase against an Argon2id hash."""
    try:
        return _password_hasher.verify(stored_hash, passphrase)
    except Exception:
        return False


def derive_kek(passphrase: str, salt: bytes) -> bytes:
    """Derive a 256-bit Key Encryption Key using Argon2id."""
    return hash_secret_raw(
        secret=passphrase.encode("utf-8"),
        salt=salt,
        time_cost=ARGON2_TIME_COST,
        memory_cost=ARGON2_MEMORY_COST,
        parallelism=ARGON2_PARALLELISM,
        hash_len=KEY_LEN,
        type=Type.ID,
    )


def derive_passkey_kek(secret_bytes: bytes, salt: bytes) -> bytes:
    """Derive a 256-bit Key Encryption Key for a WebAuthn passkey slot via HKDF-SHA256."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_LEN,
        salt=salt,
        info=b"fin-webauthn-kek-v1",
    )
    return hkdf.derive(secret_bytes)


def wrap_dek(dek: bytes, kek: bytes, slot_id: str) -> dict[str, Any]:
    """Wrap the 256-bit SQLCipher DEK with AES-256-GCM bound to slot_id AAD."""
    nonce = secrets.token_bytes(12)
    aad = f"fin-vault-slot:{slot_id}".encode()
    ciphertext = AESGCM(kek).encrypt(nonce, dek, aad)
    return {
        "slot_id": slot_id,
        "nonce": _b64e(nonce),
        "wrapped_dek": _b64e(ciphertext),
    }


def unwrap_dek(slot: dict[str, Any], kek: bytes) -> bytes:
    """Unwrap the 256-bit DEK from a key envelope slot."""
    slot_id = str(slot["slot_id"])
    nonce = _b64d(slot["nonce"])
    ciphertext = _b64d(slot["wrapped_dek"])
    aad = f"fin-vault-slot:{slot_id}".encode()
    return AESGCM(kek).decrypt(nonce, ciphertext, aad)


@dataclass
class KeyEnvelope:
    """Multi-slot vault.key.json manager (per-partner KEK + recovery slot)."""

    version: int
    slots: list[dict[str, Any]]

    @classmethod
    def create_with_primary_slot(
        cls,
        user_id: str,
        passphrase: str,
        display_name: str = "Owner",
        role: str = "owner",
    ) -> tuple[KeyEnvelope, bytes, str]:
        """Generate a random 256-bit DEK and wrap it for the initial user + recovery key."""
        dek = secrets.token_bytes(KEY_LEN)
        user_salt = secrets.token_bytes(16)
        user_kek = derive_kek(passphrase, user_salt)
        user_slot = wrap_dek(dek, user_kek, f"user:{user_id}")
        user_slot["salt"] = _b64e(user_salt)
        user_slot["kdf"] = "argon2id"
        user_slot["type"] = "user"
        user_slot["display_name"] = display_name
        user_slot["role"] = role

        # Offline recovery key slot (stored in envelope wrapped by random recovery secret)
        recovery_secret = secrets.token_urlsafe(24)
        recovery_salt = secrets.token_bytes(16)
        recovery_kek = derive_kek(recovery_secret, recovery_salt)
        recovery_slot = wrap_dek(dek, recovery_kek, "recovery:primary")
        recovery_slot["salt"] = _b64e(recovery_salt)
        recovery_slot["kdf"] = "argon2id"
        recovery_slot["type"] = "recovery"

        return cls(version=1, slots=[user_slot, recovery_slot]), dek, recovery_secret

    def add_user_slot(
        self,
        dek: bytes,
        user_id: str,
        passphrase: str,
        display_name: str = "Partner",
        role: str = "partner",
    ) -> None:
        """Add or replace a partner's KEK slot without sharing passphrases."""
        slot_id = f"user:{user_id}"
        self.slots = [s for s in self.slots if s.get("slot_id") != slot_id]
        salt = secrets.token_bytes(16)
        kek = derive_kek(passphrase, salt)
        slot = wrap_dek(dek, kek, slot_id)
        slot["salt"] = _b64e(salt)
        slot["kdf"] = "argon2id"
        slot["type"] = "user"
        slot["display_name"] = display_name
        slot["role"] = role
        self.slots.append(slot)

    def sync_user_metadata(
        self,
        user_id: str,
        display_name: str,
        role: str,
        avatar_color: str | None = None,
    ) -> bool:
        """Sync non-sensitive user metadata into vault.key.json slot; returns True if changed."""
        slot_id = f"user:{user_id}"
        changed = False
        for slot in self.slots:
            if slot.get("slot_id") == slot_id:
                if slot.get("display_name") != display_name:
                    slot["display_name"] = display_name
                    changed = True
                if slot.get("role") != role:
                    slot["role"] = role
                    changed = True
                if slot.get("avatar_color") != avatar_color:
                    slot["avatar_color"] = avatar_color
                    changed = True
        return changed

    def list_user_selectors(self) -> list[dict[str, Any]]:
        """Return minimal non-sensitive user selectors (id, display_name, role, avatar_color, has_passkeys) for Vault Unlock."""
        passkey_users = {
            str(s.get("user_id"))
            for s in self.slots
            if s.get("type") == "passkey" and s.get("user_id")
        }
        out: list[dict[str, Any]] = []
        for slot in self.slots:
            if slot.get("type") == "user":
                uid = str(slot.get("slot_id", "")).removeprefix("user:")
                if uid:
                    out.append(
                        {
                            "id": uid,
                            "display_name": str(slot.get("display_name", "Member")),
                            "role": str(slot.get("role", "partner")),
                            "avatar_color": slot.get("avatar_color"),
                            "has_passkeys": uid in passkey_users,
                        }
                    )
        return out

    def add_passkey_slot(
        self,
        *,
        dek: bytes,
        user_id: str,
        credential_id: str,
        public_key_b64: str,
        sign_count: int,
        device_name: str,
        rp_id: str,
        mode: str,
        wrap_secret: bytes,
        prf_salt_b64: str | None = None,
        created_at: str,
    ) -> dict[str, Any]:
        """Add or replace a WebAuthn passkey slot wrapping the DEK without storing any raw secret."""
        slot_id = f"passkey:{credential_id}"
        self.slots = [s for s in self.slots if s.get("slot_id") != slot_id]
        salt = secrets.token_bytes(16)
        kek = derive_passkey_kek(wrap_secret, salt)
        slot = wrap_dek(dek, kek, slot_id)
        slot["salt"] = _b64e(salt)
        slot["kdf"] = "hkdf-sha256"
        slot["type"] = "passkey"
        slot["credential_id"] = credential_id
        slot["user_id"] = user_id
        slot["public_key"] = public_key_b64
        slot["sign_count"] = int(sign_count)
        slot["device_name"] = device_name
        slot["rp_id"] = rp_id
        slot["mode"] = mode
        if prf_salt_b64:
            slot["prf_salt"] = prf_salt_b64
        slot["created_at"] = created_at
        slot["last_used_at"] = None
        self.slots.append(slot)
        return {
            "id": credential_id,
            "device_name": device_name,
            "rp_id": rp_id,
            "mode": mode,
            "created_at": created_at,
            "last_used_at": None,
        }

    def list_passkey_slots(self, user_id: str, *, rp_id: str | None = None) -> list[dict[str, Any]]:
        """Return raw passkey slots for a given user (optionally filtered by rp_id)."""
        out: list[dict[str, Any]] = []
        for slot in self.slots:
            if slot.get("type") != "passkey":
                continue
            if slot.get("user_id") != user_id:
                continue
            if rp_id is not None and slot.get("rp_id") != rp_id:
                continue
            out.append(slot)
        return out

    def find_passkey_slot(self, credential_id: str, *, user_id: str | None = None) -> dict[str, Any] | None:
        """Find a passkey slot by credential_id (and optionally verify ownership by user_id)."""
        for slot in self.slots:
            if slot.get("type") != "passkey":
                continue
            if slot.get("credential_id") != credential_id:
                continue
            if user_id is not None and slot.get("user_id") != user_id:
                continue
            return slot
        return None

    def unwrap_passkey_slot(
        self,
        credential_id: str,
        wrap_secret: bytes,
        *,
        user_id: str | None = None,
    ) -> bytes | None:
        """Unwrap the 256-bit DEK from a passkey slot using its HKDF wrap secret."""
        slot = self.find_passkey_slot(credential_id, user_id=user_id)
        if slot is None:
            return None
        try:
            salt = _b64d(slot["salt"])
            kek = derive_passkey_kek(wrap_secret, salt)
            return unwrap_dek(slot, kek)
        except Exception:
            return None

    def update_passkey_usage(self, credential_id: str, *, sign_count: int, last_used_at: str) -> bool:
        """Update monotonic sign_count and last_used_at for a passkey slot."""
        slot = self.find_passkey_slot(credential_id)
        if slot is None:
            return False
        slot["sign_count"] = int(sign_count)
        slot["last_used_at"] = last_used_at
        return True

    def remove_passkey_slot(self, credential_id: str, *, user_id: str) -> bool:
        """Remove a passkey slot strictly owned by user_id; returns True if deleted."""
        before = len(self.slots)
        self.slots = [
            s
            for s in self.slots
            if not (
                s.get("type") == "passkey"
                and s.get("credential_id") == credential_id
                and s.get("user_id") == user_id
            )
        ]
        return len(self.slots) < before

    def unlock_for_user(self, user_id: str, passphrase: str) -> bytes | None:
        """Attempt to unwrap DEK for a specific user slot."""
        target = f"user:{user_id}"
        for slot in self.slots:
            if slot.get("slot_id") == target:
                try:
                    salt = _b64d(slot["salt"])
                    kek = derive_kek(passphrase, salt)
                    return unwrap_dek(slot, kek)
                except Exception:
                    return None
        return None

    def save(self, path: Path) -> None:
        """Persist vault.key.json atomically with 0600 permissions."""
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"version": self.version, "slots": self.slots}, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
        os.chmod(path, 0o600)

    @classmethod
    def load(cls, path: Path) -> KeyEnvelope:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return cls(version=int(raw["version"]), slots=list(raw["slots"]))


def sha256_hex(value: str) -> str:
    """Hash opaque session or CSRF tokens with SHA-256."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def derive_subkey(dek: bytes, purpose: str) -> bytes:
    """Derive a domain-separated 256-bit subkey from the vault DEK via HKDF-SHA256."""
    hkdf = HKDF(
        algorithm=hashes.SHA256(),
        length=KEY_LEN,
        salt=None,
        info=purpose.encode("utf-8"),
    )
    return hkdf.derive(dek)


def encrypt_connection_secret(
    dek: bytes,
    connection_id: str,
    connector_type: str,
    owner_user_id: str,
    payload: dict[str, Any],
) -> tuple[bytes, bytes]:
    """Envelope-encrypt connection credentials/cookies with AES-256-GCM + AAD (SEC-13)."""
    subkey = derive_subkey(dek, "fin-connection-credentials-v1")
    nonce = secrets.token_bytes(12)
    aad = f"{connection_id}|{connector_type}|{owner_user_id}".encode()
    plaintext = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    ciphertext = AESGCM(subkey).encrypt(nonce, plaintext, aad)
    return ciphertext, nonce


def decrypt_connection_secret(
    dek: bytes,
    connection_id: str,
    connector_type: str,
    owner_user_id: str,
    ciphertext: bytes,
    nonce: bytes,
) -> dict[str, Any]:
    """Decrypt connection credentials/cookies, verifying AAD binding (SEC-13)."""
    subkey = derive_subkey(dek, "fin-connection-credentials-v1")
    aad = f"{connection_id}|{connector_type}|{owner_user_id}".encode()
    plaintext = AESGCM(subkey).decrypt(nonce, ciphertext, aad)
    return dict(json.loads(plaintext.decode("utf-8")))
