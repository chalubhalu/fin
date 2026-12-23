"""Tests for v3.21.0 Track A: Monte Carlo P90 Strategies, Smart Classifier, XLSX Banner Collapse & Vault Folders.

100% synthetic data per SEC-01.
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User, VaultDocument
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.finance_invariants import validate_monte_carlo_invariants
from app.services.ingestion.extractors import infer_account_from_document
from app.services.projection_service import compute_monte_carlo_forecast
from app.services.rag_documents import _document_dto, classify_document_category
from app.services.statement_scanner import detect_institution
from app.services.xlsx_parser import extract_xlsx_structured_sheets
from tests.conftest import init_and_get_csrf


def _build_merged_banner_xlsx() -> bytes:
    """Build a minimal valid .xlsx with a merged 4-col banner row, repeated banner row, header row, and float-noise data row."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "[Content_Types].xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>",
        )
        zf.writestr(
            "xl/workbook.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Transactions" sheetId="1" r:id="rId1"/></sheets>'
            "</workbook>",
        )
        zf.writestr(
            "xl/_rels/workbook.xml.rels",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            "</Relationships>",
        )
        sheet_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<sheetData>"
            '<row r="1">'
            '<c r="A1" t="inlineStr"><is><t>Synthetic Brokerage Activity Report</t></is></c>'
            "</row>"
            '<row r="2">'
            '<c r="A2" t="inlineStr"><is><t>01/01/2026 - 03/31/2026</t></is></c>'
            '<c r="B2" t="inlineStr"><is><t>01/01/2026 - 03/31/2026</t></is></c>'
            '<c r="C2" t="inlineStr"><is><t>01/01/2026 - 03/31/2026</t></is></c>'
            '<c r="D2" t="inlineStr"><is><t>01/01/2026 - 03/31/2026</t></is></c>'
            "</row>"
            '<row r="3">'
            '<c r="A3" t="inlineStr"><is><t>Date</t></is></c>'
            '<c r="B3" t="inlineStr"><is><t>Fund</t></is></c>'
            '<c r="C3" t="inlineStr"><is><t>Category</t></is></c>'
            '<c r="D3" t="inlineStr"><is><t>Description</t></is></c>'
            "</row>"
            '<row r="4">'
            '<c r="A4" t="inlineStr"><is><t>2026-01-15</t></is></c>'
            '<c r="B4" t="inlineStr"><is><t>VTI</t></is></c>'
            '<c r="C4" t="inlineStr"><is><t>Dividend</t></is></c>'
            '<c r="D4"><v>123.45000000000002</v></c>'
            "</row>"
            "</sheetData>"
            '<mergeCells count="1"><mergeCell ref="A1:D1"/></mergeCells>'
            "</worksheet>"
        )
        zf.writestr("xl/worksheets/sheet1.xml", sheet_xml)
    return buf.getvalue()


def test_monte_carlo_p90_strategies_spread_drip_and_invariants(tmp_path: Path) -> None:
    """Monte Carlo returns p90_spread_minor + personalized p90_strategies reacting to DRIP and passes invariants."""
    app = create_app(Settings(data_dir=tmp_path / "vault_mc", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "vanguard",
                "name": "Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 25_000_000,
                "visibility": "household",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-mc")

            mc_on = compute_monte_carlo_forecast(db, ctx, "household", years=15, reinvest_dividends=True)
            assert mc_on["p90_spread_minor"] == max(0, mc_on["final_p90_minor"] - mc_on["final_p50_minor"])
            assert 1 <= len(mc_on["p90_strategies"]) <= 4
            assert validate_monte_carlo_invariants(mc_on) == []

            mc_off = compute_monte_carlo_forecast(db, ctx, "household", years=15, reinvest_dividends=False)
            assert any(s["id"] == "enable-drip" for s in mc_off["p90_strategies"])
            assert validate_monte_carlo_invariants(mc_off) == []

    # Invariant catches bad p90_spread_minor and accepts omitted legacy target/probability
    minimal_ok = {
        "final_p10_minor": 100,
        "final_p50_minor": 200,
        "final_p90_minor": 350,
        "p90_spread_minor": 150,
        "p90_strategies": [
            {
                "id": "s1",
                "title": "Test",
                "category": "compounding",
                "impact_label": "+1%",
                "rationale": "Synthetic rationale",
                "advisor_prompt": "Ask advisor",
            }
        ],
        "bands": [],
    }
    assert validate_monte_carlo_invariants(minimal_ok) == []

    bad_spread = {**minimal_ok, "p90_spread_minor": 999}
    assert "MC_P90_SPREAD_MISMATCH" in {v["code"] for v in validate_monte_carlo_invariants(bad_spread)}

    empty_strats = {**minimal_ok, "p90_strategies": []}
    assert "MC_P90_STRATEGIES_EMPTY" in {v["code"] for v in validate_monte_carlo_invariants(empty_strats)}


def test_smart_classifier_legal_docs_and_linked_account_warning_suppression(tmp_path: Path) -> None:
    """Legal 'Nomination of Guardian' with 'legally/personally/irrevocable' -> 'other', no Ally, no stale warning."""
    legal_text = (
        "NOMINATION OF GUARDIAN AND IRREVOCABLE TRUST DIRECTIVE\n"
        "We legally and personally nominate our trusted family member as guardian.\n"
        "This estate plan document is executed pursuant to California Probate Code."
    )
    assert classify_document_category("Nomination_of_Guardian.pdf", legal_text) == "other"
    assert detect_institution(legal_text) is None
    inferred = infer_account_from_document("Nomination_of_Guardian.pdf", legal_text, "portfolio_statements")
    assert inferred["institution_id"] == "custom"
    assert inferred["account_type"] == "brokerage"  # 'irrevocable' must NOT trigger 'ira'!

    app = create_app(Settings(data_dir=tmp_path / "vault_cls", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        acc_id = c.post(
            "/api/v1/accounts/manual",
            headers={"X-CSRF-Token": csrf},
            json={
                "institution_id": "fidelity",
                "name": "Fidelity Brokerage",
                "account_class": "investment",
                "account_subtype": "brokerage",
                "is_liability": False,
                "current_balance_minor": 5_000_000,
                "visibility": "household",
            },
        ).json()["id"]

        # Upload legal text doc with category='other' -> zero 'Could not match' clarifications
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("Nomination_of_Guardian.txt", legal_text.encode("utf-8"), "text/plain")},
            data={"category": "other"},
        )
        assert up.status_code == 201, up.text
        assert up.json()["pending_clarifications"] == []

        # Linked document suppresses stale 'Could not match' in _document_dto and reanalyze
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="linked-stmt",
                version_number=1,
                category="portfolio_statements",
                title="Linked Stmt",
                document_date="2026-03-01",
                filename="linked_stmt.txt",
                file_ext=".txt",
                sha256="a" * 64,
                byte_size=40,
                visibility="household",
                structured_summary_json=json.dumps(
                    {
                        "linked_account_id": acc_id,
                        "_pipeline": {
                            "routed_targets": ["rag"],
                            "pending_clarifications": ["Could not match 'linked_stmt.txt' to an investment account."],
                        },
                    }
                ),
                raw_text_char_count=40,
                raw_content=b"Synthetic portfolio statement text",
            )
            db.add(doc)
            db.commit()
            dto = _document_dto(doc, [], {alex.id: alex.display_name})
            assert all("could not match" not in cl.lower() for cl in dto["pending_clarifications"])

            re_res = c.post(f"/api/v1/documents/{doc.id}/reanalyze", headers={"X-CSRF-Token": csrf})
            assert re_res.status_code == 200, re_res.text
            re_clars = re_res.json()["results"][0]["pending_clarifications"]
            assert all("could not match" not in cl.lower() for cl in re_clars)


def test_xlsx_merged_banner_collapse_and_preview_rows(tmp_path: Path) -> None:
    """Merged/repeated XLSX banner rows collapse into banners/preview_banner and preview_rows[0] is the true header."""
    xlsx_bytes = _build_merged_banner_xlsx()
    structured = extract_xlsx_structured_sheets(xlsx_bytes)
    assert len(structured) == 1
    sheet = structured[0]
    assert sheet["banners"] == ["Synthetic Brokerage Activity Report", "01/01/2026 - 03/31/2026"]
    assert sheet["rows"][0] == ["Date", "Fund", "Category", "Description"]
    assert sheet["rows"][1] == ["2026-01-15", "VTI", "Dividend", "123.45"]

    app = create_app(Settings(data_dir=tmp_path / "vault_xlsx", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("activity.xlsx", xlsx_bytes, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")},
            data={"category": "other"},
        )
        assert up.status_code == 201, up.text
        doc_dto = up.json()
        assert doc_dto["preview_banner"] == "Synthetic Brokerage Activity Report — 01/01/2026 - 03/31/2026"
        assert doc_dto["preview_rows"][0] == ["Date", "Fund", "Category", "Description"]
        assert doc_dto["preview_rows"][1][3] == "123.45"

        prev = c.get(f"/api/v1/documents/{doc_dto['id']}/preview")
        assert prev.status_code == 200, prev.text
        sheets = prev.json()["sheets"]
        assert sheets[0]["banners"] == ["Synthetic Brokerage Activity Report", "01/01/2026 - 03/31/2026"]
        assert sheets[0]["rows"][0] == ["Date", "Fund", "Category", "Description"]


def test_vault_folders_crud_nesting_moves_cycles_delete_reparent_and_scoping(tmp_path: Path) -> None:
    """Full VaultFolder CRUD: nested folders, upload/move, root move, 422 cycle rejection, safe re-parent on delete."""
    app = create_app(Settings(data_dir=tmp_path / "vault_folders", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        csrf = init_and_get_csrf(c, email="alex@example.com")

        # 1. Create parent & child folder
        f_parent = c.post(
            "/api/v1/documents/folders",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Tax Returns", "color": "#10b981", "visibility": "household"},
        )
        assert f_parent.status_code == 201, f_parent.text
        parent_id = f_parent.json()["id"]

        f_child = c.post(
            "/api/v1/documents/folders",
            headers={"X-CSRF-Token": csrf},
            json={"name": "2025 Returns", "parent_id": parent_id, "visibility": "household"},
        )
        assert f_child.status_code == 201, f_child.text
        child_id = f_child.json()["id"]

        # 2. Cycle prevention: moving parent into its own child -> 422
        cyc = c.patch(
            f"/api/v1/documents/folders/{parent_id}",
            headers={"X-CSRF-Token": csrf},
            json={"parent_id": child_id},
        )
        assert cyc.status_code == 422

        # 3. Upload document directly into child folder
        up = c.post(
            "/api/v1/documents/upload",
            headers={"X-CSRF-Token": csrf},
            files={"file": ("notes.txt", b"Synthetic tax notes for folder test", "text/plain")},
            data={"category": "other", "folder_id": child_id},
        )
        assert up.status_code == 201, up.text
        doc_id = up.json()["id"]
        assert up.json()["folder_id"] == child_id

        # 4. List folders checks doc_count & subfolder_count
        flist = c.get("/api/v1/documents/folders?scope=household").json()["folders"]
        fmap = {f["id"]: f for f in flist}
        assert fmap[parent_id]["subfolder_count"] == 1
        assert fmap[child_id]["doc_count"] == 1

        # 5. Filter GET /documents by folder_id
        in_child = c.get(f"/api/v1/documents?folder_id={child_id}").json()["documents"]
        assert [d["id"] for d in in_child] == [doc_id]
        in_root = c.get("/api/v1/documents?folder_id=root").json()["documents"]
        assert in_root == []

        # 6. Move doc back to root via PATCH folder_id=null; omitted leaves unchanged
        mv_root = c.patch(
            f"/api/v1/documents/{doc_id}",
            headers={"X-CSRF-Token": csrf},
            json={"folder_id": None},
        )
        assert mv_root.status_code == 200
        assert mv_root.json()["folder_id"] is None

        mv_back = c.patch(
            f"/api/v1/documents/{doc_id}",
            headers={"X-CSRF-Token": csrf},
            json={"folder_id": child_id},
        )
        assert mv_back.json()["folder_id"] == child_id

        # 7. Delete child folder -> safely re-parents doc to parent_id (NEVER deletes doc!)
        del_res = c.delete(f"/api/v1/documents/folders/{child_id}", headers={"X-CSRF-Token": csrf})
        assert del_res.status_code == 200
        assert del_res.json()["reparented_docs"] == 1

        in_parent = c.get(f"/api/v1/documents?folder_id={parent_id}").json()["documents"]
        assert [d["id"] for d in in_parent] == [doc_id]

        # 8. Private folder scoping: partner scope does NOT see private folder
        f_priv = c.post(
            "/api/v1/documents/folders",
            headers={"X-CSRF-Token": csrf},
            json={"name": "Private Docs", "visibility": "private"},
        )
        assert f_priv.status_code == 201
        partner_folders = c.get("/api/v1/documents/folders?scope=partner").json()["folders"]
        assert all(f["id"] != f_priv.json()["id"] for f in partner_folders)


def test_legacy_estate_legal_doc_self_heals_on_list_and_clears_alerts(tmp_path: Path) -> None:
    """Legacy pre-v3.21.0 'Nomination of Guardian' row misclassified as portfolio_statements self-heals to 'other'."""
    from app.services.pending_actions_service import get_pending_actions
    from app.services.vault_intelligence import compute_vault_insights

    app = create_app(Settings(data_dir=tmp_path / "vault_heal", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        init_and_get_csrf(c, email="alex@example.com")
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-heal")

            legacy_doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="nomination-of-guardian",
                version_number=1,
                category="portfolio_statements",
                title="Nomination of Guardian (Family)",
                document_date="2026-01-10",
                filename="Nomination_of_Guardian.pdf",
                file_ext=".pdf",
                sha256="b" * 64,
                byte_size=500,
                visibility="household",
                structured_summary_json=json.dumps(
                    {
                        "suggested_account": {"name": "Ally Retirement"},
                        "_pipeline": {
                            "routed_targets": ["rag"],
                            "pending_clarifications": [
                                "Could not match 'Nomination_of_Guardian.pdf' to an investment account."
                            ],
                        },
                    }
                ),
                raw_text_char_count=300,
            )
            db.add(legacy_doc)
            db.commit()

            # Even BEFORE list_documents runs, pending_actions and vault_intelligence suppress alerts for Estate/Legal docs
            pa_before = get_pending_actions(db, ctx, scope="household")
            assert not any(a.get("document_id") == legacy_doc.id for a in pa_before.get("actions") or [])
            vi_before = compute_vault_insights(db, ctx, scope="household")
            assert not any(i.get("id") == "vault-unrouted-statements" for i in vi_before.get("insights") or [])

        # Calling GET /api/v1/documents self-heals the DB row to category='other' and clears stale clarification
        res = c.get("/api/v1/documents?scope=household")
        assert res.status_code == 200
        docs = res.json()["documents"]
        assert len(docs) == 1
        assert docs[0]["category"] == "other"
        assert docs[0]["pending_clarifications"] == []

        with Session(app.state.vault_runtime.engine) as db:
            healed = db.scalar(select(VaultDocument).where(VaultDocument.series_key == "nomination-of-guardian"))
            assert healed is not None
            assert healed.category == "other"
