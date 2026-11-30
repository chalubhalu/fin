"""Independent QA tests for v1.2.0: Automagic Document -> Tax/Cashflow/Portfolio Auto-Feed & Pending Actions Validator."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import sys
from fastapi.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"
PASSPHRASE = "qa-correct-horse-battery-staple"
ORIGIN = "http://127.0.0.1:8420"


def _build_pdf(lines: list[str]) -> bytes:
    stream_parts = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for line in lines:
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        stream_parts.append(f"({esc}) Tj T*")
    stream_parts.append("ET")
    stream_bytes = "\n".join(stream_parts).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >>\nstream\n".encode("ascii")
        + stream_bytes
        + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    buf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(buf))
        buf.extend(obj)
    xref_pos = len(buf)
    buf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets[1:]:
        buf.extend(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("ascii"))
    return bytes(buf)


def _init_v120_client(tmp_path: Path) -> tuple[TestClient, str, str]:
    if str(BACKEND_DIR) not in sys.path:
        sys.path.insert(0, str(BACKEND_DIR))
    from app.config import Settings  # type: ignore[import-not-found]
    from app.main import create_app  # type: ignore[import-not-found]

    app = create_app(Settings(data_dir=tmp_path / "qa_v120", deployment_mode="local"))
    client = TestClient(app, base_url=ORIGIN)
    res = client.post(
        "/api/v1/vault/init",
        json={
            "household_name": "Automagic Household",
            "display_name": "Alex",
            "email": "alex@example.com",
            "passphrase": PASSPHRASE,
        },
    )
    assert res.status_code == 201
    uid = res.json()["user"]["id"]
    csrf = client.get("/api/v1/auth/csrf").json()["csrf_token"]
    return client, uid, csrf


def test_v120_automagic_paystub_autofeed_and_pending_actions(tmp_path: Path) -> None:
    """Verify uploading a paystub PDF into Documents auto-feeds Tax & Cashflow, and Pending Actions flags missing expectations."""
    client, uid, csrf = _init_v120_client(tmp_path)
    h = {"X-CSRF-Token": csrf, "Origin": ORIGIN}

    # Add a child dependent so expect_childcare triggers
    assert client.put(
        "/api/v1/household/demographics",
        headers=h,
        json={
            "partner_ages": [{"user_id": uid, "birth_year": 1990}],
            "dependents": [{"name": "Maya", "birth_year": date.today().year - 4, "relationship": "child"}],
        },
    ).status_code == 200

    # Upload paystub PDF to Documents Vault -> must auto-feed Tax + Cashflow + Forecast + RAG
    paystub_pdf = _build_pdf([
        "Google LLC   Earnings Statement",
        "Pay Date: 2026-11-15",
        "Description          Current        YTD",
        "Gross Pay            10,000.00      240,000.00",
        "Federal Withholding   2,000.00       48,000.00",
        "CA State Tax            875.00       21,000.00",
        "Pre-Tax 401k            958.33       23,000.00",
    ])
    up = client.post(
        "/api/v1/documents/upload",
        headers=h,
        files={"file": ("google_paystub_nov.pdf", paystub_pdf, "application/pdf")},
        data={"title": "Google Paystub Nov", "category": "paystubs_w2", "document_date": "2026-11-15"},
    )
    assert up.status_code == 201, up.text
    doc = up.json()
    assert {"rag", "tax", "cashflow", "forecast"}.issubset(set(doc["routed_targets"]))

    # Tax estimate must now reflect the auto-fed paystub
    tax = client.get("/api/v1/tax/estimate?tax_year=2026&scope=household").json()
    assert tax["annualized_gross_minor"] > 0
    assert tax["federal"]["taxes_paid_minor"] > 0

    # Cashflow model must now have an auto-fed W-2 income stream > 0
    cf = client.get("/api/v1/cashflow/model?scope=household").json()
    assert cf["summary"]["monthly_income_minor"] > 0

    # Pending actions must flag missing housing, living, childcare, and sporadic expectations
    pa_res = client.get("/api/v1/actions/pending?scope=household")
    assert pa_res.status_code == 200, pa_res.text
    actions = pa_res.json()["actions"]
    action_ids = {a["id"] for a in actions}
    assert "expect_housing" in action_ids
    assert "expect_living" in action_ids
    assert "expect_childcare" in action_ids

    # Dismissing an action persists cleanly
    assert client.post("/api/v1/actions/pending/expect_childcare/dismiss", headers=h).status_code == 200
    actions_after = client.get("/api/v1/actions/pending?scope=household").json()["actions"]
    assert all(a["id"] != "expect_childcare" for a in actions_after)
