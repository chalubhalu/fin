"""v2.23.0 tests: Hardened .xlsx upload support across Documents, Watch Folder, Imports, and Portfolio."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services.xlsx_parser import extract_xlsx_text, xlsx_to_csv_bytes
from tests.conftest import init_and_get_csrf


def _build_synthetic_xlsx(*, inject_xxe: bool = False, day_offset: int = 0) -> bytes:
    """Build a valid minimal .xlsx archive in memory with sharedStrings, date styles, and synthetic bank rows."""
    shared_strings = [
        "Date",
        "Description",
        "Amount",
        "SYNTHETIC PAYROLL",
        "WHOLE FOODS MARKET",
    ]
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="5" uniqueCount="5">'
        + "".join(f"<si><t>{s}</t></si>" for s in shared_strings)
        + "</sst>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cellXfs count="2">'
        '<xf numFmtId="0"/>'
        '<xf numFmtId="14"/>'
        "</cellXfs>"
        "</styleSheet>"
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Transactions" sheetId="1" r:id="rId1"/></sheets>'
        "</workbook>"
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    # 46342 days since 1899-12-30 = 2026-11-16; 46343 = 2026-11-17
    doctype = '<!DOCTYPE foo [<!ENTITY xxe SYSTEM "file:///etc/passwd">]>' if inject_xxe else ""
    sheet1_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f"{doctype}"
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        "<sheetData>"
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
        f'<row r="2"><c r="A2" s="1"><v>{46342 + day_offset}</v></c><c r="B2" t="s"><v>3</v></c><c r="C2"><v>5000.00</v></c></row>'
        f'<row r="3"><c r="A3" s="1"><v>{46343 + day_offset}</v></c><c r="B3" t="s"><v>4</v></c><c r="C3"><v>-125.50</v></c></row>'
        "</sheetData>"
        "</worksheet>"
    )

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet1_xml)
    return buf.getvalue()


def test_xlsx_parser_extracts_serial_dates_and_csv_bytes() -> None:
    xlsx_bytes = _build_synthetic_xlsx()
    text = extract_xlsx_text(xlsx_bytes)
    assert "Sheet: Transactions" in text
    assert "2026-11-16,SYNTHETIC PAYROLL,5000.00" in text
    assert "2026-11-17,WHOLE FOODS MARKET,-125.50" in text

    csv_bytes = xlsx_to_csv_bytes(xlsx_bytes)
    csv_str = csv_bytes.decode("utf-8")
    assert "Date,Description,Amount" in csv_str
    assert "2026-11-16,SYNTHETIC PAYROLL,5000.00" in csv_str


def test_xlsx_rejects_xxe_and_bad_magic_bytes(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        bad_magic = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"title": "Bad Magic", "category": "bank_credit_statements", "visibility": "household"},
            files={"file": ("bad.xlsx", b"NOT_A_ZIP_FILE", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert bad_magic.status_code == 422

        xxe_xlsx = _build_synthetic_xlsx(inject_xxe=True)
        xxe_res = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"title": "XXE XLSX", "category": "bank_credit_statements", "visibility": "household"},
            files={"file": ("xxe.xlsx", xxe_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert xxe_res.status_code == 422


def test_xlsx_document_upload_import_and_watch_folder_scan(tmp_path: Path) -> None:
    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "bofa",
                "name": "Primary Checking",
                "account_class": "depository",
                "account_subtype": "checking",
                "is_liability": False,
                "current_balance_minor": 1_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        xlsx_bytes = _build_synthetic_xlsx()

        # 1. Document upload + content MIME check
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={"title": "Nov Checking XLSX", "category": "bank_credit_statements", "visibility": "household"},
            files={"file": ("nov_checking.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert up.status_code in (200, 201), up.text
        doc = up.json()
        assert doc["file_ext"] == ".xlsx"
        assert doc["raw_text_char_count"] > 0

        content_res = c.get(f"/api/v1/documents/{doc['id']}/content")
        assert content_res.status_code == 200
        assert "spreadsheetml.sheet" in content_res.headers["content-type"]

        # 2. Guided Import preview & commit with .xlsx
        import_xlsx = _build_synthetic_xlsx(day_offset=10)
        prev = c.post(
            "/api/v1/imports/preview",
            headers={"X-CSRF-Token": csrf},
            data={"account_id": acc_id, "preset_id": "generic_csv"},
            files={"file": ("import_nov.xlsx", import_xlsx, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
        )
        assert prev.status_code == 200, prev.text
        prev_data = prev.json()
        assert len(prev_data["sample_rows"]) == 2
        assert prev_data["new_count"] == 2
        comm = c.post(
            "/api/v1/imports/commit",
            headers={"X-CSRF-Token": csrf},
            json={"preview_token": prev_data["preview_token"]},
        )
        assert comm.status_code == 201, comm.text
        assert comm.json()["inserted_count"] == 2

        # 3. Watch Folder scan discovers .xlsx
        watch_dir = tmp_path / "watch"
        watch_dir.mkdir(parents=True, exist_ok=True)
        (watch_dir / "watch_nov.xlsx").write_bytes(_build_synthetic_xlsx(day_offset=20))

        cfg_res = c.put(
            "/api/v1/inbox/config",
            headers={"X-CSRF-Token": csrf},
            json={"watch_dir": str(watch_dir), "enabled": True},
        )
        assert cfg_res.status_code == 200, cfg_res.text

        scan_res = c.post("/api/v1/inbox/scan", headers={"X-CSRF-Token": csrf})
        assert scan_res.status_code == 200, scan_res.text
        assert scan_res.json()["new_items"] >= 1


def _build_healthequity_xlsx() -> bytes:
    """Build a synthetic HealthEquity InvestmentReport_All.xlsx with 2 preamble title rows + holdings table."""
    strings = [
        "HealthEquity HSA Investment Report",
        "As of 2026-11-20",
        "Fund Name",
        "Ticker",
        "Shares",
        "Share Price",
        "Balance",
        "Vanguard Total Stock Market",
        "VTI",
        "Vanguard Total Bond Market",
        "BND",
    ]
    ss_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" count="{len(strings)}" uniqueCount="{len(strings)}">'
        + "".join(f"<si><t>{s}</t></si>" for s in strings)
        + "</sst>"
    )
    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<cellXfs count="1"><xf numFmtId="0"/></cellXfs></styleSheet>'
    )
    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Investments" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    rels_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>1</v></c></row>'
        '<row r="3">'
        '<c r="A3" t="s"><v>2</v></c><c r="B3" t="s"><v>3</v></c><c r="C3" t="s"><v>4</v></c>'
        '<c r="D3" t="s"><v>5</v></c><c r="E3" t="s"><v>6</v></c>'
        "</row>"
        '<row r="4">'
        '<c r="A4" t="s"><v>7</v></c><c r="B4" t="s"><v>8</v></c>'
        '<c r="C4"><v>25</v></c><c r="D4"><v>280.00</v></c><c r="E4"><v>7000.00</v></c>'
        "</row>"
        '<row r="5">'
        '<c r="A5" t="s"><v>9</v></c><c r="B5" t="s"><v>10</v></c>'
        '<c r="C5"><v>40</v></c><c r="D5"><v>75.00</v></c><c r="E5"><v>3000.00</v></c>'
        "</row>"
        "</sheetData></worksheet>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("xl/sharedStrings.xml", ss_xml)
        zf.writestr("xl/styles.xml", styles_xml)
        zf.writestr("xl/workbook.xml", workbook_xml)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_xml)
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def test_healthequity_xlsx_hsa_portfolio_holdings_and_explicit_link(tmp_path: Path) -> None:
    """HealthEquity InvestmentReport_All.xlsx with 2 preamble rows links to depository/hsa account and upserts Holdings."""
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.db.models import Account, Holding, Security

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "depository",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 0,
                "visibility": "household",
            },
        ).json()["id"]

        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            data={
                "category": "portfolio_statements",
                "title": "HealthEquity HSA Q4",
                "document_date": "2026-11-20",
            },
            files={
                "file": (
                    "InvestmentReport_All.xlsx",
                    _build_healthequity_xlsx(),
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                )
            },
        )
        assert up.status_code in (200, 201), up.text
        body = up.json()
        assert body["pending_clarifications"] == []
        assert "portfolio" in body["routed_targets"]

        with Session(app.state.vault_runtime.engine) as db:
            rows = db.execute(
                select(Holding, Security)
                .join(Security, Holding.security_id == Security.id)
                .where(Holding.account_id == hsa_id)
            ).all()
            by_sym = {s.symbol: h.market_value_minor for h, s in rows}
            assert by_sym == {"VTI": 700_000, "BND": 300_000}

            hsa_acc = db.get(Account, hsa_id)
            assert hsa_acc is not None and hsa_acc.current_balance_minor == 1_000_000


def test_stale_could_not_match_clarification_suppressed_when_linked(tmp_path: Path) -> None:
    """Linked documents with stale 'Could not match' clarifications do not emit clarify-{doc.id} actions."""
    import json
    from sqlalchemy import select
    from sqlalchemy.orm import Session
    from app.db.models import User, VaultDocument

    app = create_app(Settings(data_dir=tmp_path / "vault", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com", passphrase="passphrase123456")

        hsa_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "healthequity",
                "name": "HealthEquity HSA",
                "account_class": "depository",
                "account_subtype": "hsa",
                "is_liability": False,
                "current_balance_minor": 500_000,
                "visibility": "household",
            },
        ).json()["id"]

        with Session(app.state.vault_runtime.engine) as db:
            user = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert user is not None
            doc = VaultDocument(
                household_id=user.household_id,
                owner_user_id=user.id,
                series_key="healthequity-stale-clarify",
                version_number=1,
                category="portfolio_statements",
                title="HealthEquity Report",
                document_date="2026-11-20",
                filename="InvestmentReport_All.xlsx",
                file_ext=".xlsx",
                sha256="a" * 64,
                byte_size=128,
                visibility="household",
                structured_summary_json=json.dumps(
                    {
                        "linked_account_id": hsa_id,
                        "_pipeline": {
                            "routed_targets": ["rag"],
                            "pending_clarifications": [
                                "Could not match 'InvestmentReport_All.xlsx' to an investment account. Link it under Accounts / Portfolio."
                            ],
                        },
                    }
                ),
                raw_text_char_count=100,
            )
            db.add(doc)
            db.commit()
            doc_id = doc.id

        pending_res = c.get("/api/v1/actions/pending?scope=household")
        assert pending_res.status_code == 200, pending_res.text
        pending_ids = [a["id"] for a in pending_res.json().get("actions", [])]
        assert f"clarify-{doc_id}" not in pending_ids

        checklist_res = c.get("/api/v1/checklist?scope=household")
        assert checklist_res.status_code == 200, checklist_res.text
        checklist_ids = [item.get("id") for item in checklist_res.json().get("items", [])]
        assert f"clarify-{doc_id}" not in checklist_ids
