"""Independent QA tests for v0.10.0: Rich Partner Profiles, Avatars, Owner Display & Member Sync Fix."""

from __future__ import annotations

import base64
import json
from pathlib import Path
import sys
import zlib
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _make_png_data_url(extra_bytes: int = 0) -> str:
    """Build a valid minimal 1x1 PNG data URL, optionally padded with an ancillary chunk."""
    import struct

    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    ihdr = chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    idat = chunk(b"IDAT", zlib.compress(b"\x00\xff\x00\xff"))
    pad = chunk(b"tEXt", b"pad=" + b"A" * extra_bytes) if extra_bytes > 0 else b""
    iend = chunk(b"IEND", b"")
    raw = b"\x89PNG\r\n\x1a\n" + ihdr + pad + idat + iend
    return "data:image/png;base64," + base64.b64encode(raw).decode("ascii")


def _init_v010_client(tmp_path: Path) -> tuple[TestClient, Path, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    data_dir = tmp_path / "qa_v010"
    app = create_app(Settings(data_dir=data_dir, deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Profile Sync Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    user_id = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, data_dir, user_id, csrf


def test_v010_member_slot_sync_on_unlock(tmp_path: Path) -> None:
    """Pre-v0.4 vault.key.json slots missing display_name must sync real name & color on unlock."""
    client, data_dir, user_id, csrf = _init_v010_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Set an accent color first
    res = client.patch(
        f"/api/v1/household/members/{user_id}/profile",
        headers=h,
        json={"avatar_color": "#4f46e5"},
    )
    assert res.status_code == 200

    # Lock vault and simulate a legacy pre-v0.4 slot lacking display_name & avatar_color
    assert client.post("/api/v1/vault/lock", headers=h).status_code == 200
    key_path = data_dir / "vault.key.json"
    key_data = json.loads(key_path.read_text(encoding="utf-8"))
    for slot in key_data.get("slots", []):
        slot.pop("display_name", None)
        slot.pop("avatar_color", None)
    key_path.write_text(json.dumps(key_data, indent=2), encoding="utf-8")

    # Unlocking must sync display_name & avatar_color back into vault.key.json
    unlock_res = client.post(
        "/api/v1/vault/unlock",
        json={"user_id": user_id, "passphrase": PASSPHRASE},
    )
    assert unlock_res.status_code == 200

    vault_users = client.get("/api/v1/vault/users").json()["users"]
    assert len(vault_users) == 1
    assert vault_users[0]["display_name"] == "Alex"
    assert vault_users[0]["avatar_color"] == "#4f46e5"


def test_v010_profile_edit_avatar_validation_and_self_edit_authz(tmp_path: Path) -> None:
    """Verify valid PNG upload, SVG XSS rejection, >512KB cap, and strict self-edit 403."""
    client, _data_dir, alex_id, csrf = _init_v010_client(tmp_path)
    h_alex = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Valid PNG + rich profile update
    valid_png = _make_png_data_url()
    res = client.patch(
        f"/api/v1/household/members/{alex_id}/profile",
        headers=h_alex,
        json={
            "display_name": "Alex Rivera",
            "birth_year": 1990,
            "avatar_data_url": valid_png,
            "avatar_color": "#0d9488",
            "employment_status": "employed",
            "employer_name": "Acme Corp",
            "job_title": "Staff Engineer",
            "annual_compensation_minor": 25_000_000,
            "target_retirement_age": 55,
            "notes": "Maxing 401k",
        },
    )
    assert res.status_code == 200, res.text
    member = res.json()["member"]
    assert member["display_name"] == "Alex Rivera"
    assert member["avatar_data_url"].startswith("data:image/png;base64,")
    assert member["annual_compensation_minor"] == 25_000_000
    assert member["job_title"] == "Staff Engineer"

    # SVG must be strictly rejected (SEC-10)
    svg_b64 = base64.b64encode(b"<svg onload=alert(1)></svg>").decode("ascii")
    svg_res = client.patch(
        f"/api/v1/household/members/{alex_id}/profile",
        headers=h_alex,
        json={"avatar_data_url": f"data:image/svg+xml;base64,{svg_b64}"},
    )
    assert svg_res.status_code == 422

    # > 512 KB payload must be rejected
    oversized_png = _make_png_data_url(extra_bytes=530_000)
    big_res = client.patch(
        f"/api/v1/household/members/{alex_id}/profile",
        headers=h_alex,
        json={"avatar_data_url": oversized_png},
    )
    assert big_res.status_code in (413, 422)

    # Enroll partner Sam and verify cross-user edit is forbidden (403)
    enroll = client.post(
        "/api/v1/household/members",
        headers=h_alex,
        json={
            "display_name": "Sam",
            "email": "sam@example.com",
            "passphrase": "sam-correct-horse-battery-staple",
        },
    )
    assert enroll.status_code == 201
    enroll_body = enroll.json()
    sam_id = (enroll_body.get("user") or enroll_body.get("member") or enroll_body)["id"]

    # Cross-user PATCH by Alex on Sam -> 403
    cross_res = client.patch(
        f"/api/v1/household/members/{sam_id}/profile",
        headers=h_alex,
        json={"job_title": "Tampered"},
    )
    assert cross_res.status_code == 403


def test_v010_enriched_accounts_owner_and_shared_owners(tmp_path: Path) -> None:
    """Verify GET /api/v1/accounts returns owner avatar/name and shared_owners[] on joint accounts."""
    client, _data_dir, alex_id, csrf = _init_v010_client(tmp_path)
    h_alex = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    valid_png = _make_png_data_url()
    assert client.patch(
        f"/api/v1/household/members/{alex_id}/profile",
        headers=h_alex,
        json={"avatar_data_url": valid_png, "avatar_color": "#4f46e5"},
    ).status_code == 200

    enroll = client.post(
        "/api/v1/household/members",
        headers=h_alex,
        json={
            "display_name": "Sam",
            "email": "sam@example.com",
            "passphrase": "sam-correct-horse-battery-staple",
        },
    )
    assert enroll.status_code == 201
    sam_id = (enroll.json().get("user") or enroll.json().get("member") or enroll.json())["id"]

    # Individual account owned by Alex
    indiv = client.post(
        "/api/v1/accounts/manual",
        headers=h_alex,
        json={
            "institution_id": "chase",
            "name": "Alex Checking",
            "mask_last4": "1111",
            "account_class": "cash",
            "account_subtype": "checking",
            "is_liability": False,
            "ownership_scope": "household",
            "current_balance_minor": 500_000,
        },
    )
    assert indiv.status_code == 201, indiv.text

    # Alex's side of Joint Savings
    joint_alex = client.post(
        "/api/v1/accounts/manual",
        headers=h_alex,
        json={
            "institution_id": "stanford_fcu",
            "name": "Joint Savings",
            "mask_last4": "2222",
            "account_class": "cash",
            "account_subtype": "savings",
            "is_liability": False,
            "ownership_scope": "household",
            "current_balance_minor": 2_000_000,
        },
    )
    assert joint_alex.status_code == 201, joint_alex.text
    primary_id = joint_alex.json()["id"]

    # Switch to Sam to create Sam's side of Joint Savings, then merge into a joint account
    assert client.post("/api/v1/vault/lock", headers=h_alex).status_code == 200
    assert client.post(
        "/api/v1/vault/unlock",
        json={"user_id": sam_id, "passphrase": "sam-correct-horse-battery-staple"},
    ).status_code == 200
    h_sam = {"X-CSRF-Token": client.get("/api/v1/auth/csrf").json()["csrf_token"], "Origin": ORIGIN}

    joint_sam = client.post(
        "/api/v1/accounts/manual",
        headers=h_sam,
        json={
            "institution_id": "stanford_fcu",
            "name": "Joint Savings (Sam)",
            "mask_last4": "2222",
            "account_class": "cash",
            "account_subtype": "savings",
            "is_liability": False,
            "ownership_scope": "household",
            "current_balance_minor": 2_000_000,
        },
    )
    assert joint_sam.status_code == 201, joint_sam.text
    dup_id = joint_sam.json()["id"]

    merge_res = client.post(
        "/api/v1/accounts/merge-joint",
        headers=h_sam,
        json={"primary_account_id": primary_id, "duplicate_account_id": dup_id},
    )
    assert merge_res.status_code == 200, merge_res.text

    accounts = client.get("/api/v1/accounts").json()["accounts"]
    by_name = {a["name"]: a for a in accounts}

    assert by_name["Alex Checking"]["owner_display_name"] == "Alex"
    assert by_name["Alex Checking"]["owner_avatar_color"] == "#4f46e5"
    assert by_name["Alex Checking"]["owner_avatar_data_url"].startswith("data:image/png;base64,")
    assert by_name["Alex Checking"]["shared_owners"] == []

    shared_owners = by_name["Joint Savings"]["shared_owners"]
    assert {o["display_name"] for o in shared_owners} == {"Alex", "Sam"}
