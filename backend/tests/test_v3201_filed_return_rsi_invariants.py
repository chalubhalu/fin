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
    assert TAX_PACKET_PARSER_VERSION == 4
    pkt = parse_tax_packet("2025_cpa_packet.pdf", None, _SYNTHETIC_MULTI_COPY_PACKET_TEXT, document_title="2025 CPA Tax Packet")

    assert pkt["parser_version"] == 4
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


def test_v2_cached_packet_auto_repairs_audit_21_checks_and_advisor_labels(tmp_path: Path) -> None:
    """Cached v2 packet with double-counted wages auto-repairs on ensure_tax_packet_parsed; 21-check audit & Advisor labels verified."""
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

            # ensure_tax_packet_parsed sees parser_version=2 < 4 -> auto re-parses & repairs!
            repaired = ensure_tax_packet_parsed(db, doc, commit=True)
            assert repaired["parser_version"] == 4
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
                    "parser_version": 4,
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
    assert pkt["parser_version"] == 4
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
                    "parser_version": 4,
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
