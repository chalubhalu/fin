"""v3.0.0 tests: Encrypted Vault Backup/Sync Folder & Native macOS Desktop Launcher (SEC-01 synthetic)."""

from __future__ import annotations

import io
import json
import stat
import tarfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.desktop import build_desktop_launch_config
from app.main import create_app
from tests.conftest import init_and_get_csrf


def test_encrypted_sync_backup_permissions_verify_and_tamper_detection(tmp_path: Path) -> None:
    """Create .finbackup tar.gz with 0600 perms, ciphertext header, SHA-256 verify, and tamper detection."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    sync_dir = tmp_path / "icloud_sync_folder"

    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        # Configure custom sync folder
        set_res = c.put(
            "/api/v1/system/backups/settings",
            headers={"X-CSRF-Token": csrf},
            json={"backup_dir": str(sync_dir)},
        )
        assert set_res.status_code == 200, set_res.text
        assert Path(set_res.json()["backup_dir"]).resolve() == sync_dir.resolve()
        assert stat.S_IMODE(sync_dir.stat().st_mode) == 0o700

        # Create backup
        cre_res = c.post("/api/v1/system/backups", headers={"X-CSRF-Token": csrf})
        assert cre_res.status_code == 201, cre_res.text
        b_info = cre_res.json()
        b_path = Path(b_info["path"])
        assert b_path.is_file()
        assert b_path.name.endswith(".finbackup")
        assert stat.S_IMODE(b_path.stat().st_mode) == 0o600

        # Inspect archive contents: ciphertext DB (NOT SQLite format 3), wrapped key envelope only, valid manifest
        with tarfile.open(b_path, "r:gz") as tf:
            names = set(tf.getnames())
            assert {"manifest.json", "vault.sqlcipher", "vault.key.json"}.issubset(names)
            db_bytes = tf.extractfile("vault.sqlcipher").read()  # type: ignore[union-attr]
            assert not db_bytes.startswith(b"SQLite format 3")
            key_json = json.loads(tf.extractfile("vault.key.json").read().decode("utf-8"))  # type: ignore[union-attr]
            assert "dek" not in key_json and "passphrase" not in key_json

        # List backups
        lst_res = c.get("/api/v1/system/backups")
        assert lst_res.status_code == 200
        assert len(lst_res.json()["backups"]) == 1

        # Verify integrity passes
        ver_res = c.post(
            "/api/v1/system/backups/verify",
            headers={"X-CSRF-Token": csrf},
            json={"path": str(b_path)},
        )
        assert ver_res.status_code == 200, ver_res.text
        vdata = ver_res.json()
        assert vdata["valid"] is True
        assert vdata["encrypted_header_verified"] is True
        assert vdata["db_sha256"] == b_info["db_sha256"]

        # Tamper with vault.sqlcipher inside archive -> verification MUST fail (422)
        tampered_path = sync_dir / "tampered.finbackup"
        with tarfile.open(b_path, "r:gz") as src_tf, tarfile.open(tampered_path, "w:gz") as dst_tf:
            for m in src_tf.getmembers():
                payload = src_tf.extractfile(m).read()  # type: ignore[union-attr]
                if m.name == "vault.sqlcipher":
                    payload = b"TAMPERED" + payload[8:]
                ti = tarfile.TarInfo(name=m.name)
                ti.size = len(payload)
                dst_tf.addfile(ti, io.BytesIO(payload))

        tamper_res = c.post(
            "/api/v1/system/backups/verify",
            headers={"X-CSRF-Token": csrf},
            json={"path": str(tampered_path)},
        )
        assert tamper_res.status_code in (400, 422)


def test_desktop_launch_config() -> None:
    """build_desktop_launch_config returns deterministic 127.0.0.1 launch parameters."""
    cfg = build_desktop_launch_config(host="127.0.0.1", port=8420)
    assert cfg["host"] == "127.0.0.1"
    assert cfg["port"] == 8420
    assert cfg["url"] == "http://127.0.0.1:8420"
    assert cfg["title"] == "Fin - Personal Wealth"
    assert cfg["frontend_dist_dir"].endswith("frontend/dist")
