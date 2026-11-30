"""v1.4.0 tests: Auth avatar fields, SQLCipher raw_content preview/content streaming, CSP frame-src, and private isolation."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import init_and_get_csrf


def _build_pdf(lines: list[str]) -> bytes:
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        text_ops.append(f"({esc}) Tj" if idx == 0 else f"T* ({esc}) Tj")
    text_ops.append("ET")
    stream_bytes = "\n".join(text_ops).encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj\n",
        f"4 0 obj << /Length {len(stream_bytes)} >> stream\n".encode("latin-1") + stream_bytes + b"\nendstream endobj\n",
        b"5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
    ]
    pdf = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for obj in objs:
        offsets.append(len(pdf))
        pdf.extend(obj)
    xref_pos = len(pdf)
    pdf.extend(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets:
        pdf.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    pdf.extend(f"trailer << /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1"))
    return bytes(pdf)


def test_v14_avatar_in_auth_me_and_document_preview_content_isolation(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v14_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # 1. Update Alex's avatar and verify /auth/me & /vault/unlock return avatar_data_url & avatar_color
        me0 = c.get("/api/v1/auth/me").json()
        alex_id = me0["user"]["id"]
        sample_avatar = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        p_res = c.patch(
            f"/api/v1/household/members/{alex_id}/profile",
            headers={"X-CSRF-Token": csrf_a},
            json={"avatar_data_url": sample_avatar, "avatar_color": "#2563EB"},
        )
        assert p_res.status_code == 200
        me1 = c.get("/api/v1/auth/me").json()
        assert me1["user"]["avatar_data_url"] == sample_avatar
        assert me1["user"]["avatar_color"] == "#2563EB"
        assert "frame-src 'self'" in c.get("/api/v1/auth/me").headers["content-security-policy"]

        # Enroll Partner Sam
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-passphrase-456", "role": "partner"},
        )
        sam_id = m_res.json()["member"]["id"]

        # 2. Upload household PDF + private TXT
        pdf_bytes = _build_pdf(["Acme Corp Statement", "Balance: $12,345.67"])
        up_pub = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "other", "title": "Shared Memo", "visibility": "household"},
            files={"file": ("shared_memo.pdf", pdf_bytes, "application/pdf")},
        )
        assert up_pub.status_code == 201
        pub_doc = up_pub.json()
        assert pub_doc["has_raw_file"] is True

        up_priv = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "other", "title": "Alex Secret", "visibility": "private"},
            files={"file": ("secret.txt", b"Secret equity memo", "text/plain")},
        )
        assert up_priv.status_code == 201
        priv_id = up_priv.json()["id"]

        # 3. Preview & Content endpoints for household PDF
        prev = c.get(f"/api/v1/documents/{pub_doc['id']}/preview")
        assert prev.status_code == 200
        prev_json = prev.json()
        assert prev_json["has_raw_file"] is True
        assert prev_json["mime_type"] == "application/pdf"
        assert len(prev_json["chunks"]) >= 1

        cnt = c.get(f"/api/v1/documents/{pub_doc['id']}/content")
        assert cnt.status_code == 200
        assert cnt.content == pdf_bytes
        assert cnt.headers["content-type"] == "application/pdf"
        assert "inline" in cnt.headers["content-disposition"]
        assert cnt.headers["cache-control"] == "no-store"
        assert cnt.headers["x-content-type-options"] == "nosniff"

        # 4. Couple isolation: Sam gets 404 on Alex's private document /preview and /content
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        assert c.get(f"/api/v1/documents/{priv_id}/preview").status_code == 404
        assert c.get(f"/api/v1/documents/{priv_id}/content").status_code == 404
        assert c.get(f"/api/v1/documents/{pub_doc['id']}/content").status_code == 200
