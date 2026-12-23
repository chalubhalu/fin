"""Exact integer-cent Multi-State & All-Filers Quarterly Tax Liability Estimator."""

from __future__ import annotations

from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy import and_, or_, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.db.models import Household, PaystubSnapshot, TaxProfile, User, VaultDocument, new_uuid
from app.db.repository import ScopeType, ViewerContext
from app.services.tax_tables import (
    FED_BRACKETS,
    FED_STD_DEDUCTION_MINOR,
    FILING_STATUS_LABELS,
    FILING_STATUS_SHORT,
    US_STATE_TAX_RULES,
    compute_progressive_tax,
    get_federal_tax_table,
    normalize_filing_status,
    normalize_tax_state,
)

# Backwards-compatible aliases kept for any direct module imports
FED_MFJ_STD_DEDUCTION_MINOR = FED_STD_DEDUCTION_MINOR["mfj"]
FED_MFJ_BRACKETS = FED_BRACKETS["mfj"]
CA_MFJ_STD_DEDUCTION_MINOR = US_STATE_TAX_RULES["CA"].std_deduction_mfj_minor
CA_MFJ_BRACKETS = list(US_STATE_TAX_RULES["CA"].brackets_mfj)
CA_MENTAL_HEALTH_THRESHOLD_MINOR = US_STATE_TAX_RULES["CA"].surtax_threshold_mfj_minor or 100_000_000


def _compute_progressive_tax(taxable_minor: int, brackets: list[tuple[int | None, Decimal]]) -> int:
    return compute_progressive_tax(taxable_minor, brackets)


def _annualize(ytd_minor: int, periods_per_year: int, periods_elapsed: int) -> int:
    if periods_elapsed <= 0:
        return ytd_minor
    val = (Decimal(ytd_minor) * Decimal(periods_per_year) / Decimal(periods_elapsed)).quantize(
        Decimal("1"), rounding=ROUND_HALF_EVEN
    )
    return int(val)


def get_or_create_tax_profile(
    db: Session,
    household_id: str,
    tax_year: int = 2026,
    *,
    commit: bool = True,
) -> TaxProfile:
    prof = db.scalar(
        select(TaxProfile).where(and_(TaxProfile.household_id == household_id, TaxProfile.tax_year == tax_year))
    )
    if prof is None:
        household = db.scalar(select(Household).where(Household.id == household_id))
        default_fs = normalize_filing_status(getattr(household, "default_filing_status", None), "mfj")
        default_st = normalize_tax_state(getattr(household, "default_tax_state", None), "CA")
        stmt = (
            sqlite_insert(TaxProfile)
            .values(
                id=new_uuid(),
                household_id=household_id,
                tax_year=tax_year,
                filing_status=default_fs,
                state=default_st,
            )
            .on_conflict_do_nothing(index_elements=["household_id", "tax_year"])
        )
        db.execute(stmt)
        if commit:
            db.commit()
        else:
            db.flush()
        prof = db.scalar(
            select(TaxProfile).where(and_(TaxProfile.household_id == household_id, TaxProfile.tax_year == tax_year))
        )
        assert prof is not None
    return prof


def compute_tax_estimate(
    db: Session,
    ctx: ViewerContext,
    tax_year: int = 2026,
    scope: ScopeType = "household",
    *,
    _include_reconciliation: bool = True,
) -> dict[str, Any]:
    from app.services.read_cache import cached_call

    return cached_call(
        "tax_estimate",
        ctx,
        scope,
        (id(db.get_bind()), tax_year, _include_reconciliation),
        lambda: _compute_tax_estimate_uncached(
            db,
            ctx,
            tax_year=tax_year,
            scope=scope,
            _include_reconciliation=_include_reconciliation,
        ),
    )


_FILED_RETURN_NONZERO_KEYS = (
    "fed_agi_minor",
    "fed_wages_minor",
    "fed_total_tax_minor",
    "ca_total_tax_minor",
    "fed_refund_minor",
    "fed_owed_minor",
)


def _tax_return_docs_for_scope(db: Session, ctx: ViewerContext, scope: ScopeType) -> list[VaultDocument]:
    tax_doc_filter = or_(
        VaultDocument.category == "tax_returns",
        VaultDocument.filename.ilike("%tax%"),
        VaultDocument.filename.ilike("%1040%"),
        VaultDocument.filename.ilike("%540%"),
        VaultDocument.title.ilike("%tax%"),
        VaultDocument.title.ilike("%1040%"),
        VaultDocument.title.ilike("%540%"),
    )
    doc_cond = and_(VaultDocument.household_id == ctx.household_id, tax_doc_filter)
    if scope == "mine":
        doc_cond = and_(doc_cond, VaultDocument.owner_user_id == ctx.user_id)
    elif scope == "partner":
        doc_cond = and_(doc_cond, VaultDocument.owner_user_id != ctx.user_id, VaultDocument.visibility == "household")
    else:
        doc_cond = and_(doc_cond, or_(VaultDocument.owner_user_id == ctx.user_id, VaultDocument.visibility == "household"))

    return list(
        db.scalars(
            select(VaultDocument)
            .where(doc_cond)
            .order_by(VaultDocument.document_date.desc(), VaultDocument.version_number.desc(), VaultDocument.created_at.desc())
        )
    )


def compute_actionable_tax_advantaged_room(tax_est: dict[str, Any]) -> dict[str, Any]:
    """Canonical single-source-of-truth helper for remaining actionable 401(k), Mega Backdoor, and HSA room."""
    util = tax_est.get("tax_advantaged_utilization")
    if not isinstance(util, dict):
        return {
            "ee_401k_remaining_minor": 0,
            "mega_backdoor_remaining_minor": 0,
            "hsa_remaining_minor": 0,
            "total_actionable_remaining_minor": 0,
            "all_eligible_maxed": False,
        }
    per_partner = util.get("per_partner") or []
    ee_401k_rem = sum(max(0, int(p.get("ee_401k_remaining_minor") or 0)) for p in per_partner if isinstance(p, dict))
    mega_rem = sum(
        max(0, int(p.get("remaining_415c_minor") or 0) - int(p.get("ee_401k_remaining_minor") or 0))
        for p in per_partner
        if isinstance(p, dict) and int(p.get("aftertax_401k_minor") or 0) > 0
    )
    hh_hsa = util.get("household_hsa")
    hsa_rem = max(0, int(hh_hsa.get("hsa_remaining_minor") or 0)) if isinstance(hh_hsa, dict) else 0
    total_rem = ee_401k_rem + mega_rem + hsa_rem
    return {
        "ee_401k_remaining_minor": ee_401k_rem,
        "mega_backdoor_remaining_minor": mega_rem,
        "hsa_remaining_minor": hsa_rem,
        "total_actionable_remaining_minor": total_rem,
        "all_eligible_maxed": bool(per_partner) and total_rem == 0,
    }


def list_filed_tax_returns(
    db: Session,
    ctx: ViewerContext,
    scope: ScopeType = "household",
) -> list[dict[str, Any]]:
    """Lazily parse ALL visible filed tax returns across all tax years, deduplicated by year (desc)."""
    from app.services.rag_service import ensure_tax_packet_parsed

    tax_docs = _tax_return_docs_for_scope(db, ctx, scope)
    by_year: dict[int, tuple[bool, dict[str, Any]]] = {}

    for tdoc in tax_docs:
        pkt = ensure_tax_packet_parsed(db, tdoc, commit=True)
        yr = int(pkt.get("tax_year") or 0)
        if yr < 2000 or yr > 2100:
            continue
        actuals = pkt.get("actuals") or {}
        sub_docs = pkt.get("sub_documents") or []
        has_nonzero = any(int(actuals.get(k) or 0) != 0 for k in _FILED_RETURN_NONZERO_KEYS)
        if not has_nonzero:
            continue
        from app.services.finance_invariants import validate_filed_tax_return_invariants

        val_warnings = validate_filed_tax_return_invariants(actuals, tax_year=yr)
        entry = {
            "document_id": tdoc.id,
            "document_title": tdoc.title,
            "document_date": tdoc.document_date,
            "tax_year": yr,
            "page_count": int(pkt.get("page_count") or 0),
            "actuals": actuals,
            "sub_documents": sub_docs,
            "insights": pkt.get("insights", []),
            "validation_warnings": val_warnings,
        }
        prev = by_year.get(yr)
        if prev is None or (has_nonzero and not prev[0]):
            by_year[yr] = (has_nonzero, entry)

    return [by_year[yr][1] for yr in sorted(by_year.keys(), reverse=True)]


def _compute_tax_estimate_uncached(
    db: Session,
    ctx: ViewerContext,
    tax_year: int = 2026,
    scope: ScopeType = "household",
    *,
    _include_reconciliation: bool = True,
) -> dict[str, Any]:
    prof = get_or_create_tax_profile(db, ctx.household_id, tax_year)
    fed_table = get_federal_tax_table(tax_year)
    filing_status = normalize_filing_status(prof.filing_status)
    state_code = normalize_tax_state(prof.state)
    state_rule = US_STATE_TAX_RULES[state_code]
    is_non_us = filing_status == "non_us"
    hsa_nonconforming = (not is_non_us) and (not state_rule.hsa_conforms)
    filing_label = FILING_STATUS_LABELS[filing_status]
    filing_short = FILING_STATUS_SHORT[filing_status]

    stub_cond = and_(PaystubSnapshot.household_id == ctx.household_id, PaystubSnapshot.tax_year == tax_year)
    if scope == "mine":
        stub_cond = and_(stub_cond, PaystubSnapshot.partner_user_id == ctx.user_id)
    elif scope == "partner":
        stub_cond = and_(stub_cond, PaystubSnapshot.partner_user_id != ctx.user_id)

    stubs = list(
        db.scalars(
            select(PaystubSnapshot)
            .where(stub_cond)
            .order_by(PaystubSnapshot.pay_date.desc(), PaystubSnapshot.created_at.desc())
        )
    )

    # Take latest paystub per partner
    latest_by_partner: dict[str, PaystubSnapshot] = {}
    for s in stubs:
        if s.partner_user_id not in latest_by_partner:
            latest_by_partner[s.partner_user_id] = s

    annual_w2_gross = 0
    annual_401k = 0
    annual_hsa = 0
    annual_health_fsa = 0
    annual_hsa_er_seed = 0
    annual_employer_401k_match = 0
    annual_aftertax_401k = 0
    annual_ss_withheld = 0
    annual_medicare_withheld = 0
    annual_ca_vpdi_withheld = 0
    proj_fed_withheld = 0
    proj_state_withheld = 0

    users_by_id = {
        u.id: u
        for u in db.scalars(select(User).where(User.household_id == ctx.household_id))
    }

    included_paystubs_breakdown: list[dict[str, Any]] = []
    partner_util_list: list[dict[str, Any]] = []
    partners_55_plus = 0
    for s in latest_by_partner.values():
        as_is = bool(s.is_full_year_summary) or (s.periods_elapsed >= s.pay_periods_per_year)
        partner = users_by_id.get(s.partner_user_id)
        partner_age = (tax_year - partner.birth_year) if (partner and partner.birth_year) else 35
        if partner_age >= 55:
            partners_55_plus += 1

        def _val(ytd: int) -> int:
            return ytd if as_is else _annualize(ytd, s.pay_periods_per_year, s.periods_elapsed)

        # 1. Component-aware gross: scale Regular Pay only; keep Bonuses/RSU/HSA ER Seed/Imputed unscaled (1x)
        has_itemized_earnings = any(
            v > 0
            for v in (s.ytd_regular_minor, s.ytd_bonus_minor, s.ytd_rsu_minor, s.ytd_hsa_er_seed_minor, s.ytd_imputed_minor)
        )
        if has_itemized_earnings:
            p_gross = _val(s.ytd_regular_minor) + s.ytd_bonus_minor + s.ytd_rsu_minor + s.ytd_hsa_er_seed_minor + s.ytd_imputed_minor
        else:
            p_gross = _val(s.ytd_gross_minor)

        # 2. 2026 IRS statutory cap-clamping (including SECURE 2.0 super catch-up for ages 60-63)
        if partner_age < 50:
            cap_401k_ee, cap_415c = 2_450_000, 7_200_000
        elif 60 <= partner_age <= 63:
            cap_401k_ee, cap_415c = 3_575_000, 8_325_000
        else:
            cap_401k_ee, cap_415c = 3_250_000, 8_000_000
        p_401k = s.ytd_pretax_401k_minor if as_is else min(cap_401k_ee, _annualize(s.ytd_pretax_401k_minor, s.pay_periods_per_year, s.periods_elapsed))

        cap_hsa_total = (
            fed_table.hsa_family_limit_minor if filing_status == "mfj" else fed_table.hsa_individual_limit_minor
        ) + (100_000 if partner_age >= 55 else 0)
        cap_hsa_ee = max(0, cap_hsa_total - s.ytd_hsa_er_seed_minor)
        p_hsa = s.ytd_pretax_hsa_minor if as_is else min(cap_hsa_ee, _annualize(s.ytd_pretax_hsa_minor, s.pay_periods_per_year, s.periods_elapsed))

        p_health_fsa = _val(s.ytd_pretax_health_fsa_minor)

        p_er_match = (
            s.ytd_employer_401k_match_minor
            if as_is
            else min(max(0, cap_415c - p_401k), _annualize(s.ytd_employer_401k_match_minor, s.pay_periods_per_year, s.periods_elapsed))
        )
        p_aftertax_401k = (
            s.ytd_aftertax_401k_minor
            if as_is
            else min(
                max(0, cap_415c - p_401k - p_er_match),
                _annualize(s.ytd_aftertax_401k_minor, s.pay_periods_per_year, s.periods_elapsed),
            )
        )
        p_ss_withheld = (
            s.ytd_ss_withheld_minor
            if as_is
            else min(1_143_900, _annualize(s.ytd_ss_withheld_minor, s.pay_periods_per_year, s.periods_elapsed))
        )

        annual_w2_gross += p_gross
        annual_401k += p_401k
        annual_hsa += p_hsa
        annual_health_fsa += p_health_fsa
        annual_hsa_er_seed += s.ytd_hsa_er_seed_minor
        annual_employer_401k_match += p_er_match
        annual_aftertax_401k += p_aftertax_401k
        annual_ss_withheld += p_ss_withheld
        annual_medicare_withheld += _val(s.ytd_medicare_withheld_minor)
        annual_ca_vpdi_withheld += _val(s.ytd_ca_vpdi_withheld_minor)
        p_fed_withheld = _val(s.ytd_fed_withheld_minor)
        p_state_withheld = _val(s.ytd_ca_withheld_minor)
        proj_fed_withheld += p_fed_withheld
        proj_state_withheld += p_state_withheld

        total_415c = p_401k + p_er_match + p_aftertax_401k
        partner_util_list.append(
            {
                "partner_name": partner.display_name if partner else "Partner",
                "ee_401k_minor": p_401k,
                "ee_401k_limit_minor": cap_401k_ee,
                "ee_401k_remaining_minor": max(0, cap_401k_ee - p_401k),
                "ee_401k_maxed": bool(p_401k >= cap_401k_ee),
                "er_401k_match_minor": p_er_match,
                "aftertax_401k_minor": p_aftertax_401k,
                "total_415c_minor": total_415c,
                "limit_415c_minor": cap_415c,
                "remaining_415c_minor": max(0, cap_415c - total_415c),
                "maxed_415c": bool(total_415c >= cap_415c),
                "hsa_ee_minor": p_hsa,
                "hsa_er_seed_minor": int(s.ytd_hsa_er_seed_minor or 0),
                "health_fsa_minor": p_health_fsa,
            }
        )

        included_paystubs_breakdown.append(
            {
                "id": s.id,
                "partner_user_id": s.partner_user_id,
                "partner_name": partner.display_name if partner else "Partner",
                "employer_name": s.employer_name,
                "pay_date": s.pay_date.isoformat() if isinstance(s.pay_date, date) else str(s.pay_date),
                "tax_year": s.tax_year,
                "source_type": s.source_type,
                "is_full_year_summary": bool(s.is_full_year_summary),
                "pay_periods_per_year": s.pay_periods_per_year,
                "periods_elapsed": s.periods_elapsed,
                "annualization_mode": "as_is" if as_is else "annualized",
                "ytd_gross_minor": s.ytd_gross_minor,
                "counted_gross_minor": p_gross,
                "counted_pretax_minor": p_401k + p_hsa + p_health_fsa,
                "counted_fed_withheld_minor": p_fed_withheld,
                "counted_state_withheld_minor": p_state_withheld,
            }
        )

    superseded_paystubs_breakdown: list[dict[str, Any]] = []
    for s in stubs:
        latest = latest_by_partner.get(s.partner_user_id)
        if latest is not None and s.id != latest.id:
            partner = users_by_id.get(s.partner_user_id)
            superseded_paystubs_breakdown.append(
                {
                    "id": s.id,
                    "partner_user_id": s.partner_user_id,
                    "partner_name": partner.display_name if partner else "Partner",
                    "employer_name": s.employer_name,
                    "pay_date": s.pay_date.isoformat() if isinstance(s.pay_date, date) else str(s.pay_date),
                    "tax_year": s.tax_year,
                    "ytd_gross_minor": s.ytd_gross_minor,
                    "reason": "superseded_by_newer",
                    "superseded_by_id": latest.id,
                }
            )

    # Lookup ALL visible filed tax returns (lazily parsing & caching all prior years too)
    all_filed_returns = list_filed_tax_returns(db, ctx, scope)
    filed_return: dict[str, Any] | None = next((r for r in all_filed_returns if int(r["tax_year"]) == tax_year), None)
    prior_filed_return: dict[str, Any] | None = next(
        (r for r in all_filed_returns if int(r["tax_year"]) == tax_year - 1), None
    )

    # FICA Social Security per-earner cap + RSU/bonus supplemental totals
    ss_wage_cap = 18_450_000
    ss_liability = 0
    ytd_rsu_bonus_minor = 0
    remaining_paychecks_list: list[int] = []
    if not is_non_us:
        for s in latest_by_partner.values():
            as_is = bool(s.is_full_year_summary) or (s.periods_elapsed >= s.pay_periods_per_year)
            has_itemized = any(
                v > 0
                for v in (s.ytd_regular_minor, s.ytd_bonus_minor, s.ytd_rsu_minor, s.ytd_hsa_er_seed_minor, s.ytd_imputed_minor)
            )
            if has_itemized:
                p_reg = s.ytd_regular_minor if as_is else _annualize(s.ytd_regular_minor, s.pay_periods_per_year, s.periods_elapsed)
                p_gross = p_reg + s.ytd_bonus_minor + s.ytd_rsu_minor + s.ytd_hsa_er_seed_minor + s.ytd_imputed_minor
            else:
                p_gross = s.ytd_gross_minor if as_is else _annualize(s.ytd_gross_minor, s.pay_periods_per_year, s.periods_elapsed)
            p_sec125 = s.ytd_pretax_health_fsa_minor if as_is else _annualize(s.ytd_pretax_health_fsa_minor, s.pay_periods_per_year, s.periods_elapsed)
            fica_wages = min(ss_wage_cap, max(0, p_gross - p_sec125))
            ss_liability += int((Decimal(fica_wages) * Decimal("0.062")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            ytd_rsu_bonus_minor += int(s.ytd_rsu_minor or 0) + int(s.ytd_bonus_minor or 0)
            remaining_paychecks_list.append(max(1, int(s.pay_periods_per_year or 24) - int(s.periods_elapsed or 0)))

    # Populate core inputs from filed_return actuals BEFORE evaluate_tax_core when viewing a filed year without paystubs
    # so marginal_rates, cliff_radar, deduction_summary, and form_trace compute accurately on real filed AGI (never $0!).
    core_annual_w2_gross = annual_w2_gross
    core_proj_fed_withheld = proj_fed_withheld
    core_proj_state_withheld = proj_state_withheld
    core_annual_401k = annual_401k
    core_annual_hsa = annual_hsa
    core_itemized_deductions = int(prof.itemized_deductions_minor or 0)
    if filed_return is not None and not latest_by_partner:
        fr_act_pre = filed_return.get("actuals") or {}
        fr_wages_pre = int(fr_act_pre.get("fed_wages_minor") or 0)
        fr_agi_pre = int(fr_act_pre.get("fed_agi_minor") or 0)
        fr_401k_pre = int(fr_act_pre.get("w2_pretax_401k_minor") or 0)
        fr_hsa_pre = int(fr_act_pre.get("w2_pretax_hsa_minor") or 0)
        if fr_agi_pre > 0 or fr_wages_pre > 0:
            # Box 1 wages / AGI are already post-pretax; add back pretax 401k/HSA so evaluate_tax_core lands on exact fed_agi
            base_pre = fr_agi_pre if fr_agi_pre > 0 else fr_wages_pre
            core_annual_401k = fr_401k_pre
            core_annual_hsa = fr_hsa_pre
            core_annual_w2_gross = base_pre + fr_401k_pre + fr_hsa_pre
        if int(fr_act_pre.get("fed_withheld_minor") or 0) > 0:
            core_proj_fed_withheld = int(fr_act_pre["fed_withheld_minor"])
        if int(fr_act_pre.get("ca_withheld_minor") or 0) > 0:
            core_proj_state_withheld = int(fr_act_pre["ca_withheld_minor"])
        if int(fr_act_pre.get("fed_deduction_minor") or 0) > core_itemized_deductions:
            core_itemized_deductions = int(fr_act_pre["fed_deduction_minor"])

    medicare_base = max(0, core_annual_w2_gross - annual_health_fsa)
    remaining_paychecks_est = max(remaining_paychecks_list) if remaining_paychecks_list else 12

    from app.services.tax_intelligence import (
        build_document_carryover_checklist,
        build_yoy_comparison,
        evaluate_tax_core,
    )

    core = evaluate_tax_core(
        tax_year=tax_year,
        filing_status=filing_status,
        state_code=state_code,
        fed_table=fed_table,
        state_rule=state_rule,
        is_non_us=is_non_us,
        hsa_nonconforming=hsa_nonconforming,
        dependents_count=int(prof.dependents_count or 0),
        annual_w2_gross=core_annual_w2_gross,
        base_other_income_minor=int(prof.other_income_minor or 0),
        qualified_dividends_minor=int(getattr(prof, "qualified_dividends_minor", 0) or 0),
        long_term_cap_gains_minor=int(getattr(prof, "long_term_cap_gains_minor", 0) or 0),
        short_term_cap_gains_minor=int(getattr(prof, "short_term_cap_gains_minor", 0) or 0),
        interest_income_minor=int(getattr(prof, "interest_income_minor", 0) or 0),
        capital_loss_carryover_minor=int(getattr(prof, "capital_loss_carryover_minor", 0) or 0),
        annual_401k=core_annual_401k,
        annual_hsa=core_annual_hsa,
        annual_hsa_er_seed=annual_hsa_er_seed,
        annual_health_fsa=annual_health_fsa,
        itemized_deductions_minor=core_itemized_deductions,
        mortgage_interest_minor=int(getattr(prof, "mortgage_interest_minor", 0) or 0),
        property_tax_minor=int(getattr(prof, "property_tax_minor", 0) or 0),
        charitable_contributions_minor=int(getattr(prof, "charitable_contributions_minor", 0) or 0),
        proj_fed_withheld_base=core_proj_fed_withheld,
        proj_state_withheld=core_proj_state_withheld,
        quarterly_payments_made_minor=int(prof.quarterly_payments_made_minor or 0),
        ss_liability=ss_liability,
        medicare_base=medicare_base,
        annual_medicare_withheld=annual_medicare_withheld,
        annual_ss_withheld=annual_ss_withheld,
        prof_prior_fed_tax=int(prof.prior_year_fed_tax_minor or 0),
        prof_prior_state_tax=int(prof.prior_year_ca_tax_minor or 0),
        prior_filed_return=prior_filed_return,
        ytd_rsu_bonus_minor=ytd_rsu_bonus_minor,
        remaining_paychecks_est=remaining_paychecks_est,
    )

    annualized_gross = core["annualized_gross"]
    pretax_fed = core["pretax_fed"]
    pretax_state = core["pretax_state"]
    fed_agi = core["fed_agi"]
    state_agi = core["state_agi"]
    fed_deduction = core["fed_deduction"]
    fed_taxable = core["fed_taxable"]
    state_taxable = core["state_taxable"]
    fed_liability = core["fed_liability"]
    state_liability = core["state_liability"]
    total_liability = core["total_liability"]
    proj_fed_withheld = core["proj_fed_withheld"]
    proj_state_withheld = core["proj_state_withheld"]
    proj_total_withheld = core["proj_total_withheld"]
    net_balance_due = core["net_balance_due"]
    safe_harbor_target = core["safe_harbor_target"]
    safe_harbor_gap = core["safe_harbor_gap"]
    quarterly_schedule = core["quarterly_schedule"]
    medicare_liability = core["medicare_liability"]
    additional_medicare = core["additional_medicare"]
    fica_total_liability = core["fica_total_liability"]
    fica_total_withheld = core["fica_total_withheld"]
    fed_taxes_paid = core["fed_taxes_paid"]
    fed_balance_due = core["fed_balance_due"]
    state_balance_due = core["state_balance_due"]

    stub_years_cond = PaystubSnapshot.household_id == ctx.household_id
    if scope == "mine":
        stub_years_cond = and_(stub_years_cond, PaystubSnapshot.partner_user_id == ctx.user_id)
    elif scope == "partner":
        stub_years_cond = and_(stub_years_cond, PaystubSnapshot.partner_user_id != ctx.user_id)
    paystub_years = {int(y) for y in db.scalars(select(PaystubSnapshot.tax_year).where(stub_years_cond).distinct()) if y}
    cur_yr = date.today().year
    available_tax_years = sorted(
        {cur_yr - 1, cur_yr, tax_year} | {int(r["tax_year"]) for r in all_filed_returns} | paystub_years,
        reverse=True,
    )

    missing: list[str] = []
    if not latest_by_partner and core["other_income_total"] == 0 and filed_return is None:
        missing.append("paystub_or_income")
    tax_status = "needs_setup" if missing else "ready"
    data_source = "paystubs" if latest_by_partner else ("filed_return" if filed_return is not None else "profile")

    today_iso = date.today().isoformat()
    next_due_date = next(
        (q["due_date"] for q in quarterly_schedule if q["due_date"] >= today_iso),
        f"{tax_year + 1}-01-15",
    )
    fed_eff_denom = fed_agi if fed_agi > 0 else annualized_gross
    state_eff_denom = state_agi if state_agi > 0 else fed_eff_denom
    fed_rate_bps = (
        int((Decimal(fed_liability) * Decimal("10000") / Decimal(fed_eff_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if fed_eff_denom > 0
        else 0
    )
    state_rate_bps = (
        int((Decimal(state_liability) * Decimal("10000") / Decimal(state_eff_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if state_eff_denom > 0
        else 0
    )

    if filed_return is not None and not latest_by_partner:
        actuals = filed_return.get("actuals") or {}
        annualized_gross = int(actuals.get("fed_wages_minor") or actuals.get("fed_agi_minor") or 0)
        fed_agi = int(actuals.get("fed_agi_minor") or 0)
        fed_taxable = int(actuals.get("fed_taxable_income_minor") or 0)
        state_taxable = int(actuals.get("ca_taxable_income_minor") or 0)
        fed_liability = int(actuals.get("fed_total_tax_minor") or 0)
        state_liability = int(actuals.get("ca_total_tax_minor") or 0)
        total_liability = fed_liability + state_liability
        proj_fed_withheld = int(actuals.get("fed_withheld_minor") or 0)
        fed_est_paid = int(actuals.get("fed_estimated_paid_minor") or 0)
        fed_taxes_paid = proj_fed_withheld + fed_est_paid + prof.quarterly_payments_made_minor
        proj_state_withheld = int(actuals.get("ca_withheld_minor") or 0)
        proj_total_withheld = proj_fed_withheld + proj_state_withheld

        f_owed = int(actuals.get("fed_owed_minor") or 0)
        f_refund = int(actuals.get("fed_refund_minor") or 0)
        c_owed = int(actuals.get("ca_owed_minor") or 0)
        c_refund = int(actuals.get("ca_refund_minor") or 0)
        if f_owed or f_refund or c_owed or c_refund:
            fed_balance_due = (f_owed - f_refund) if (f_owed or f_refund) else (fed_liability - fed_taxes_paid)
            state_balance_due = (c_owed - c_refund) if (c_owed or c_refund) else (state_liability - proj_state_withheld)
            net_balance_due = fed_balance_due + state_balance_due
            # Reconcile fed_taxes_paid so Balance Due never contradicts (Estimated Tax - Taxes Paid)
            if (f_owed or f_refund) and fed_liability > 0:
                reconciled_fed_paid = max(0, fed_liability - fed_balance_due)
                if reconciled_fed_paid != fed_taxes_paid:
                    fed_taxes_paid = reconciled_fed_paid
                    if proj_fed_withheld == 0:
                        proj_fed_withheld = reconciled_fed_paid
                        proj_total_withheld = proj_fed_withheld + proj_state_withheld
        else:
            fed_balance_due = fed_liability - fed_taxes_paid
            state_balance_due = state_liability - proj_state_withheld
            net_balance_due = total_liability - (fed_taxes_paid + proj_state_withheld)

        fr_denom = fed_agi if fed_agi > 0 else annualized_gross
        if int(actuals.get("fed_effective_rate_bps") or 0) > 0:
            fed_rate_bps = int(actuals["fed_effective_rate_bps"])
        elif fr_denom > 0:
            fed_rate_bps = int((Decimal(fed_liability) * Decimal("10000") / Decimal(fr_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if int(actuals.get("ca_effective_rate_bps") or 0) > 0:
            state_rate_bps = int(actuals["ca_effective_rate_bps"])
        elif fr_denom > 0:
            state_rate_bps = int((Decimal(state_liability) * Decimal("10000") / Decimal(fr_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

    if filed_return is not None and not latest_by_partner:
        income_breakdown = {
            "included_paystubs": [],
            "superseded_paystubs": [],
            "other_income_minor": prof.other_income_minor,
            "w2_gross_total_minor": 0,
            "total_gross_minor": annualized_gross,
            "pretax_fed_minor": 0,
            "pretax_state_minor": 0,
            "fed_deduction_minor": 0,
            "fed_deduction_type": "standard",
            "selection_rule": "Derived from filed tax return actuals",
        }
    else:
        income_breakdown = {
            "included_paystubs": included_paystubs_breakdown,
            "superseded_paystubs": superseded_paystubs_breakdown,
            "other_income_minor": core["other_income_total"],
            "w2_gross_total_minor": annual_w2_gross,
            "total_gross_minor": annualized_gross,
            "pretax_fed_minor": pretax_fed,
            "pretax_state_minor": pretax_state,
            "fed_deduction_minor": fed_deduction,
            "fed_deduction_type": core["deduction_summary"]["fed_chosen_type"],
            "selection_rule": "Latest YTD summary per partner for the selected tax year",
        }

    base_hsa_limit = (
        fed_table.hsa_family_limit_minor if filing_status == "mfj" else fed_table.hsa_individual_limit_minor
    )
    catchup_55_plus = (
        100_000 * partners_55_plus if filing_status == "mfj" else (100_000 if partners_55_plus > 0 else 0)
    )
    total_hsa_minor = annual_hsa + annual_hsa_er_seed
    hsa_limit_minor = base_hsa_limit + catchup_55_plus
    hsa_remaining_minor = max(0, hsa_limit_minor - total_hsa_minor)
    tax_advantaged_utilization = {
        "tax_year": tax_year,
        "per_partner": partner_util_list,
        "household_hsa": {
            "total_hsa_minor": total_hsa_minor,
            "hsa_ee_minor": annual_hsa,
            "hsa_er_seed_minor": annual_hsa_er_seed,
            "hsa_limit_minor": hsa_limit_minor,
            "hsa_remaining_minor": hsa_remaining_minor,
            "hsa_maxed": bool(total_hsa_minor >= hsa_limit_minor),
        },
        "health_fsa_minor": annual_health_fsa,
    }

    yoy_comparison = build_yoy_comparison(
        tax_year=tax_year,
        prior_filed_return=prior_filed_return,
        cur_agi=fed_agi,
        cur_fed_tax=fed_liability,
        cur_state_tax=state_liability,
        cur_total_tax=total_liability,
        cur_fed_eff_bps=fed_rate_bps,
    )
    document_carryover_checklist = build_document_carryover_checklist(
        db,
        ctx,
        scope=scope,
        tax_year=tax_year,
        prior_filed_return=prior_filed_return,
        current_stubs=list(latest_by_partner.values()),
    )

    result = {
        "status": tax_status,
        "data_source": data_source,
        "missing": missing,
        "tax_year": tax_year,
        "tax_table_year": fed_table.tax_year,
        "tax_table_citation": fed_table.source_citation,
        "tax_table_is_fallback": fed_table.is_fallback,
        "tax_regime": "non_us" if is_non_us else "us",
        "filing_status": filing_status,
        "filing_status_label": filing_label,
        "filing_status_short": filing_short,
        "state_code": state_code,
        "state_name": state_rule.name,
        "state_agency": state_rule.agency,
        "state_tax_type": state_rule.tax_type,
        "hsa_state_nonconforming": hsa_nonconforming,
        "annualized_gross_minor": annualized_gross,
        "pretax_deductions_minor": pretax_fed,
        "pretax_401k_minor": annual_401k,
        "pretax_hsa_minor": annual_hsa,
        "hsa_er_seed_minor": annual_hsa_er_seed,
        "pretax_health_fsa_minor": annual_health_fsa,
        "employer_401k_match_minor": annual_employer_401k_match,
        "aftertax_401k_minor": annual_aftertax_401k,
        "agi_minor": fed_agi,
        "fed_taxable_income_minor": fed_taxable,
        "state_taxable_income_minor": state_taxable,
        "ca_taxable_income_minor": state_taxable,
        "fed_regular_tax_minor": core["fed_regular_tax_minor"],
        "fed_ltcg_tax_minor": core["fed_ltcg_tax_minor"],
        "niit_minor": core["niit_minor"],
        "nii_minor": core["nii_minor"],
        "preferential_income_minor": core["preferential_income_minor"],
        "unused_cap_loss_carryover_minor": core["unused_cap_loss_carryover_minor"],
        "schedule_2_total_minor": core["schedule_2_total_minor"],
        "additional_medicare_withheld_credit_minor": core["additional_medicare_withheld_credit_minor"],
        "fed_liability_minor": fed_liability,
        "state_liability_minor": state_liability,
        "ca_liability_minor": state_liability,
        "total_liability_minor": total_liability,
        "ss_liability_minor": ss_liability,
        "medicare_liability_minor": medicare_liability,
        "additional_medicare_minor": additional_medicare,
        "ca_vpdi_withheld_minor": annual_ca_vpdi_withheld,
        "fica_total_withheld_minor": fica_total_withheld,
        "fica_total_liability_minor": fica_total_liability,
        "projected_fed_withheld_minor": proj_fed_withheld,
        "projected_state_withheld_minor": proj_state_withheld,
        "projected_ca_withheld_minor": proj_state_withheld,
        "projected_total_withheld_minor": proj_total_withheld,
        "net_balance_due_minor": net_balance_due,
        "prior_year_source": core["prior_year_source"],
        "safe_harbor_target_minor": safe_harbor_target,
        "safe_harbor_gap_minor": safe_harbor_gap,
        "federal_safe_harbor": core["federal_safe_harbor"],
        "state_safe_harbor": core["state_safe_harbor"],
        "quarterly_schedule": quarterly_schedule,
        "deduction_summary": core["deduction_summary"],
        "marginal_rates": core["marginal_rates"],
        "cliff_radar": core["cliff_radar"],
        "form_trace": core["form_trace"],
        "yoy_comparison": yoy_comparison,
        "document_carryover_checklist": document_carryover_checklist,
        "diagnostics": core["diagnostics"],
        "federal": {
            "label": "Non-US (Exempt)" if is_non_us else "Federal",
            "period_label": f"Jan {tax_year} - Dec {tax_year}",
            "taxable_income_minor": fed_taxable,
            "estimated_tax_minor": fed_liability,
            "taxes_paid_minor": fed_taxes_paid,
            "effective_rate_bps": fed_rate_bps,
            "balance_due_minor": fed_balance_due,
            "next_due_date": next_due_date,
        },
        "state": {
            "label": "State",
            "state_code": state_code,
            "state_name": state_rule.name,
            "agency": state_rule.agency,
            "tax_type": state_rule.tax_type,
            "period_label": f"Jan {tax_year} - Dec {tax_year}",
            "taxable_income_minor": state_taxable,
            "estimated_tax_minor": state_liability,
            "taxes_paid_minor": proj_state_withheld,
            "effective_rate_bps": state_rate_bps,
            "balance_due_minor": state_balance_due,
            "next_due_date": next_due_date,
        },
        "filed_return": filed_return,
        "available_tax_years": available_tax_years,
        "income_breakdown": income_breakdown,
        "tax_advantaged_utilization": tax_advantaged_utilization,
    }
    from app.services.finance_invariants import log_invariant_violations, validate_tax_estimate_invariants

    log_invariant_violations("tax", validate_tax_estimate_invariants(result))
    if _include_reconciliation:
        tax_src_count = len(latest_by_partner) if latest_by_partner else (1 if (filed_return or annualized_gross > 0) else 0)
        return _attach_tax_reconciliation(result, db, ctx, tax_year, scope, tax_src_count)
    return result


def _attach_tax_reconciliation(
    result: dict[str, Any],
    db: Session,
    ctx: ViewerContext,
    tax_year: int,
    scope: ScopeType,
    tax_source_count: int,
) -> dict[str, Any]:
    try:
        from app.services.income_reconciliation import reconcile_income_sources

        result["income_reconciliation"] = reconcile_income_sources(
            db,
            ctx,
            scope=scope,
            tax_year=tax_year,
            tax_annual_gross_minor=int(result.get("annualized_gross_minor") or 0),
            tax_source_count=tax_source_count,
            tax_data_source=str(result.get("data_source") or "estimate"),
        )
    except Exception:
        pass
    return result


def simulate_tax_scenario(
    db: Session,
    ctx: ViewerContext,
    *,
    tax_year: int = 2026,
    scope: ScopeType = "household",
    scenario_deltas: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Zero-DB-mutation What-If tax scenario simulator sharing evaluate_tax_core with compute_tax_estimate."""
    from app.services.tax_intelligence import evaluate_tax_core

    d = scenario_deltas or {}
    delta_ord = int(d.get("delta_ordinary_income_minor") or 0)
    delta_ltcg = int(d.get("delta_ltcg_minor") or 0)
    delta_qdiv = int(d.get("delta_qualified_dividends_minor") or 0)
    delta_401k = int(d.get("delta_pretax_401k_minor") or 0)
    delta_hsa = int(d.get("delta_pretax_hsa_minor") or 0)
    delta_charity = int(d.get("delta_charitable_minor") or 0)
    delta_roth = int(d.get("delta_roth_conversion_minor") or 0)
    delta_wh = int(d.get("delta_withholding_minor") or 0)

    baseline = _compute_tax_estimate_uncached(db, ctx, tax_year, scope, _include_reconciliation=False)
    prof = get_or_create_tax_profile(db, ctx.household_id, tax_year)
    filing_status = normalize_filing_status(prof.filing_status, default="mfj")
    state_code = normalize_tax_state(prof.state, default="CA")
    is_non_us = filing_status == "non_us"
    state_rule = US_STATE_TAX_RULES[state_code]
    fed_table = get_federal_tax_table(tax_year)
    hsa_nonconforming = (not is_non_us) and (not state_rule.hsa_conforms) and state_rule.tax_type != "none"

    all_filed_returns = list_filed_tax_returns(db, ctx, scope)
    prior_filed_return = next((r for r in all_filed_returns if int(r["tax_year"]) == tax_year - 1), None)

    w2_gross = int((baseline.get("income_breakdown") or {}).get("w2_gross_total_minor") or 0)
    base_fed_wh = int(baseline["projected_fed_withheld_minor"]) - int(baseline.get("additional_medicare_withheld_credit_minor") or 0)
    base_st_wh = int(baseline["projected_state_withheld_minor"])
    base_med_base = max(0, w2_gross - int(baseline.get("pretax_health_fsa_minor") or 0))
    base_med_wh = int(baseline["fica_total_withheld_minor"]) - max(0, int(baseline["fica_total_withheld_minor"]) - int(baseline["medicare_liability_minor"]) - int(baseline.get("additional_medicare_withheld_credit_minor") or 0))
    base_ss_wh = max(0, int(baseline["fica_total_withheld_minor"]) - base_med_wh)

    scen_core = evaluate_tax_core(
        tax_year=tax_year,
        filing_status=filing_status,
        state_code=state_code,
        fed_table=fed_table,
        state_rule=state_rule,
        is_non_us=is_non_us,
        hsa_nonconforming=hsa_nonconforming,
        dependents_count=int(prof.dependents_count or 0),
        annual_w2_gross=max(0, w2_gross + delta_ord),
        base_other_income_minor=int(prof.other_income_minor or 0),
        qualified_dividends_minor=max(0, int(getattr(prof, "qualified_dividends_minor", 0) or 0) + delta_qdiv),
        long_term_cap_gains_minor=int(getattr(prof, "long_term_cap_gains_minor", 0) or 0) + delta_ltcg,
        short_term_cap_gains_minor=int(getattr(prof, "short_term_cap_gains_minor", 0) or 0),
        interest_income_minor=int(getattr(prof, "interest_income_minor", 0) or 0),
        capital_loss_carryover_minor=int(getattr(prof, "capital_loss_carryover_minor", 0) or 0),
        annual_401k=max(0, int(baseline.get("pretax_401k_minor") or 0) + delta_401k),
        annual_hsa=max(0, int(baseline.get("pretax_hsa_minor") or 0) + delta_hsa),
        annual_hsa_er_seed=int(baseline.get("hsa_er_seed_minor") or 0),
        annual_health_fsa=int(baseline.get("pretax_health_fsa_minor") or 0),
        itemized_deductions_minor=max(0, int(prof.itemized_deductions_minor or 0) + delta_charity),
        mortgage_interest_minor=int(getattr(prof, "mortgage_interest_minor", 0) or 0),
        property_tax_minor=int(getattr(prof, "property_tax_minor", 0) or 0),
        charitable_contributions_minor=max(0, int(getattr(prof, "charitable_contributions_minor", 0) or 0) + delta_charity),
        proj_fed_withheld_base=max(0, base_fed_wh + delta_wh),
        proj_state_withheld=base_st_wh,
        quarterly_payments_made_minor=int(prof.quarterly_payments_made_minor or 0),
        ss_liability=int(baseline.get("ss_liability_minor") or 0),
        medicare_base=max(0, base_med_base + delta_ord),
        annual_medicare_withheld=base_med_wh,
        annual_ss_withheld=base_ss_wh,
        prof_prior_fed_tax=int(prof.prior_year_fed_tax_minor or 0),
        prof_prior_state_tax=int(prof.prior_year_ca_tax_minor or 0),
        prior_filed_return=prior_filed_return,
        extra_ordinary_income_minor=max(0, delta_roth),
    )

    scen_agi = scen_core["fed_agi"]
    scen_eff_denom = scen_agi if scen_agi > 0 else scen_core["annualized_gross"]
    scen_tot_eff_bps = (
        int((Decimal(scen_core["total_liability"]) * Decimal("10000") / Decimal(scen_eff_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if scen_eff_denom > 0
        else 0
    )
    base_agi = int(baseline["agi_minor"] or 0)
    base_eff_denom = base_agi if base_agi > 0 else int(baseline["annualized_gross_minor"] or 0)
    base_tot_eff_bps = (
        int((Decimal(baseline["total_liability_minor"]) * Decimal("10000") / Decimal(base_eff_denom)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if base_eff_denom > 0
        else 0
    )

    fed_delta = scen_core["fed_liability"] - int(baseline["fed_liability_minor"])
    st_delta = scen_core["state_liability"] - int(baseline["state_liability_minor"])
    niit_delta = scen_core["niit_minor"] - int(baseline.get("niit_minor") or 0)
    tot_delta = scen_core["total_liability"] - int(baseline["total_liability_minor"])
    net_bal_delta = scen_core["net_balance_due"] - int(baseline["net_balance_due_minor"])
    base_marg = int((baseline.get("marginal_rates") or {}).get("combined_ordinary_marginal_bps") or 0)
    scen_marg = int(scen_core["marginal_rates"]["combined_ordinary_marginal_bps"])

    income_or_ded_change = abs(delta_ord + delta_ltcg + delta_qdiv + delta_roth - delta_401k - delta_hsa - delta_charity)
    eff_marg_on_delta_bps = (
        int((Decimal(abs(tot_delta)) * Decimal("10000") / Decimal(income_or_ded_change)).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        if income_or_ded_change > 0
        else 0
    )

    base_triggered = {c["id"] for c in (baseline.get("cliff_radar") or []) if c.get("status") == "triggered"}
    newly_triggered_cliffs = [
        c for c in scen_core["cliff_radar"] if c.get("status") == "triggered" and c["id"] not in base_triggered
    ]

    return {
        "tax_year": tax_year,
        "scope": scope,
        "baseline": {
            "agi_minor": base_agi,
            "fed_liability_minor": int(baseline["fed_liability_minor"]),
            "state_liability_minor": int(baseline["state_liability_minor"]),
            "niit_minor": int(baseline.get("niit_minor") or 0),
            "total_liability_minor": int(baseline["total_liability_minor"]),
            "net_balance_due_minor": int(baseline["net_balance_due_minor"]),
            "effective_rate_bps": base_tot_eff_bps,
            "combined_ordinary_marginal_bps": base_marg,
            "deduction_summary": baseline.get("deduction_summary"),
            "marginal_rates": baseline.get("marginal_rates"),
        },
        "scenario": {
            "agi_minor": scen_agi,
            "fed_liability_minor": scen_core["fed_liability"],
            "state_liability_minor": scen_core["state_liability"],
            "niit_minor": scen_core["niit_minor"],
            "total_liability_minor": scen_core["total_liability"],
            "net_balance_due_minor": scen_core["net_balance_due"],
            "effective_rate_bps": scen_tot_eff_bps,
            "combined_ordinary_marginal_bps": scen_marg,
            "deduction_summary": scen_core["deduction_summary"],
            "marginal_rates": scen_core["marginal_rates"],
        },
        "deltas": {
            "fed_tax_delta_minor": fed_delta,
            "state_tax_delta_minor": st_delta,
            "niit_delta_minor": niit_delta,
            "total_tax_delta_minor": tot_delta,
            "net_balance_delta_minor": net_bal_delta,
            "effective_rate_delta_bps": scen_tot_eff_bps - base_tot_eff_bps,
            "marginal_rate_delta_bps": scen_marg - base_marg,
            "effective_marginal_rate_on_delta_bps": eff_marg_on_delta_bps,
        },
        "newly_triggered_cliffs": newly_triggered_cliffs,
    }
