"""Tests for v3.20.1 Track A: Multi-Copy Tax Packet Deduplication, v2->v3 Cache Auto-Repair & Filed-Return RSI Invariants (SEC-01)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import User, VaultDocument
from app.db.repository import ViewerContext
from app.main import create_app
from app.services.advisor_chat_service import build_financial_context_snapshot
from app.services.finance_audit_service import run_first_principles_audit
from app.services.finance_invariants import validate_filed_tax_return_invariants
from app.services.rag_preview import ensure_tax_packet_parsed
from app.services.tax_packet_parser import TAX_PACKET_PARSER_VERSION, parse_tax_packet


_SYNTHETIC_MULTI_COPY_PACKET_TEXT = "\f".join(
    [
        # Page 1: Primary Form 1040 (Client Copy)
        (
            "Form 1040 U.S. Individual Income Tax Return 2025\n"
            "1a Total amount from Form(s) W-2, box 1 ....... $220,000.00\n"
            "1z Add lines 1a through 1h (Total wages) ....... $340,000.00\n"
            "11 Adjusted gross income ....................... $350,000.00\n"
            "12 Standard deduction .......................... $30,000.00\n"
            "15 Taxable income .............................. $320,000.00\n"
            "24 Total tax ................................... $63,000.00\n"
            "25a Federal income tax withheld ................ $65,000.00\n"
            "34 Overpaid .................................... $2,000.00\n"
        ),
        # Page 2: Schedule A
        (
            "Schedule A (Form 1040) Itemized Deductions 2025\n"
            "Total itemized deductions ...................... $28,000.00\n"
        ),
        # Page 3: Primary CA Form 540
        (
            "2025 California Resident Income Tax Return CA Form 540\n"
            "17 CA adjusted gross income .................... $350,000.00\n"
            "19 CA taxable income ........................... $339,000.00\n"
            "64 Total tax ................................... $26,000.00\n"
            "71 CA income tax withheld ...................... $25,000.00\n"
            "100 Tax due .................................... $1,000.00\n"
        ),
        # Page 4: Duplicate Form 1040 (Filing Copy — MUST NOT double-count!)
        (
            "Form 1040 U.S. Individual Income Tax Return 2025 (Filing Copy)\n"
            "1z Add lines 1a through 1h (Total wages) ....... $340,000.00\n"
            "11 Adjusted gross income ....................... $350,000.00\n"
            "15 Taxable income .............................. $320,000.00\n"
            "24 Total tax ................................... $63,000.00\n"
            "25a Federal income tax withheld ................ $65,000.00\n"
            "34 Overpaid .................................... $2,000.00\n"
        ),
        # Page 5: Duplicate CA Form 540 (Filing Copy — MUST NOT double-count!)
        (
            "2025 California Resident Income Tax Return CA Form 540 (Filing Copy)\n"
            "17 CA adjusted gross income .................... $350,000.00\n"
            "19 CA taxable income ........................... $339,000.00\n"
            "64 Total tax ................................... $26,000.00\n"
            "71 CA income tax withheld ...................... $25,000.00\n"
            "100 Tax due .................................... $1,000.00\n"
        ),
        # Page 6: W-2 Copy B (Acme Corp)
        (
            "Form W-2 Wage and Tax Statement 2025\n"
            "Employer's name: Acme Corp\n"
            "Box 1 Wages, tips, other comp .................. $220,000.00\n"
            "Box 2 Federal income tax withheld .............. $45,000.00\n"
        ),
        # Page 7: Duplicate W-2 Copy C (Acme Corp — identical copy MUST NOT double-count!)
        (
            "Form W-2 Wage and Tax Statement 2025\n"
            "Employer's name: Acme Corp\n"
            "Box 1 Wages, tips, other comp .................. $220,000.00\n"
            "Box 2 Federal income tax withheld .............. $45,000.00\n"
        ),
    ]
)


def test_multi_copy_cpa_packet_zero_double_counting_and_line_1z_priority() -> None:
    """Duplicate Form 1040, CA Form 540, and identical W-2 copies extract exact single-copy values with 0 warnings."""
    assert TAX_PACKET_PARSER_VERSION == 7
    pkt = parse_tax_packet("2025_cpa_packet.pdf", None, _SYNTHETIC_MULTI_COPY_PACKET_TEXT, document_title="2025 CPA Tax Packet")

    assert pkt["parser_version"] == 7
    assert pkt["tax_year"] == 2025
    act = pkt["actuals"]

    # Line 1z ($340k) prioritized over 1a ($220k), and NEVER 2x ($680k)!
    assert act["fed_wages_minor"] == 34_000_000
    assert act["fed_agi_minor"] == 35_000_000
    assert act["fed_taxable_income_minor"] == 32_000_000
    assert act["fed_total_tax_minor"] == 6_300_000
    assert act["fed_withheld_minor"] == 6_500_000
    assert act["fed_refund_minor"] == 200_000
    assert act["fed_owed_minor"] == 0

    # CA Form 540 exact single-copy values (NEVER 2x!)
    assert act["ca_agi_minor"] == 35_000_000
    assert act["ca_taxable_income_minor"] == 33_900_000
    assert act["ca_total_tax_minor"] == 2_600_000
    assert act["ca_withheld_minor"] == 2_500_000
    assert act["ca_owed_minor"] == 100_000
    assert act["ca_refund_minor"] == 0

    assert pkt["validation_warnings"] == []


def test_validate_filed_tax_return_invariants_catches_all_anomalies() -> None:
    """RSI filed-return validator catches 2x wages, hierarchy violation, excessive eff rates, simultaneous refund+owed, and safe-harbor drift."""
    bad_actuals = {
        "fed_wages_minor": 70_000_000,         # 2x AGI!
        "fed_agi_minor": 35_000_000,
        "fed_taxable_income_minor": 40_000_000,  # > AGI!
        "fed_total_tax_minor": 18_000_000,     # 51.4% > 45%!
        "fed_refund_minor": 100_000,
        "fed_owed_minor": 50_000,              # simultaneous refund & owed!
        "ca_agi_minor": 35_000_000,
        "ca_taxable_income_minor": 36_000_000,  # > CA AGI!
        "ca_total_tax_minor": 6_000_000,       # 17.1% > 15%!
        "ca_refund_minor": 0,
        "ca_owed_minor": 0,
        "safe_harbor_fed_110_minor": 1_000_000,  # != 1.10 * 18M!
        "safe_harbor_ca_110_minor": 500_000,     # != 1.10 * 6M!
    }
    viols = validate_filed_tax_return_invariants(bad_actuals, tax_year=2025)
    codes = {v["code"] for v in viols}
    assert "FILED_RETURN_WAGES_EXCEED_AGI_ANOMALY" in codes
    assert "FILED_RETURN_FED_HIERARCHY" in codes
    assert "FILED_RETURN_FED_EFFECTIVE_RATE_BOUNDS" in codes
    assert "FILED_RETURN_CA_HIERARCHY" in codes
    assert "FILED_RETURN_CA_EFFECTIVE_RATE_BOUNDS" in codes
    assert "FILED_RETURN_MUTUAL_EXCLUSION_REFUND_OWED" in codes
    assert "FILED_RETURN_SAFE_HARBOR_IDENTITY" in codes


def test_v2_cached_packet_auto_repairs_audit_21_checks_and_advisor_labels(tmp_path: Path, monkeypatch) -> None:
    """Cached v2 packet with double-counted wages auto-repairs on ensure_tax_packet_parsed; 21-check audit & Advisor labels verified."""
    monkeypatch.setenv("FIN_ACCOUNT_QA_STATE_PATH", str(tmp_path / "last_account_qa.json"))
    app = create_app(Settings(data_dir=tmp_path / "vault_v3201", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3201 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3201")

            # Seed a cached v2 packet with corrupted 2x wages + raw multi-copy text stored in a chunk
            stale_v2 = {
                "tax_packet": {
                    "parser_version": 2,
                    "tax_year": 2025,
                    "page_count": 7,
                    "actuals": {
                        "fed_wages_minor": 68_000_000,  # corrupted 2x wages from v2!
                        "fed_agi_minor": 35_000_000,
                        "fed_total_tax_minor": 12_600_000,
                    },
                    "sub_documents": [{"form_type": "Form 1040", "title": "Form 1040", "page_start": 1, "page_end": 1}],
                    "insights": [],
                }
            }
            doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="tax-2025",
                version_number=1,
                category="tax_returns",
                title="2025 CPA Tax Packet",
                document_date="2026-04-05",
                filename="2025_cpa_packet.txt",
                file_ext=".txt",
                sha256="d" * 64,
                byte_size=len(_SYNTHETIC_MULTI_COPY_PACKET_TEXT),
                visibility="household",
                structured_summary_json=json.dumps(stale_v2),
                raw_text_char_count=len(_SYNTHETIC_MULTI_COPY_PACKET_TEXT),
                raw_content=_SYNTHETIC_MULTI_COPY_PACKET_TEXT.encode("utf-8"),
            )
            db.add(doc)
            db.commit()

            # ensure_tax_packet_parsed sees parser_version=2 < 7 -> auto re-parses & repairs!
            repaired = ensure_tax_packet_parsed(db, doc, commit=True)
            assert repaired["parser_version"] == 7
            assert repaired["actuals"]["fed_wages_minor"] == 34_000_000
            assert repaired["actuals"]["fed_total_tax_minor"] == 6_300_000

            # 27-check audit passes on clean repaired return
            audit_ok = run_first_principles_audit(db, ctx, scope="household")
            assert audit_ok["total_checks"] == 27
            fr_chk = next(ch for ch in audit_ok["checks"] if ch["id"] == "filed_tax_returns_invariants")
            assert fr_chk["status"] == "pass"

            # Advisor context uses apples-to-apples Box 1 label
            ctx_text, _tags, _sources, _metrics = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="tax", query="Compare 2025 filed return"
            )
            assert "Fed W-2 Box 1 Wages (Form 1040 Line 1z, post-pretax)" in ctx_text
            assert "[VALIDATION WARNING:" not in ctx_text

            # Now inject a corrupted v3 packet -> audit fails check #21 AND Advisor surfaces [VALIDATION WARNING: ...]
            corrupt_v3 = {
                "tax_packet": {
                    "parser_version": 7,
                    "tax_year": 2024,
                    "page_count": 2,
                    "actuals": {
                        "fed_wages_minor": 80_000_000,  # > 1.35x AGI!
                        "fed_agi_minor": 30_000_000,
                        "fed_total_tax_minor": 6_000_000,
                    },
                    "sub_documents": [{"form_type": "Form 1040", "title": "Form 1040", "page_start": 1, "page_end": 1}],
                    "insights": [],
                }
            }
            bad_doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="corrupt-2024-return",
                version_number=1,
                category="tax_returns",
                title="2024 Anomalous Return",
                document_date="2025-04-05",
                filename="2024_anomalous.pdf",
                file_ext=".pdf",
                sha256="e" * 64,
                byte_size=1000,
                visibility="household",
                structured_summary_json=json.dumps(corrupt_v3),
                raw_text_char_count=100,
            )
            db.add(bad_doc)
            db.commit()

            audit_bad = run_first_principles_audit(db, ctx, scope="household")
            fr_chk_bad = next(ch for ch in audit_bad["checks"] if ch["id"] == "filed_tax_returns_invariants")
            assert fr_chk_bad["status"] == "fail"

            ctx_text_bad, _tags2, _sources2, _metrics2 = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="tax", query="Compare 2024 filed return"
            )
            assert "[VALIDATION WARNING:" in ctx_text_bad
            assert "FILED_RETURN_WAGES_EXCEED_AGI_ANOMALY" in ctx_text_bad


def test_v3222_form1040_line11_vs_line15_ca540_w2_box12_and_advisor_tax_context(tmp_path: Path) -> None:
    """v3.22.2: Authentic Form 1040 Line 11/15 wording, CA 540 Lines 17/19/64, W-2 Box 12 D/W, AGI==Taxable anomaly, and Advisor refund/YoY clarity."""
    from datetime import date
    from app.db.models import PaystubSnapshot

    authentic_packet = "\f".join(
        [
            (
                "Form 1040 U.S. Individual Income Tax Return 2025\n"
                "1z Add lines 1a through 1h (Total wages) . . . . . . . 1z   360,000.00\n"
                "11 Subtract line 10 from line 9. This is your adjusted gross income . . 11   375,000.00\n"
                "12 Standard deduction or itemized deductions . . . . . 12    31,500.00\n"
                "15 Subtract line 14 from line 11. If zero or less, enter -0-. This is your taxable income . . 15   343,500.00\n"
                "24 Add lines 22 and 23. This is your total tax . . . . 24    68,500.00\n"
                "25a Federal income tax withheld from Form(s) W-2 . . . 25a   72,000.00\n"
                "34 If line 33 is more than line 24, subtract line 24 from line 33. Overpaid . . 34    3,500.00\n"
            ),
            (
                "CA Form 540 California Resident Income Tax Return 2025\n"
                "17 California adjusted gross income. Subtract line 16 from line 15 . . 17   382,000.00\n"
                "19 Taxable income. Subtract line 18 from line 17 . . . 19   370,000.00\n"
                "64 Total tax . . . . . . . . . . . . . . . . . . . . . 64    28,400.00\n"
                "71 California income tax withheld . . . . . . . . . . . 71    29,000.00\n"
            ),
            (
                "Form W-2 Wage and Tax Statement 2025\n"
                "Employer's Name: Synthetic Tech Inc\n"
                "Box 1 Wages, tips, other compensation . . . $360,000.00\n"
                "Box 2 Federal income tax withheld . . . . . $72,000.00\n"
                "Box 12a Code D 401(k) elective deferrals . . $23,500.00\n"
                "Box 12b Code W Employer HSA contributions . . $8,550.00\n"
            ),
        ]
    )

    pkt = parse_tax_packet("2025_authentic_packet.txt", b"", authentic_packet, document_title="2025 Filed Return")
    assert pkt["parser_version"] == 7
    act = pkt["actuals"]
    assert act["fed_agi_minor"] == 37_500_000
    assert act["fed_taxable_income_minor"] == 34_350_000
    assert act["fed_agi_minor"] != act["fed_taxable_income_minor"]
    assert act["fed_total_tax_minor"] == 6_850_000
    assert act["ca_agi_minor"] == 38_200_000
    assert act["ca_taxable_income_minor"] == 37_000_000
    assert act["ca_total_tax_minor"] == 2_840_000
    assert act["ca_withheld_minor"] == 2_900_000
    assert act["w2_pretax_401k_minor"] == 2_350_000
    assert act["w2_pretax_hsa_minor"] == 855_000
    assert pkt["validation_warnings"] == []

    # Invariant: FILED_RETURN_AGI_EQUALS_TAXABLE_ANOMALY fires when fed_agi == fed_taxable > 0
    eq_viols = validate_filed_tax_return_invariants(
        {"fed_agi_minor": 34_350_000, "fed_taxable_income_minor": 34_350_000, "fed_total_tax_minor": 6_850_000},
        tax_year=2025,
    )
    assert "FILED_RETURN_AGI_EQUALS_TAXABLE_ANOMALY" in {v["code"] for v in eq_viols}

    # Advisor context: refund phrasing, Combined Total Tax, separate Fed/State/Combined YoY deltas, and NO literal $0 for unextracted State Taxable
    app = create_app(Settings(data_dir=tmp_path / "vault_v3222_adv", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3222 Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3222")
            cur_yr = date.today().year

            # Over-withheld paystub so net_balance_due_minor < 0 (refund!)
            db.add(
                PaystubSnapshot(
                    household_id=alex.household_id,
                    partner_user_id=alex.id,
                    tax_year=cur_yr,
                    source_type="manual",
                    employer_name="Synthetic Corp",
                    pay_date=date(cur_yr, 6, 30),
                    pay_periods_per_year=24,
                    periods_elapsed=12,
                    ytd_gross_minor=15_000_000,
                    ytd_fed_withheld_minor=5_500_000,
                    ytd_ca_withheld_minor=2_500_000,
                    ytd_pretax_401k_minor=1_225_000,
                    ytd_pretax_hsa_minor=400_000,
                )
            )
            # Prior-year filed return with unextracted ca_taxable_income_minor == 0 and W-2 Box 12 values
            prior_pkt = {
                "tax_packet": {
                    "parser_version": 7,
                    "tax_year": cur_yr - 1,
                    "page_count": 3,
                    "actuals": {
                        "fed_wages_minor": 30_000_000,
                        "fed_agi_minor": 31_000_000,
                        "fed_taxable_income_minor": 27_850_000,
                        "fed_total_tax_minor": 5_500_000,
                        "ca_agi_minor": 31_500_000,
                        "ca_taxable_income_minor": 0,  # unextracted -> must NOT print literal $0!
                        "ca_total_tax_minor": 2_200_000,
                        "w2_pretax_401k_minor": 2_350_000,
                        "w2_pretax_hsa_minor": 855_000,
                    },
                    "sub_documents": [{"form_type": "Form 1040", "title": "Form 1040", "page_start": 1, "page_end": 1}],
                    "insights": [],
                }
            }
            db.add(
                VaultDocument(
                    household_id=alex.household_id,
                    owner_user_id=alex.id,
                    series_key="prior-tax-v4",
                    version_number=1,
                    category="tax_returns",
                    title=f"{cur_yr - 1} Filed Return",
                    document_date=f"{cur_yr}-04-01",
                    filename="prior_return.pdf",
                    file_ext=".pdf",
                    sha256="c" * 64,
                    byte_size=1200,
                    visibility="household",
                    structured_summary_json=json.dumps(prior_pkt),
                    raw_text_char_count=200,
                )
            )
            db.commit()

            ctx_text, _tags, _srcs, _metrics = build_financial_context_snapshot(
                db, ctx, scope="household", context_preset="tax", query="Compare my taxes YoY"
            )
            assert "Estimated Net Refund" in ctx_text
            assert "overpaid; NOT balance due" in ctx_text
            assert "Annualized Pre-Tax Gross" in ctx_text
            assert "Pre-Tax Deductions (401k + HSA)" in ctx_text
            assert "Federal AGI (apples-to-apples with prior-year Form 1040 Line 11 AGI)" in ctx_text
            assert "Combined Total Tax Liability (Fed + State)" in ctx_text
            assert "Combined Total Tax (Fed + State)" in ctx_text
            assert "Fed Tax delta" in ctx_text
            assert "State Tax delta" in ctx_text
            assert "Combined Tax delta" in ctx_text
            assert "State Taxable Not extracted" in ctx_text
            assert "State Taxable $0" not in ctx_text
            assert "W-2 Pre-Tax 401(k) (Box 12 Code D)" in ctx_text
            assert "W-2 Pre-Tax HSA (Box 12 Code W)" in ctx_text


def test_v3232_cover_sheet_not_ca540_wide_layout_1040_and_ca540_line64() -> None:
    """v3.23.2: Cover sheet mentioning Form 1040 + Form 540 is Tax Return Summary; wide 190-char layout lines & CA 540 Line 64 extract cleanly."""
    wide_line_11a = (
        "11a Subtract line 10 from line 9. This is your adjusted gross income"
        + (" " * 110)
        + "11a     412,500."
    )
    wide_line_12e = (
        "12e Standard deduction or itemized deductions (from Schedule A)"
        + (" " * 115)
        + "12e      31,500."
    )
    wide_line_15 = (
        "15  Subtract line 14 from line 11b. If zero or less, enter -0-. This is your taxable income"
        + (" " * 85)
        + "15      381,000."
    )
    wide_line_24 = (
        "24  Add lines 22 and 23. This is your total tax"
        + (" " * 130)
        + "24       82,400."
    )
    wide_line_25d = (
        "25d Add lines 25a through 25c (total federal tax withheld)"
        + (" " * 115)
        + "25d      78,000."
    )
    wide_line_37 = (
        "37  Subtract line 33 from line 24. This is the amount you owe"
        + (" " * 110)
        + "37        4,400."
    )
    assert len(wide_line_11a) >= 185

    packet = "\f".join(
        [
            # Page 1: Filing instructions
            "Filing Instructions - 2025 Federal and California Returns\nPlease review and sign Form 8879.\n",
            # Page 2: CPA Cover / Tax Return Summary mentioning BOTH Form 1040 and Form 540 + Federal Total Tax
            (
                "2025 Tax Return Summary — Client Copy\n"
                "Federal Form 1040 and California Form 540 Filing Summary\n"
                "Total tax ........................................ $82,400.00\n"
                "Federal Balance Due .............................. $4,400.00\n"
            ),
            # Page 3: Authentic Form 1040 Page 1 (wide 190-char layout)
            (
                "Form 1040  Department of the Treasury — Internal Revenue Service  2025\n"
                "U.S. Individual Income Tax Return\n"
                "1z  Add lines 1a through 1h" + (" " * 145) + "1z      395,000.\n"
                + wide_line_11a + "\n"
                + wide_line_12e + "\n"
                + wide_line_15 + "\n"
            ),
            # Page 4: Authentic Form 1040 Page 2 (wide 190-char layout)
            (
                "Form 1040 (2025) Page 2\n"
                + wide_line_24 + "\n"
                + wide_line_25d + "\n"
                + wide_line_37 + "\n"
            ),
            # Page 5: Authentic CA Form 540 Side 1
            (
                "TAXABLE YEAR 2025  California Resident Income Tax Return  FORM 540 Side 1\n"
                "17  California adjusted gross income. Subtract line 16 from line 15"
                + (" " * 100)
                + "17      415,000.\n"
                "19  Taxable income. Subtract line 18 from line 17"
                + (" " * 118)
                + "19      403,000.\n"
            ),
            # Page 6: Authentic CA Form 540 Side 3 with full Line 64 wording
            (
                "FORM 540 Side 3  California Resident Income Tax Return 2025\n"
                "64  Add line 48, line 61, line 62, and line 63. This is your total tax"
                + (" " * 95)
                + "64       33,200.\n"
                "71  California income tax withheld"
                + (" " * 130)
                + "71       34,000.\n"
                "97  Overpaid tax"
                + (" " * 148)
                + "97          800.\n"
            ),
        ]
    )

    pkt = parse_tax_packet("2025_cpa_wide_packet.pdf", b"", packet, document_title="2025 CPA Packet")
    assert pkt["parser_version"] == 7

    # Page 2 must be classified as Tax Return Summary, NEVER CA Form 540
    page2_subdocs = [s for s in pkt["sub_documents"] if s["page_start"] <= 2 <= s["page_end"]]
    assert page2_subdocs
    assert all(s["form_type"] == "Tax Return Summary" for s in page2_subdocs)
    assert not any(s["form_type"] == "CA Form 540" and s["page_start"] == 2 for s in pkt["sub_documents"])

    # Insights must cite authentic Form 1040 (pp. 3-4) and CA Form 540 (pp. 5-6), never cover page 2
    for ins in pkt["insights"]:
        if ins.get("category") == "Federal Tax":
            assert ins["page_start"] == 3
        if ins.get("category") == "California Tax":
            assert ins["page_start"] == 5

    act = pkt["actuals"]
    assert act["fed_wages_minor"] == 39_500_000
    assert act["fed_agi_minor"] == 41_250_000
    assert act["fed_taxable_income_minor"] == 38_100_000
    assert act["fed_total_tax_minor"] == 8_240_000
    assert act["fed_withheld_minor"] == 7_800_000
    assert act["fed_owed_minor"] == 440_000
    assert act["ca_agi_minor"] == 41_500_000
    assert act["ca_taxable_income_minor"] == 40_300_000
    assert act["ca_total_tax_minor"] == 3_320_000
    assert act["ca_withheld_minor"] == 3_400_000
    assert act["ca_refund_minor"] == 80_000
    assert pkt["validation_warnings"] == []


def test_v3232_ca_equals_fed_and_ca_eff_rate_with_zero_ca_agi_invariants() -> None:
    """v3.23.2: FILED_RETURN_CA_EQUALS_FED_TAX_ANOMALY and CA eff rate >15% fire even when ca_agi == 0 (using fed_agi)."""
    bad = {
        "fed_agi_minor": 35_000_000,
        "fed_taxable_income_minor": 32_000_000,
        "fed_total_tax_minor": 7_000_000,
        "ca_agi_minor": 0,                 # unextracted CA AGI -> falls back to fed_agi!
        "ca_total_tax_minor": 7_000_000,   # == fed_total_tax AND 20.0% > 15%!
    }
    viols = validate_filed_tax_return_invariants(bad, tax_year=2025)
    codes = {v["code"] for v in viols}
    assert "FILED_RETURN_CA_EQUALS_FED_TAX_ANOMALY" in codes
    assert "FILED_RETURN_CA_EFFECTIVE_RATE_BOUNDS" in codes


def test_v3232_income_reconciliation_suppresses_action_for_filed_and_prior_years(tmp_path: Path) -> None:
    """v3.23.2: reconcile_income_sources returns status='filed_return' and action_label=None for prior/filed years."""
    from datetime import date
    from app.services.income_reconciliation import reconcile_income_sources

    app = create_app(Settings(data_dir=tmp_path / "vault_v3232_rec", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3232 Rec Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3232-rec")
            prior_year = date.today().year - 1

            # Case A: prior year (< current year)
            res_prior = reconcile_income_sources(db, ctx, tax_year=prior_year, scope="household")
            assert res_prior["status"] == "filed_return"
            assert res_prior["action_label"] is None
            assert res_prior["action_route"] is None
            assert f"filed {prior_year} tax return actuals" in res_prior["summary"]

            # Case B: current year with tax_data_source == "filed_return"
            res_filed = reconcile_income_sources(
                db,
                ctx,
                tax_year=date.today().year,
                scope="household",
                tax_annual_gross_minor=35_000_000,
                tax_source_count=1,
                tax_data_source="filed_return",
            )
            assert res_filed["status"] == "filed_return"
            assert res_filed["action_label"] is None
            assert res_filed["action_route"] is None


def test_v3232_ensure_tax_packet_parsed_clears_polluted_prior_year_ca_tax(tmp_path: Path) -> None:
    """v3.23.2: Re-parsing a packet with no valid CA Form 540 clears polluted TaxProfile.prior_year_ca_tax_minor == fed_tax."""
    from app.db.models import TaxProfile

    app = create_app(Settings(data_dir=tmp_path / "vault_v3232_clear", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3232 Clear Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None

            # Seed 2026 TaxProfile polluted with prior_year_ca_tax_minor == fed_tax ($63,000)
            prof_2026 = TaxProfile(
                household_id=alex.household_id,
                tax_year=2026,
                filing_status="mfj",
                prior_year_fed_tax_minor=6_300_000,
                prior_year_ca_tax_minor=6_300_000,
            )
            db.add(prof_2026)

            # Packet has Form 1040 + cover sheet mentioning Form 540 (NO real CA Form 540)
            fed_only_packet = "\f".join(
                [
                    (
                        "2025 Tax Return Summary — Client Copy\n"
                        "Federal Form 1040 and California Form 540\n"
                        "Total tax ................................... $63,000.00\n"
                    ),
                    (
                        "Form 1040 U.S. Individual Income Tax Return 2025\n"
                        "1z Add lines 1a through 1h .................. $340,000.00\n"
                        "11 Adjusted gross income .................... $350,000.00\n"
                        "15 Taxable income ........................... $320,000.00\n"
                        "24 Total tax ................................ $63,000.00\n"
                        "25d Total federal tax withheld .............. $65,000.00\n"
                        "34 Overpaid ................................. $2,000.00\n"
                    ),
                ]
            )
            stale_v4 = {
                "tax_packet": {
                    "parser_version": 4,
                    "tax_year": 2025,
                    "page_count": 2,
                    "actuals": {
                        "fed_total_tax_minor": 6_300_000,
                        "ca_total_tax_minor": 6_300_000,
                    },
                    "sub_documents": [],
                    "insights": [],
                }
            }
            doc = VaultDocument(
                household_id=alex.household_id,
                owner_user_id=alex.id,
                series_key="tax-2025-fed-only",
                version_number=1,
                category="tax_returns",
                title="2025 Federal Packet",
                document_date="2026-04-05",
                filename="2025_fed_only.txt",
                file_ext=".txt",
                sha256="f" * 64,
                byte_size=len(fed_only_packet),
                visibility="household",
                structured_summary_json=json.dumps(stale_v4),
                raw_text_char_count=len(fed_only_packet),
                raw_content=fed_only_packet.encode("utf-8"),
            )
            db.add(doc)
            db.commit()

            repaired = ensure_tax_packet_parsed(db, doc, commit=True)
            assert repaired["parser_version"] == 7
            assert repaired["actuals"]["fed_total_tax_minor"] == 6_300_000
            assert repaired["actuals"]["ca_total_tax_minor"] == 0

            db.refresh(prof_2026)
            assert prof_2026.prior_year_fed_tax_minor == 6_300_000
            assert prof_2026.prior_year_ca_tax_minor == 0


def test_v3233_ca540_line64_vs_line100_cross_reference_and_plausibility() -> None:
    """v3.23.3: Side 3 Line 100 'If line 64 is more than line 78' never hijacks Line 64 Total Tax ($76,062 vs $5,343 owed)."""
    ca_packet = "\f".join(
        [
            (
                "Form 1040 U.S. Individual Income Tax Return 2025\n"
                "1z Add lines 1a through 1h ............................ 1z   820,000.00\n"
                "11a Subtract line 10 from line 9. This is your adjusted gross income . 11a 890,000.00\n"
                "15 Taxable income ..................................... 15   858,500.00\n"
                "24 Add lines 22 and 23. This is your total tax ........ 24   245,000.00\n"
                "25d Federal income tax withheld ....................... 25d  240,000.00\n"
                "37 Amount you owe ..................................... 37     5,000.00\n"
            ),
            (
                "TAXABLE YEAR 2025 California Resident Income Tax Return FORM 540 Side 1\n"
                "17 Combine line 13 and line 16. This is your California adjusted gross income ● 17 890,000\n"
                "19 Subtract line 18 from line 17. This is your taxable income ● 19 875,000\n"
            ),
            (
                "FORM 540 Side 2 California Resident Income Tax Return 2025\n"
                "31 Tax ● 31 76,062\n"
                "64 Add line 48, line 61, line 62, and line 63. This is your total tax ● 64 76,062\n"
            ),
            (
                "FORM 540 Side 3 California Resident Income Tax Return 2025\n"
                "71 California income tax withheld ● 71 70,719\n"
                "100 If line 64 is more than line 78, subtract line 78 from line 64. Tax due ... 5,343\n"
            ),
        ]
    )

    pkt = parse_tax_packet("2025_ca540_xref.pdf", b"", ca_packet, document_title="2025 CPA Return")
    assert pkt["parser_version"] == 7
    act = pkt["actuals"]
    assert act["ca_agi_minor"] == 89_000_000
    assert act["ca_taxable_income_minor"] == 87_500_000
    assert act["ca_total_tax_minor"] == 7_606_200
    assert act["ca_withheld_minor"] == 7_071_900
    assert act["ca_owed_minor"] == 534_300
    assert pkt["validation_warnings"] == []


def test_v3233_high_income_ca_implausibly_low_and_fed_ratio_invariants() -> None:
    """v3.23.3: FILED_RETURN_CA_IMPLAUSIBLY_LOW_TAX and FILED_RETURN_CA_FED_RATIO_ANOMALY fire on $5,343 CA tax vs $890k AGI / $245k Fed tax."""
    bad = {
        "fed_agi_minor": 89_000_000,
        "fed_taxable_income_minor": 85_850_000,
        "fed_total_tax_minor": 24_500_000,
        "ca_agi_minor": 89_000_000,
        "ca_total_tax_minor": 534_300,  # 0.60% of AGI (< 3%) AND 2.18% of Fed tax (< 10%)!
    }
    viols = validate_filed_tax_return_invariants(bad, tax_year=2025)
    codes = {v["code"] for v in viols}
    assert "FILED_RETURN_CA_IMPLAUSIBLY_LOW_TAX" in codes
    assert "FILED_RETURN_CA_FED_RATIO_ANOMALY" in codes


def test_v3233_account_qa_endpoint_watchdog_zero_pii_and_notification_bell(tmp_path: Path, monkeypatch) -> None:
    """v3.23.3: /api/v1/system/account-qa runs 27 checks, writes zero-PII last_account_qa.json to /system/watchdog, and Notification Bell surfaces tax_return_rsi & account_qa_fail."""
    qa_path = tmp_path / "last_account_qa.json"
    monkeypatch.setenv("FIN_ACCOUNT_QA_STATE_PATH", str(qa_path))
    monkeypatch.setenv("FIN_WATCHDOG_STATE_PATH", str(tmp_path / "watchdog.json"))

    app = create_app(Settings(data_dir=tmp_path / "vault_v3233_qa", secure_cookies=False))
    with TestClient(app, base_url="http://127.0.0.1:8420") as c:
        c.post(
            "/api/v1/vault/init",
            json={
                "household_name": "Synthetic v3233 QA Household",
                "display_name": "Alex",
                "email": "alex@example.com",
                "passphrase": "passphrase123456",
            },
        )

        # 1. Run authenticated /api/v1/system/account-qa
        r_qa = c.get("/api/v1/system/account-qa", params={"scope": "household"})
        assert r_qa.status_code == 200, r_qa.text
        qa_body = r_qa.json()
        assert qa_body["total_checks"] == 27
        assert qa_path.exists()

        # Verify zero PII in last_account_qa.json
        raw_qa_text = qa_path.read_text(encoding="utf-8")
        assert "Alex" not in raw_qa_text
        assert "alex@example.com" not in raw_qa_text
        assert "Synthetic v3233" not in raw_qa_text
        qa_disk = json.loads(raw_qa_text)
        assert set(qa_disk.keys()) == {
            "version",
            "ran_at",
            "overall_status",
            "total_checks",
            "passed_count",
            "warn_count",
            "fail_count",
            "non_pass_checks",
        }
        assert qa_disk["total_checks"] == 27

        # 2. /api/v1/system/watchdog exposes last_account_qa
        r_wd = c.get("/api/v1/system/watchdog")
        assert r_wd.status_code == 200, r_wd.text
        wd_body = r_wd.json()
        assert wd_body["last_account_qa"] is not None
        assert wd_body["last_account_qa"]["total_checks"] == 27

        # 3. Seed an anomalous filed return -> Notification Bell surfaces tax_return_rsi:2025 + account_qa_fail after re-running audit
        with Session(app.state.vault_runtime.engine) as db:
            alex = db.scalar(select(User).where(User.email == "alex@example.com"))
            assert alex is not None
            ctx = ViewerContext(user_id=alex.id, household_id=alex.household_id, session_id="s-v3233")
            bad_pkt = {
                "tax_packet": {
                    "parser_version": 7,
                    "tax_year": 2025,
                    "page_count": 3,
                    "actuals": {
                        "fed_agi_minor": 89_000_000,
                        "fed_taxable_income_minor": 85_850_000,
                        "fed_total_tax_minor": 24_500_000,
                        "ca_agi_minor": 89_000_000,
                        "ca_total_tax_minor": 534_300,
                    },
                    "sub_documents": [{"form_type": "CA Form 540", "title": "CA Form 540", "page_start": 1, "page_end": 3}],
                    "insights": [],
                }
            }
            db.add(
                VaultDocument(
                    household_id=alex.household_id,
                    owner_user_id=alex.id,
                    series_key="bad-ca-2025",
                    version_number=1,
                    category="tax_returns",
                    title="2025 Anomalous CA Return",
                    document_date="2026-04-05",
                    filename="2025_bad_ca.pdf",
                    file_ext=".pdf",
                    sha256="a" * 64,
                    byte_size=1200,
                    visibility="household",
                    structured_summary_json=json.dumps(bad_pkt),
                    raw_text_char_count=200,
                )
            )
            db.commit()

            # Trigger audit so last_account_qa.json records fail_count > 0
            audit_fail = run_first_principles_audit(db, ctx, scope="household")
            assert audit_fail["fail_count"] >= 1

        r_notif = c.get("/api/v1/notifications", params={"scope": "household", "include_snoozed": "true"})
        assert r_notif.status_code == 200, r_notif.text
        notifs = r_notif.json()["notifications"]
        by_key = {n["key"]: n for n in notifs}
        assert "tax_return_rsi:2025" in by_key
        assert by_key["tax_return_rsi:2025"]["cta_route"] == "/tax/2025"
        assert by_key["tax_return_rsi:2025"]["cta_label"] == "Review 2025 Return"
        assert "account_qa_fail" in by_key
        assert by_key["account_qa_fail"]["cta_route"] == "/settings#finance-audit"


def test_v3234_ca540_side2_footer_with_inline_schedule_p_and_refund_owed_mutual_exclusion() -> None:
    """v3.23.4: CA Form 540 Side 2 mentioning 'Attach Schedule P (540)' stays grouped as CA Form 540; refund vs owed reconciles cleanly."""
    packet = "\f".join(
        [
            # Page 1: Form 1040 where both overpaid and amount-you-owe tokens appear (e.g., worksheet/boilerplate)
            (
                "Form 1040 U.S. Individual Income Tax Return 2025\n"
                "1z Add lines 1a through 1h ............................ 1z   820,000.00\n"
                "11a Adjusted gross income ............................. 11a  890,000.00\n"
                "15 Taxable income ..................................... 15   858,500.00\n"
                "24 Add lines 22 and 23. This is your total tax ........ 24   245,000.00\n"
                "25d Federal income tax withheld ....................... 25d  250,000.00\n"
                "34 Amount you overpaid ................................ 34     5,000.00\n"
                "37 Amount you owe ..................................... 37       200.00\n"
            ),
            # Page 2: CA Form 540 Side 1
            (
                "TAXABLE YEAR 2025 California Resident Income Tax Return FORM 540 Side 1\n"
                "17 Combine line 13 and line 16. This is your California adjusted gross income ● 17 890,000\n"
                "19 Subtract line 18 from line 17. This is your taxable income ● 19 875,000\n"
            ),
            # Page 3: CA Form 540 Side 2 mentioning Schedule P (540) inline, with "Form 540 2025 Side 2" only in the footer!
            (
                "Your name: Alex Synthetic   SSN: 000-00-0000\n"
                "31 Tax ● 31 76,062\n"
                "61 Alternative minimum tax. Attach Schedule P (540) ● 61 0\n"
                "64 Add line 48, line 61, line 62, and line 63. This is your total tax ● 64 76,062\n"
                "\n" + (" " * 20) + "Form 540 2025 Side 2\n"
            ),
            # Page 4: CA Form 540 Side 3 with both overpaid and tax due tokens (paid < tax -> owed wins)
            (
                "Your name: Alex Synthetic\n"
                "71 California income tax withheld ● 71 70,719\n"
                "97 Overpaid tax ● 97 1,000\n"
                "100 If line 64 is more than line 78, subtract line 78 from line 64. Tax due ● 100 5,343\n"
                "\n" + (" " * 20) + "Form 540 2025 Side 3\n"
            ),
        ]
    )

    pkt = parse_tax_packet("2025_ca540_side2_footer.pdf", b"", packet, document_title="2025 CPA Return")
    assert pkt["parser_version"] == 7

    # Pages 2-4 must all be grouped into CA Form 540 (never split into CA Schedule P (540))
    ca_subs = [s for s in pkt["sub_documents"] if s["form_type"] == "CA Form 540"]
    assert len(ca_subs) == 1
    assert ca_subs[0]["page_start"] == 2
    assert ca_subs[0]["page_end"] == 4
    assert not any(s["form_type"] == "CA Schedule P (540)" for s in pkt["sub_documents"])

    act = pkt["actuals"]
    assert act["ca_total_tax_minor"] == 7_606_200
    # Federal: withheld ($250k) > tax ($245k) -> refund kept, owed zeroed
    assert act["fed_refund_minor"] == 500_000
    assert act["fed_owed_minor"] == 0
    # California: withheld ($70,719) < tax ($76,062) -> owed kept, refund zeroed
    assert act["ca_owed_minor"] == 534_300
    assert act["ca_refund_minor"] == 0
    # Zero mutual-exclusion violations
    assert not any(w.get("code") == "FILED_RETURN_MUTUAL_EXCLUSION_REFUND_OWED" for w in pkt["validation_warnings"])
