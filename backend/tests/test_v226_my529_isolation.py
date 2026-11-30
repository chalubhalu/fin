"""v2.26.6 tests: my529 custodian precedence, 401(k) isolation, re-link cleanup & self-healing Portfolio/NW guards."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import Holding, Security, User
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.analytics.net_worth import compute_realtime_net_worth
from app.services.analytics.portfolio import compute_portfolio
from app.services.finance_audit_service import run_first_principles_audit
from app.services.rag_service import link_document_account
from app.services.statement_scanner import detect_institution
from tests.conftest import init_and_get_csrf


def _build_minimal_pdf(lines: list[str]) -> bytes:
    """Build a valid single-page PDF with Helvetica text lines readable by pdfplumber."""
    text_ops = ["BT", "/F1 10 Tf", "50 750 Td", "14 TL"]
    for idx, line in enumerate(lines):
        escaped = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        if idx == 0:
            text_ops.append(f"({escaped}) Tj")
        else:
            text_ops.append(f"T* ({escaped}) Tj")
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


def test_detect_institution_prefers_my529_and_healthequity_over_vanguard() -> None:
    """my529 and HealthEquity statements listing underlying Vanguard funds detect my529 / healthequity, not vanguard."""
    txt_529 = "Vanguard Institutional Index\nmy529 Utah Educational Savings Plan\nEnding Balance: $25,000.00"
    assert detect_institution(txt_529) == "my529"

    txt_hsa = "Vanguard Total Stock Market\nHealthEquity HSA Investment Report\nBalance: $10,000.00"
    assert detect_institution(txt_hsa) == "healthequity"


def test_my529_statement_routes_only_to_529_never_vanguard_401k(tmp_path: Path) -> None:
    """Uploading a my529 statement when both Vanguard 401(k) and my529 exist routes ONLY to my529."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "investment",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        my529_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 College Savings",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        pdf_bytes = _build_minimal_pdf(
            [
                "Vanguard 500 Index Underlying Fund",
                "my529 Utah Educational Savings Plan",
                "Enrollment Date 2040",
                "Period Ending: 2026-09-30",
                "Ending Account Value: $22,000.00",
            ]
        )
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("vanguard_my529_q3.pdf", pdf_bytes, "application/pdf")},
            data={
                "category": "portfolio_statements",
                "title": "my529 Q3 Statement",
                "document_date": "2026-09-30",
            },
        )
        assert up.status_code in (200, 201), up.text
        assert up.json()["structured_summary"]["account_id"] == my529_id

        with Session(app.state.vault_runtime.engine) as db:
            k401_h = list(db.scalars(select(Holding).where(Holding.account_id == k401_id)))
            my529_h = list(db.scalars(select(Holding).where(Holding.account_id == my529_id)))
            assert len(k401_h) == 0
            assert len(my529_h) == 1


def test_self_healing_portfolio_nw_guard_and_relink_cleanup(tmp_path: Path) -> None:
    """Pre-existing misplaced MY529-* holdings on a 401(k) are excluded from Portfolio/NW, flagged by audit, and purged on re-link."""
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        k401_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Vanguard 401(k)",
                "account_class": "investment",
                "account_subtype": "401k",
                "is_liability": False,
                "current_balance_minor": 10_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        my529_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "my529",
                "name": "my529 Plan",
                "account_class": "investment",
                "account_subtype": "529",
                "is_liability": False,
                "current_balance_minor": 2_200_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Upload document and initially link it to 401k (simulating legacy misrouting)
        pdf_bytes = _build_minimal_pdf(
            [
                "my529 Utah Educational Savings Plan",
                "Enrollment Date 2040",
                "Period Ending: 2026-09-30",
                "Ending Account Value: $22,000.00",
            ]
        )
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("my529_q3.pdf", pdf_bytes, "application/pdf")},
            data={"category": "portfolio_statements", "title": "my529 Q3", "document_date": "2026-09-30"},
        )
        assert up.status_code in (200, 201), up.text
        doc_id = up.json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            import json
            from app.db.models import VaultDocument

            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            vctx = ViewerContext(user_id=user.id, household_id=user.household_id, session_id="s1")

            # Add real VTI holding ($100k) on k401_id + inject misplaced MY529-ED2040 ($22k) on k401_id
            vti_sec = Security(symbol="VTI", name="Vanguard Total Stock Market ETF", asset_class="us_equity")
            db.add(vti_sec)
            db.flush()
            db.add(
                Holding(
                    account_id=k401_id,
                    security_id=vti_sec.id,
                    quantity_decimal="400",
                    unit_price_decimal="250.00",
                    market_value_minor=10_000_000,
                    quote_source="manual",
                )
            )
            sec = db.scalar(select(Security).where(Security.symbol == "MY529-ED2040"))
            assert sec is not None
            db.add(
                Holding(
                    account_id=k401_id,
                    security_id=sec.id,
                    quantity_decimal="1",
                    unit_price_decimal="22000.00",
                    market_value_minor=2_200_000,
                    quote_source="statement",
                )
            )
            doc_row = db.get(VaultDocument, doc_id)
            assert doc_row is not None
            summ_j = json.loads(doc_row.structured_summary_json or "{}")
            summ_j["linked_account_id"] = k401_id
            doc_row.structured_summary_json = json.dumps(summ_j)
            db.commit()

            # Read-only self-healing guards exclude misplaced MY529-ED2040 from k401_id in Portfolio & Realtime NW
            port_sum, port_holdings = compute_portfolio(db, vctx, "household")
            assert port_sum["total_value_minor"] == 12_200_000
            k401_port_syms = [h["symbol"] for h in port_holdings if h["account_id"] == k401_id]
            assert k401_port_syms == ["VTI"]
            my529_port_syms = [h["symbol"] for h in port_holdings if h["account_id"] == my529_id]
            assert my529_port_syms == ["MY529-ED2040"]
            rt = compute_realtime_net_worth(db, vctx, "household")
            assert rt["net_worth_minor"] == 12_200_000

            # Finance audit flags the misplaced holding in DB
            audit_before = run_first_principles_audit(db, vctx, scope="household")
            chk_before = next(c for c in audit_before["checks"] if c["id"] == "portfolio_no_misplaced_529_holdings")
            assert chk_before["status"] == "fail"

            # Re-link to my529_id cleans up stale MY529-* statement holdings from k401_id
            link_document_account(db, vctx, doc_id, account_id=my529_id)
            db.commit()

            k401_remaining = db.execute(
                select(Holding, Security).join(Security, Holding.security_id == Security.id).where(Holding.account_id == k401_id)
            ).all()
            assert [s.symbol for _h, s in k401_remaining] == ["VTI"]

            audit_after = run_first_principles_audit(db, vctx, scope="household")
            chk_after = next(c for c in audit_after["checks"] if c["id"] == "portfolio_no_misplaced_529_holdings")
            assert chk_after["status"] == "pass"


def test_classify_portfolio_account_type_fallback_returns_taxable_brokerage() -> None:
    """Fallback branch of _classify_portfolio_account_type must always return a valid string."""
    from types import SimpleNamespace

    from app.services.analytics.shared import _classify_portfolio_account_type

    generic = SimpleNamespace(
        account_class="other",
        account_subtype="other",
        name="Unlabeled Custodial",
        institution_id="",
        custom_institution_name="",
        is_liability=False,
    )
    assert _classify_portfolio_account_type(generic) == "taxable_brokerage"
