"""v1.6.2 tests: 1-Click Account Inference, Creation & Sibling Statement Auto-Linking."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_v162_create_and_link_account_with_sibling_sync(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v162_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Upload 2 sibling statements for card ending in 9876 with no matching account yet
        stmt_nov = b"Chase Sapphire Statement\n2026-11-05 BLUE BOTTLE COFFEE -14.50\nEnding Balance: $1,250.00\n"
        stmt_oct = b"Chase Sapphire Statement\n2026-10-12 TRADER JOES -92.00\nEnding Balance: $980.00\n"

        up1 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "document_date": "2026-11-07"},
            files={"file": ("20261107-statements-9876-.txt", stmt_nov, "text/plain")},
        )
        assert up1.status_code == 201, up1.text
        d1 = up1.json()
        assert len(d1["pending_clarifications"]) == 1
        suggested = d1["structured_summary"]["suggested_account"]
        assert suggested["mask_last4"] == "9876"
        assert suggested["account_class"] == "credit"
        assert suggested["institution_id"] == "chase"

        up2 = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"category": "bank_credit_statements", "document_date": "2026-10-07"},
            files={"file": ("20261007-statements-9876-.txt", stmt_oct, "text/plain")},
        )
        assert up2.status_code == 201

        # 2. 1-click create-and-link-account on d1 creates account AND syncs both d1 and sibling d2
        res = c.post(
            f"/api/v1/documents/{d1['id']}/create-and-link-account",
            headers={"X-CSRF-Token": csrf},
            json={},
        )
        assert res.status_code == 200, res.text
        body = res.json()
        acc = body["account"]
        assert acc["mask_last4"] == "9876"
        assert acc["account_class"] == "credit"
        assert acc["institution_id"] == "chase"
        assert body["reanalyze"]["scanned"] == 2
        assert body["reanalyze"]["updated"] == 2
        assert all(r["pending_clarifications"] == [] for r in body["reanalyze"]["results"])

        txs = c.get(f"/api/v1/transactions?account_id={acc['id']}").json()["items"]
        descs = {t["description_raw"] for t in txs}
        assert "BLUE BOTTLE COFFEE" in descs
        assert "TRADER JOES" in descs
