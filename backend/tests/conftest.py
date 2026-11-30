"""Shared pytest fixtures for Fin backend tests."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "fin_vault",
        deployment_mode="local",
        idle_timeout_seconds=900,
    )


@pytest.fixture()
def client(test_settings: Settings) -> TestClient:
    app = create_app(test_settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        yield c


def init_and_get_csrf(client: TestClient, email: str = "alex@example.com", passphrase: str = "correct-horse-battery-staple") -> str:
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Alex & Sam",
            "display_name": "Alex",
            "email": email,
            "passphrase": passphrase,
        },
    )
    assert res.status_code == 201, res.text
    csrf_res = client.get("/api/v1/auth/csrf")
    assert csrf_res.status_code == 200
    return csrf_res.json()["csrf_token"]
