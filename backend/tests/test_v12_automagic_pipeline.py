"""v1.2.0 tests: Automagic Document -> Tax/Cashflow/Portfolio/Transactions Auto-Feed & Pending Actions Validator."""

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


def test_automagic_document_autofeed_and_pending_actions(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "v12_vault", deployment_mode="local")
    app = create_app(settings)
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf_a = init_and_get_csrf(c, email="alex@example.com", passphrase="alex-passphrase-123")

        # Enroll Partner Sam + add 1 dependent so expect_partner_income and expect_childcare fire
        m_res = c.post(
            "/api/v1/household/members",
            headers={"X-CSRF-Token": csrf_a},
            json={"display_name": "Sam", "email": "sam@example.com", "passphrase": "sam-passphrase-456", "role": "partner"},
        )
        sam_id = m_res.json()["member"]["id"]
        c.put(
            "/api/v1/household/demographics",
            headers={"X-CSRF-Token": csrf_a},
            json={"partner_birth_years": {}, "dependents": [{"name": "Leo", "birth_year": 2022, "relationship": "child"}]},
        )

        # 1. Create 1 investment account & 1 checking account so statements auto-match
        inv_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 10000000,
                "visibility": "household",
            },
        ).json()
        chk_acc = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf_a},
            json={
                "institution_id": "chase",
                "name": "Chase Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 500000,
                "visibility": "household",
            },
        ).json()

        # 2. Upload paystub PDF to /api/v1/documents/upload -> automagically populates Tax & Cashflow!
        pay_pdf = _build_pdf([
            "Acme Corp Earnings Statement",
            "Pay Date: 2026-06-30",
            "YTD Gross: $120,000.00",
            "Federal Income Tax: $22,000.00",
            "CA State Tax: $9,500.00",
            "401k Pre-Tax: $11,500.00",
        ])
        up_pay = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "paystubs_w2", "title": "Acme Paystub Jun 2026", "document_date": "2026-06-30"},
            files={"file": ("acme-paystub.pdf", pay_pdf, "application/pdf")},
        )
        assert up_pay.status_code == 201, up_pay.text
        up_pay_json = up_pay.json()
        assert set(["tax", "cashflow", "forecast", "rag"]).issubset(set(up_pay_json["routed_targets"]))
        assert up_pay_json["pending_clarifications"] == []

        tax = c.get("/api/v1/tax/estimate?tax_year=2026&scope=household").json()
        assert tax["status"] == "ready"
        assert tax["annualized_gross_minor"] > 0

        cf = c.get("/api/v1/cashflow/model?scope=household").json()
        assert cf["summary"]["monthly_income_minor"] > 0

        # 3. Upload portfolio statement PDF -> automagically updates PortfolioStatement & account balance!
        port_pdf = _build_pdf([
            "Fidelity Brokerage Statement",
            "Beginning Value: $100,000.00",
            "Ending Value: $112,500.00",
            "Net Contributions: $5,000.00",
            "Dividends: $1,200.00",
        ])
        up_port = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "portfolio_statements", "title": "Fidelity Jun 2026", "document_date": "2026-06-30"},
            files={"file": ("fidelity-jun.pdf", port_pdf, "application/pdf")},
        )
        assert up_port.status_code == 201
        assert "portfolio" in up_port.json()["routed_targets"]
        growth = c.get("/api/v1/portfolio/growth-inflows?scope=household").json()
        assert len(growth["statements"]) == 1
        assert growth["statements"][0]["ending_value_minor"] == 11250000

        # 4. Upload bank statement TXT -> automagically ingests transactions!
        bank_txt = b"Chase Checking Statement\n2026-06-15 WHOLE FOODS MARKET -145.50\nEnding Balance: $4,854.50\n"
        up_bank = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "bank_credit_statements", "title": "Chase Jun 2026", "document_date": "2026-06-30"},
            files={"file": ("chase-jun.txt", bank_txt, "text/plain")},
        )
        assert up_bank.status_code == 201
        assert "transactions" in up_bank.json()["routed_targets"]
        txs = c.get(f"/api/v1/transactions?account_id={chk_acc['id']}").json()["items"]
        assert any("WHOLE FOODS" in t["description_raw"] for t in txs)

        # 5. Upload a PRIVATE unparseable paystub -> creates private clarification action (must NOT leak to Sam)
        priv_doc = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf_a},
            data={"category": "paystubs_w2", "title": "Alex Blank Stub", "visibility": "private"},
            files={"file": ("blank.txt", b"no numbers here", "text/plain")},
        )
        assert priv_doc.status_code == 201
        assert len(priv_doc.json()["pending_clarifications"]) == 1
        priv_doc_id = priv_doc.json()["id"]

        # 6. Pending Actions flags housing, living, childcare, partner_income, sporadic + private clarification
        pa_alex = c.get("/api/v1/actions/pending?scope=household").json()["actions"]
        pa_ids = {a["id"] for a in pa_alex}
        assert {
            "expect_housing",
            "expect_living",
            "expect_childcare",
            "expect_partner_income",
            "expect_sporadic",
            f"clarify-{priv_doc_id}",
        }.issubset(pa_ids)

        # Dismiss expect_sporadic -> persists across calls
        dis = c.post("/api/v1/actions/pending/expect_sporadic/dismiss", headers={"X-CSRF-Token": csrf_a})
        assert dis.status_code == 200
        assert dis.json() == {"dismissed": True, "id": "expect_sporadic"}
        pa_alex_2 = c.get("/api/v1/actions/pending?scope=household").json()["actions"]
        assert not any(a["id"] == "expect_sporadic" for a in pa_alex_2)

        # 7. Couple isolation: Sam MUST NOT see Alex's private document clarification
        c.post("/api/v1/vault/lock", headers={"X-CSRF-Token": csrf_a})
        c.post("/api/v1/vault/unlock", json={"user_id": sam_id, "passphrase": "sam-passphrase-456"})
        pa_sam = c.get("/api/v1/actions/pending?scope=household").json()["actions"]
        assert not any(a["id"] == f"clarify-{priv_doc_id}" for a in pa_sam)
