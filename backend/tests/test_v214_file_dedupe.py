"""v2.14.0 tests: Duplicate file deduplication by SHA-256 checksum & filename across upload, batch, and inbox."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Transaction, User, VaultDocument
from app.main import create_app
from app.services.inbox_service import scan_watch_folder
from tests.conftest import init_and_get_csrf


def test_single_batch_and_inbox_file_deduplication(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v214_dedup", deployment_mode="local")
    app = create_app(settings)

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        )

        stmt_bytes = b"Chase Checking Statement\n2026-10-12 COFFEE SHOP -6.50\n"

        # 1. Exact same file uploaded twice -> 2nd returns duplicate=True, reason="checksum", skipped=True
        u1 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements"},
            files={"file": ("chase_oct.txt", stmt_bytes, "text/plain")},
        )
        assert u1.status_code == 201
        assert u1.json().get("duplicate") is not True

        u2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements"},
            files={"file": ("chase_oct.txt", stmt_bytes, "text/plain")},
        )
        assert u2.status_code == 201
        assert u2.json()["duplicate"] is True
        assert u2.json()["duplicate_reason"] == "checksum"
        assert u2.json()["skipped"] is True

        # 2. Same bytes under different filename -> skipped with duplicate_reason="checksum"
        u3 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "allow_new_version": "true"},
            files={"file": ("copy_stmt.txt", stmt_bytes, "text/plain")},
        )
        assert u3.status_code == 201
        assert u3.json()["duplicate"] is True
        assert u3.json()["duplicate_reason"] == "checksum"

        # 3. Different bytes with same filename -> skipped by default, creates v2 when allow_new_version=true
        v2_bytes = b"Chase Checking Statement\n2026-10-13 BAKERY -12.00\n"
        u4 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements"},
            files={"file": ("chase_oct.txt", v2_bytes, "text/plain")},
        )
        assert u4.status_code == 201
        assert u4.json()["duplicate"] is True
        assert u4.json()["duplicate_reason"] == "filename"

        u5 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "allow_new_version": "true"},
            files={"file": ("chase_oct.txt", v2_bytes, "text/plain")},
        )
        assert u5.status_code == 201
        assert u5.json().get("duplicate") is not True
        assert u5.json()["version_number"] == 2

        with Session(app.state.vault_runtime.engine) as db:
            txs = list(db.scalars(select(Transaction)))
            assert len(txs) == 2  # 1 from u1, 1 from u5 (no duplicate txs from u2/u3/u4)

        # 4. Batch upload with in-batch duplicate + DB duplicate
        new_bytes = b"Vanguard Brokerage Positions\nSymbol,Quantity,Market Value\nVTI,10,$2500.00\n"
        batch_res = c.post(
            "/api/v1/documents/upload-batch",
            headers={"X-CSRF-Token": csrf},
            data={"category": "auto"},
            files=[
                ("files", ("vanguard_new.csv", new_bytes, "text/csv")),
                ("files", ("vanguard_new.csv", new_bytes, "text/csv")),  # in-batch duplicate
                ("files", ("chase_oct.txt", stmt_bytes, "text/plain")),  # DB duplicate
            ],
        )
        assert batch_res.status_code == 200
        bdata = batch_res.json()
        assert bdata["succeeded"] == 1
        assert bdata["skipped_duplicates"] == 2
        statuses = [r["status"] for r in bdata["results"]]
        assert statuses == ["uploaded", "duplicate", "duplicate"]

        # 5. Watch-folder scan_inbox skips files matching existing VaultDocument checksum or filename
        watch_dir = tmp_path / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "different_name_same_bytes.csv").write_bytes(new_bytes)
        (watch_dir / "chase_oct.txt").write_bytes(b"Completely different content 123\n")
        (watch_dir / "brand_new_stmt.csv").write_text("Date,Description,Amount\n2026-10-20,BOOKSTORE,-19.99\n")

        c.put(
            "/api/v1/inbox/config",
            headers={"X-CSRF-Token": csrf},
            json={"enabled": True, "watch_dir": str(watch_dir)},
        )
        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            scan_res = scan_watch_folder(db, user.household_id)
            assert scan_res["new_items"] == 1
