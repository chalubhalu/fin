"""Multi-state (all 50 US states + DC + NONE) and year-versioned federal tax tables & calculators."""

from __future__ import annotations

import json
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
from functools import lru_cache
from pathlib import Path
from typing import Any

VALID_FILING_STATUSES: tuple[str, ...] = ("single", "mfj", "mfs", "hoh", "non_us")

FILING_STATUS_LABELS: dict[str, str] = {
    "single": "Single",
    "mfj": "Married Filing Jointly",
    "mfs": "Married Filing Separately",
    "hoh": "Head of Household",
    "non_us": "Non-US / Exempt",
}

FILING_STATUS_SHORT: dict[str, str] = {
    "single": "Single",
    "mfj": "MFJ",
    "mfs": "MFS",
    "hoh": "HOH",
    "non_us": "Non-US",
}

Brackets = list[tuple[int | None, Decimal]]

TAX_TABLES_DIR = Path(__file__).resolve().parent.parent / "data" / "tax_tables"


@dataclass(frozen=True)
class FederalTaxTable:
    """Year-versioned federal IRS brackets, standard deductions, and thresholds."""

    tax_year: int
    source_citation: str
    standard_deduction_minor: dict[str, int]
    brackets: dict[str, Brackets]
    hsa_individual_limit_minor: int
    hsa_family_limit_minor: int
    ctc_phaseout_threshold_minor: dict[str, int]
    addl_medicare_threshold_minor: dict[str, int]
    safe_harbor_110_agi_threshold_minor: dict[str, int]
    ltcg_brackets: dict[str, Brackets]
    niit_threshold_minor: dict[str, int]
    salt_cap: dict[str, Any]
    is_fallback: bool = False


def list_available_tax_years() -> list[int]:
    """Return sorted list of available JSON tax year tables."""
    if not TAX_TABLES_DIR.exists():
        return []
    years: list[int] = []
    for path in TAX_TABLES_DIR.glob("*.json"):
        if path.stem.isdigit():
            years.append(int(path.stem))
    return sorted(years)


def _load_federal_tax_table_file(path: Path, *, is_fallback: bool) -> FederalTaxTable:
    raw = json.loads(path.read_text(encoding="utf-8"))
    brackets: dict[str, Brackets] = {}
    for status, rows in raw["brackets"].items():
        brackets[status] = [(int(cap) if cap is not None else None, Decimal(str(rate))) for cap, rate in rows]
    std_ded = {str(k): int(v) for k, v in raw["standard_deduction_minor"].items()}
    hsa = raw.get("hsa_limits_minor", {})
    ltcg_brackets: dict[str, Brackets] = {}
    for status, rows in (raw.get("ltcg_brackets") or {}).items():
        ltcg_brackets[status] = [(int(cap) if cap is not None else None, Decimal(str(rate))) for cap, rate in rows]
    niit_thresh = {
        str(k): int(v)
        for k, v in (
            raw.get("niit_threshold_minor")
            or {"mfj": 25_000_000, "single": 20_000_000, "hoh": 20_000_000, "mfs": 12_500_000, "non_us": 0}
        ).items()
    }
    salt_cap_raw = raw.get("salt_cap") or {
        "base_minor": 4_040_000,
        "mfs_base_minor": 2_020_000,
        "phaseout_start_minor": 50_500_000,
        "mfs_phaseout_start_minor": 25_250_000,
        "phaseout_rate": "0.30",
        "floor_minor": 1_000_000,
        "mfs_floor_minor": 500_000,
    }
    return FederalTaxTable(
        tax_year=int(raw["tax_year"]),
        source_citation=str(raw["source_citation"]),
        standard_deduction_minor=std_ded,
        brackets=brackets,
        hsa_individual_limit_minor=int(hsa.get("individual", 440_000)),
        hsa_family_limit_minor=int(hsa.get("family", 875_000)),
        ctc_phaseout_threshold_minor={str(k): int(v) for k, v in raw["ctc_phaseout_threshold_minor"].items()},
        addl_medicare_threshold_minor={str(k): int(v) for k, v in raw["addl_medicare_threshold_minor"].items()},
        safe_harbor_110_agi_threshold_minor={
            str(k): int(v) for k, v in raw["safe_harbor_110_agi_threshold_minor"].items()
        },
        ltcg_brackets=ltcg_brackets,
        niit_threshold_minor=niit_thresh,
        salt_cap=dict(salt_cap_raw),
        is_fallback=is_fallback,
    )


@lru_cache(maxsize=16)
def get_federal_tax_table(tax_year: int) -> FederalTaxTable:
    """Load exact IRS federal tax tables for `tax_year`, falling back to latest available year."""
    exact_path = TAX_TABLES_DIR / f"{int(tax_year)}.json"
    if exact_path.exists():
        return _load_federal_tax_table_file(exact_path, is_fallback=False)
    years = list_available_tax_years()
    if not years:
        raise RuntimeError(f"No federal tax table JSON files found in {TAX_TABLES_DIR}")
    prior = [y for y in years if y <= int(tax_year)]
    chosen_year = prior[-1] if prior else years[-1]
    return _load_federal_tax_table_file(TAX_TABLES_DIR / f"{chosen_year}.json", is_fallback=True)


_DEFAULT_2026_TABLE = get_federal_tax_table(2026)

# 2026 Federal standard deductions (minor units) per IRS Rev. Proc. 2025-32
FED_STD_DEDUCTION_MINOR: dict[str, int] = dict(_DEFAULT_2026_TABLE.standard_deduction_minor)

# 2026 Federal progressive brackets (minor units) per IRS Rev. Proc. 2025-32
FED_BRACKETS: dict[str, Brackets] = {k: list(v) for k, v in _DEFAULT_2026_TABLE.brackets.items()}

CTC_PHASEOUT_THRESHOLD_MINOR: dict[str, int] = dict(_DEFAULT_2026_TABLE.ctc_phaseout_threshold_minor)

ADDL_MEDICARE_THRESHOLD_MINOR: dict[str, int] = dict(_DEFAULT_2026_TABLE.addl_medicare_threshold_minor)

SAFE_HARBOR_110_AGI_THRESHOLD_MINOR: dict[str, int] = dict(_DEFAULT_2026_TABLE.safe_harbor_110_agi_threshold_minor)

HSA_FAMILY_LIMIT_MINOR = _DEFAULT_2026_TABLE.hsa_family_limit_minor
HSA_INDIVIDUAL_LIMIT_MINOR = _DEFAULT_2026_TABLE.hsa_individual_limit_minor


def normalize_filing_status(value: str | None, default: str = "mfj") -> str:
    raw = (value or "").strip().lower()
    if raw in VALID_FILING_STATUSES:
        return raw
    return default


def normalize_tax_state(value: str | None, default: str = "CA") -> str:
    raw = (value or "").strip().upper()
    if raw in US_STATE_TAX_RULES:
        return raw
    return default


def compute_progressive_tax(taxable_minor: int, brackets: Brackets) -> int:
    if taxable_minor <= 0 or not brackets:
        return 0
    tax = Decimal("0")
    prev_cap = 0
    for cap, rate in brackets:
        if cap is None or taxable_minor <= cap:
            tax += Decimal(taxable_minor - prev_cap) * rate
            break
        tax += Decimal(cap - prev_cap) * rate
        prev_cap = cap
    return int(tax.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def compute_ltcg_tax(
    ordinary_taxable_minor: int,
    preferential_minor: int,
    ltcg_brackets: Brackets,
) -> int:
    """IRS Qualified Dividends & Capital Gain Tax Worksheet: stack preferential income on top of ordinary taxable income."""
    pref = max(0, int(preferential_minor))
    if pref <= 0 or not ltcg_brackets:
        return 0
    cursor = max(0, int(ordinary_taxable_minor))
    remaining = pref
    tax = Decimal("0")
    for cap, rate in ltcg_brackets:
        if remaining <= 0:
            break
        if cap is None:
            tax += Decimal(remaining) * rate
            remaining = 0
            break
        if cursor >= cap:
            continue
        slice_amt = min(remaining, cap - cursor)
        if slice_amt > 0:
            tax += Decimal(slice_amt) * rate
            cursor += slice_amt
            remaining -= slice_amt
    return int(tax.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def compute_niit(nii_minor: int, magi_minor: int, threshold_minor: int) -> int:
    """Form 8960 Net Investment Income Tax: 3.8% * min(max(0, NII), max(0, MAGI - threshold))."""
    if threshold_minor <= 0:
        return 0
    taxable_nii = min(max(0, int(nii_minor)), max(0, int(magi_minor) - int(threshold_minor)))
    if taxable_nii <= 0:
        return 0
    return int((Decimal(taxable_nii) * Decimal("0.038")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def compute_salt_cap(filing_status: str, magi_minor: int, fed_table: FederalTaxTable) -> int:
    """OBBBA SALT cap with 30% MAGI phaseout down to statutory floor ($10k / $5k MFS)."""
    fs = normalize_filing_status(filing_status)
    if fs == "non_us":
        return 0
    sc = fed_table.salt_cap or {}
    is_mfs = fs == "mfs"
    base = int(sc.get("mfs_base_minor", 2_020_000) if is_mfs else sc.get("base_minor", 4_040_000))
    start = int(sc.get("mfs_phaseout_start_minor", 25_250_000) if is_mfs else sc.get("phaseout_start_minor", 50_500_000))
    floor = int(sc.get("mfs_floor_minor", 500_000) if is_mfs else sc.get("floor_minor", 1_000_000))
    rate = Decimal(str(sc.get("phaseout_rate", "0.30")))
    excess = max(0, int(magi_minor) - start)
    reduction = int((Decimal(excess) * rate).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)) if excess > 0 else 0
    return max(floor, base - reduction)


def compute_marginal_bracket_info(taxable_minor: int, brackets: Brackets) -> dict[str, Any]:
    """Return current marginal rate, bracket bounds, headroom to next bracket, and filled bracket ladder."""
    tx = max(0, int(taxable_minor))
    if not brackets:
        return {
            "marginal_rate_bps": 0,
            "bracket_floor_minor": 0,
            "bracket_ceiling_minor": None,
            "headroom_to_next_minor": None,
            "ladder": [],
        }

    ladder: list[dict[str, Any]] = []
    prev_cap = 0
    cur_rate_bps = int((brackets[0][1] * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
    cur_floor = 0
    cur_ceiling: int | None = brackets[0][0]
    found_current = False

    for idx, (cap, rate) in enumerate(brackets):
        rate_bps = int((rate * Decimal("10000")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
        width = (cap - prev_cap) if cap is not None else None
        if cap is None:
            filled = max(0, tx - prev_cap)
            is_cur = (not found_current) and (tx >= prev_cap or idx == len(brackets) - 1)
        else:
            filled = max(0, min(tx, cap) - prev_cap)
            is_cur = (not found_current) and (tx <= cap)
        if is_cur:
            found_current = True
            cur_rate_bps = rate_bps
            cur_floor = prev_cap
            cur_ceiling = cap
        ladder.append(
            {
                "rate_bps": rate_bps,
                "floor_minor": prev_cap,
                "ceiling_minor": cap,
                "filled_minor": filled,
                "width_minor": width,
                "is_current": is_cur,
            }
        )
        if cap is not None:
            prev_cap = cap

    headroom = max(0, cur_ceiling - tx) if cur_ceiling is not None else None
    return {
        "marginal_rate_bps": cur_rate_bps,
        "bracket_floor_minor": cur_floor,
        "bracket_ceiling_minor": cur_ceiling,
        "headroom_to_next_minor": headroom,
        "ladder": ladder,
    }


def _scale_brackets(single_brackets: Brackets, mult: int) -> Brackets:
    if mult == 1:
        return list(single_brackets)
    return [(cap * mult if cap is not None else None, rate) for cap, rate in single_brackets]


@dataclass(frozen=True)
class StateTaxRule:
    code: str
    name: str
    agency: str
    tax_type: str  # "none" | "flat" | "progressive"
    flat_rate: Decimal = Decimal("0")
    std_deduction_single_minor: int = 0
    std_deduction_mfj_minor: int = 0
    std_deduction_hoh_minor: int = 0
    brackets_single: tuple[tuple[int | None, Decimal], ...] = ()
    brackets_mfj: tuple[tuple[int | None, Decimal], ...] = ()
    brackets_hoh: tuple[tuple[int | None, Decimal], ...] = ()
    surtax_threshold_single_minor: int | None = None
    surtax_threshold_mfj_minor: int | None = None
    surtax_rate: Decimal = Decimal("0")
    hsa_conforms: bool = True
    has_sdi_vpdi: bool = False
    allows_federal_itemized: bool = False

    def std_deduction_for(self, filing_status: str) -> int:
        if filing_status == "non_us" or self.tax_type == "none":
            return 0
        if filing_status == "mfj":
            return self.std_deduction_mfj_minor
        if filing_status == "hoh":
            return self.std_deduction_hoh_minor or self.std_deduction_single_minor
        return self.std_deduction_single_minor

    def brackets_for(self, filing_status: str) -> Brackets:
        if self.tax_type == "none" or filing_status == "non_us":
            return []
        if self.tax_type == "flat":
            return [(None, self.flat_rate)]
        if filing_status == "mfj":
            if self.brackets_mfj:
                return list(self.brackets_mfj)
            return _scale_brackets(list(self.brackets_single), 2)
        if filing_status == "hoh" and self.brackets_hoh:
            return list(self.brackets_hoh)
        return list(self.brackets_single)

    def surtax_for(self, filing_status: str, taxable_minor: int) -> int:
        if self.surtax_rate <= 0 or taxable_minor <= 0:
            return 0
        threshold = self.surtax_threshold_mfj_minor if filing_status == "mfj" else self.surtax_threshold_single_minor
        if threshold is None or taxable_minor <= threshold:
            return 0
        return int(
            (Decimal(taxable_minor - threshold) * self.surtax_rate).quantize(
                Decimal("1"), rounding=ROUND_HALF_EVEN
            )
        )


def _none_rule(code: str, name: str, agency: str = "No State Income Tax") -> StateTaxRule:
    return StateTaxRule(code=code, name=name, agency=agency, tax_type="none")


def _flat_rule(
    code: str,
    name: str,
    agency: str,
    rate: str,
    *,
    std_single_minor: int = 0,
    std_mfj_minor: int | None = None,
    std_hoh_minor: int | None = None,
    surtax_threshold_single_minor: int | None = None,
    surtax_threshold_mfj_minor: int | None = None,
    surtax_rate: str = "0",
    hsa_conforms: bool = True,
    has_sdi_vpdi: bool = False,
) -> StateTaxRule:
    return StateTaxRule(
        code=code,
        name=name,
        agency=agency,
        tax_type="flat",
        flat_rate=Decimal(rate),
        std_deduction_single_minor=std_single_minor,
        std_deduction_mfj_minor=(std_mfj_minor if std_mfj_minor is not None else std_single_minor * 2),
        std_deduction_hoh_minor=(std_hoh_minor if std_hoh_minor is not None else std_single_minor),
        surtax_threshold_single_minor=surtax_threshold_single_minor,
        surtax_threshold_mfj_minor=surtax_threshold_mfj_minor,
        surtax_rate=Decimal(surtax_rate),
        hsa_conforms=hsa_conforms,
        has_sdi_vpdi=has_sdi_vpdi,
    )


def _conv_brackets(rows: list[tuple[int | None, str]]) -> tuple[tuple[int | None, Decimal], ...]:
    return tuple((cap, Decimal(rate)) for cap, rate in rows)


def _prog_rule(
    code: str,
    name: str,
    agency: str,
    *,
    std_single_minor: int,
    std_mfj_minor: int | None = None,
    std_hoh_minor: int | None = None,
    brackets_single: list[tuple[int | None, str]],
    brackets_mfj: list[tuple[int | None, str]] | None = None,
    brackets_hoh: list[tuple[int | None, str]] | None = None,
    surtax_threshold_single_minor: int | None = None,
    surtax_threshold_mfj_minor: int | None = None,
    surtax_rate: str = "0",
    hsa_conforms: bool = True,
    has_sdi_vpdi: bool = False,
    allows_federal_itemized: bool = True,
) -> StateTaxRule:
    return StateTaxRule(
        code=code,
        name=name,
        agency=agency,
        tax_type="progressive",
        std_deduction_single_minor=std_single_minor,
        std_deduction_mfj_minor=(std_mfj_minor if std_mfj_minor is not None else std_single_minor * 2),
        std_deduction_hoh_minor=(std_hoh_minor if std_hoh_minor is not None else int(std_single_minor * 1.5)),
        brackets_single=_conv_brackets(brackets_single),
        brackets_mfj=_conv_brackets(brackets_mfj) if brackets_mfj is not None else (),
        brackets_hoh=_conv_brackets(brackets_hoh) if brackets_hoh is not None else (),
        surtax_threshold_single_minor=surtax_threshold_single_minor,
        surtax_threshold_mfj_minor=surtax_threshold_mfj_minor,
        surtax_rate=Decimal(surtax_rate),
        hsa_conforms=hsa_conforms,
        has_sdi_vpdi=has_sdi_vpdi,
        allows_federal_itemized=allows_federal_itemized,
    )


# Exact 2026 CA brackets preserved to the cent for MFJ, plus Single/MFS/HOH parity
_CA_RULE = _prog_rule(
    "CA",
    "California",
    "CA FTB",
    std_single_minor=554_000,
    std_mfj_minor=1_108_000,
    std_hoh_minor=1_108_000,
    brackets_single=[
        (1_075_600, "0.01"),
        (2_549_900, "0.02"),
        (4_024_500, "0.04"),
        (5_586_600, "0.06"),
        (7_060_600, "0.08"),
        (36_065_900, "0.093"),
        (43_278_700, "0.103"),
        (72_131_400, "0.113"),
        (None, "0.123"),
    ],
    brackets_mfj=[
        (2_151_200, "0.01"),
        (5_099_800, "0.02"),
        (8_049_000, "0.04"),
        (11_173_200, "0.06"),
        (14_121_200, "0.08"),
        (72_131_800, "0.093"),
        (86_557_400, "0.103"),
        (144_262_800, "0.113"),
        (None, "0.123"),
    ],
    surtax_threshold_single_minor=100_000_000,
    surtax_threshold_mfj_minor=100_000_000,
    surtax_rate="0.01",  # CA Mental Health Services Act 1% over $1M
    hsa_conforms=False,
    has_sdi_vpdi=True,
    allows_federal_itemized=True,
)


US_STATE_TAX_RULES: dict[str, StateTaxRule] = {
    "NONE": _none_rule("NONE", "No State / Non-US", "No State Tax"),
    # No wage income tax states (9)
    "AK": _none_rule("AK", "Alaska"),
    "FL": _none_rule("FL", "Florida"),
    "NH": _none_rule("NH", "New Hampshire"),
    "NV": _none_rule("NV", "Nevada"),
    "SD": _none_rule("SD", "South Dakota"),
    "TN": _none_rule("TN", "Tennessee"),
    "TX": _none_rule("TX", "Texas"),
    "WA": _none_rule("WA", "Washington"),
    "WY": _none_rule("WY", "Wyoming"),
    # Flat-rate income tax states
    "AZ": _flat_rule("AZ", "Arizona", "AZ DOR", "0.025", std_single_minor=1_460_000, std_mfj_minor=2_920_000, std_hoh_minor=2_190_000),
    "CO": _flat_rule("CO", "Colorado", "CO DOR", "0.044", std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000),
    "GA": _flat_rule("GA", "Georgia", "GA DOR", "0.0539", std_single_minor=1_200_000, std_mfj_minor=2_400_000, std_hoh_minor=1_200_000),
    "IA": _flat_rule("IA", "Iowa", "IA DOR", "0.038", std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000),
    "ID": _flat_rule("ID", "Idaho", "ID STC", "0.05695", std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000),
    "IL": _flat_rule("IL", "Illinois", "IL DOR", "0.0495", std_single_minor=277_500, std_mfj_minor=555_000, std_hoh_minor=277_500),
    "IN": _flat_rule("IN", "Indiana", "IN DOR", "0.030", std_single_minor=100_000, std_mfj_minor=200_000, std_hoh_minor=100_000),
    "KY": _flat_rule("KY", "Kentucky", "KY DOR", "0.040", std_single_minor=327_000, std_mfj_minor=654_000, std_hoh_minor=327_000),
    "LA": _flat_rule("LA", "Louisiana", "LA LDR", "0.030", std_single_minor=1_250_000, std_mfj_minor=2_500_000, std_hoh_minor=2_500_000),
    "MA": _flat_rule(
        "MA",
        "Massachusetts",
        "MA DOR",
        "0.050",
        std_single_minor=440_000,
        std_mfj_minor=880_000,
        std_hoh_minor=680_000,
        surtax_threshold_single_minor=100_000_000,
        surtax_threshold_mfj_minor=100_000_000,
        surtax_rate="0.04",  # MA Fair Share 4% surtax above $1M
    ),
    "MI": _flat_rule("MI", "Michigan", "MI Treasury", "0.0425", std_single_minor=560_000, std_mfj_minor=1_120_000, std_hoh_minor=560_000),
    "MS": _flat_rule("MS", "Mississippi", "MS DOR", "0.044", std_single_minor=1_230_000, std_mfj_minor=2_460_000, std_hoh_minor=1_340_000),
    "NC": _flat_rule("NC", "North Carolina", "NC DOR", "0.0425", std_single_minor=1_275_000, std_mfj_minor=2_550_000, std_hoh_minor=1_912_500),
    "PA": _flat_rule("PA", "Pennsylvania", "PA DOR", "0.0307", std_single_minor=0, std_mfj_minor=0, std_hoh_minor=0),
    "UT": _flat_rule("UT", "Utah", "UT STC", "0.0455", std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000),
    # Progressive income tax states + DC
    "AL": _prog_rule(
        "AL", "Alabama", "AL DOR",
        std_single_minor=300_000, std_mfj_minor=850_000, std_hoh_minor=520_000,
        brackets_single=[(50_000, "0.02"), (300_000, "0.04"), (None, "0.05")],
        brackets_mfj=[(100_000, "0.02"), (600_000, "0.04"), (None, "0.05")],
    ),
    "AR": _prog_rule(
        "AR", "Arkansas", "AR DFA",
        std_single_minor=234_000, std_mfj_minor=468_000, std_hoh_minor=234_000,
        brackets_single=[(450_000, "0.02"), (900_000, "0.03"), (None, "0.039")],
    ),
    "CA": _CA_RULE,
    "CT": _prog_rule(
        "CT", "Connecticut", "CT DRS",
        std_single_minor=1_500_000, std_mfj_minor=2_400_000, std_hoh_minor=1_900_000,
        brackets_single=[(1_000_000, "0.02"), (5_000_000, "0.045"), (10_000_000, "0.055"), (20_000_000, "0.06"), (25_000_000, "0.065"), (50_000_000, "0.069"), (None, "0.0699")],
        brackets_mfj=[(2_000_000, "0.02"), (10_000_000, "0.045"), (20_000_000, "0.055"), (40_000_000, "0.06"), (50_000_000, "0.065"), (100_000_000, "0.069"), (None, "0.0699")],
    ),
    "DC": _prog_rule(
        "DC", "District of Columbia", "DC OTR",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(1_000_000, "0.04"), (4_000_000, "0.06"), (6_000_000, "0.065"), (25_000_000, "0.085"), (50_000_000, "0.0925"), (100_000_000, "0.0975"), (None, "0.1075")],
        brackets_mfj=[(1_000_000, "0.04"), (4_000_000, "0.06"), (6_000_000, "0.065"), (25_000_000, "0.085"), (50_000_000, "0.0925"), (100_000_000, "0.0975"), (None, "0.1075")],
    ),
    "DE": _prog_rule(
        "DE", "Delaware", "DE DOR",
        std_single_minor=325_000, std_mfj_minor=650_000, std_hoh_minor=325_000,
        brackets_single=[(200_000, "0.00"), (500_000, "0.022"), (1_000_000, "0.039"), (2_000_000, "0.048"), (2_500_000, "0.052"), (6_000_000, "0.0555"), (None, "0.066")],
        brackets_mfj=[(200_000, "0.00"), (500_000, "0.022"), (1_000_000, "0.039"), (2_000_000, "0.048"), (2_500_000, "0.052"), (6_000_000, "0.0555"), (None, "0.066")],
    ),
    "HI": _prog_rule(
        "HI", "Hawaii", "HI DOTAX",
        std_single_minor=440_000, std_mfj_minor=880_000, std_hoh_minor=642_400,
        brackets_single=[(240_000, "0.014"), (480_000, "0.032"), (960_000, "0.055"), (1_920_000, "0.068"), (3_600_000, "0.076"), (4_800_000, "0.079"), (15_000_000, "0.0825"), (20_000_000, "0.10"), (None, "0.11")],
        has_sdi_vpdi=True,
    ),
    "KS": _prog_rule(
        "KS", "Kansas", "KS DOR",
        std_single_minor=360_500, std_mfj_minor=824_000, std_hoh_minor=618_000,
        brackets_single=[(2_300_000, "0.052"), (None, "0.0558")],
        brackets_mfj=[(4_600_000, "0.052"), (None, "0.0558")],
    ),
    "MD": _prog_rule(
        "MD", "Maryland", "MD Comptroller",
        std_single_minor=270_000, std_mfj_minor=545_000, std_hoh_minor=270_000,
        brackets_single=[(100_000, "0.02"), (200_000, "0.03"), (300_000, "0.04"), (10_000_000, "0.0475"), (12_500_000, "0.05"), (15_000_000, "0.0525"), (25_000_000, "0.055"), (None, "0.0575")],
        brackets_mfj=[(100_000, "0.02"), (200_000, "0.03"), (300_000, "0.04"), (15_000_000, "0.0475"), (17_500_000, "0.05"), (22_500_000, "0.0525"), (30_000_000, "0.055"), (None, "0.0575")],
    ),
    "ME": _prog_rule(
        "ME", "Maine", "ME MRS",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(2_680_000, "0.058"), (6_345_000, "0.0675"), (None, "0.0715")],
    ),
    "MN": _prog_rule(
        "MN", "Minnesota", "MN DOR",
        std_single_minor=1_495_000, std_mfj_minor=2_990_000, std_hoh_minor=2_242_500,
        brackets_single=[(3_257_000, "0.0535"), (10_699_000, "0.068"), (19_863_000, "0.0785"), (None, "0.0985")],
        brackets_mfj=[(4_762_000, "0.0535"), (18_919_000, "0.068"), (33_041_000, "0.0785"), (None, "0.0985")],
    ),
    "MO": _prog_rule(
        "MO", "Missouri", "MO DOR",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(127_300, "0.00"), (254_600, "0.02"), (381_900, "0.025"), (509_200, "0.03"), (636_500, "0.035"), (763_800, "0.04"), (891_100, "0.045"), (None, "0.047")],
        brackets_mfj=[(127_300, "0.00"), (254_600, "0.02"), (381_900, "0.025"), (509_200, "0.03"), (636_500, "0.035"), (763_800, "0.04"), (891_100, "0.045"), (None, "0.047")],
    ),
    "MT": _prog_rule(
        "MT", "Montana", "MT DOR",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(2_050_000, "0.047"), (None, "0.059")],
        brackets_mfj=[(4_100_000, "0.047"), (None, "0.059")],
    ),
    "ND": _prog_rule(
        "ND", "North Dakota", "ND Tax",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(4_745_000, "0.00"), (23_660_000, "0.0195"), (None, "0.025")],
        brackets_mfj=[(7_932_500, "0.00"), (28_895_000, "0.0195"), (None, "0.025")],
    ),
    "NE": _prog_rule(
        "NE", "Nebraska", "NE DOR",
        std_single_minor=860_000, std_mfj_minor=1_720_000, std_hoh_minor=1_260_000,
        brackets_single=[(403_000, "0.0246"), (2_412_000, "0.0351"), (3_887_000, "0.0501"), (None, "0.052")],
    ),
    "NJ": _prog_rule(
        "NJ", "New Jersey", "NJ Taxation",
        std_single_minor=100_000, std_mfj_minor=200_000, std_hoh_minor=100_000,
        brackets_single=[(2_000_000, "0.014"), (3_500_000, "0.0175"), (4_000_000, "0.035"), (7_500_000, "0.05525"), (50_000_000, "0.0637"), (100_000_000, "0.0897"), (None, "0.1075")],
        brackets_mfj=[(2_000_000, "0.014"), (5_000_000, "0.0175"), (7_000_000, "0.0245"), (8_000_000, "0.035"), (15_000_000, "0.05525"), (50_000_000, "0.0637"), (100_000_000, "0.0897"), (None, "0.1075")],
        hsa_conforms=False,
        has_sdi_vpdi=True,
        allows_federal_itemized=False,
    ),
    "NM": _prog_rule(
        "NM", "New Mexico", "NM TRD",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(550_000, "0.015"), (1_650_000, "0.032"), (3_350_000, "0.043"), (21_000_000, "0.049"), (None, "0.059")],
        brackets_mfj=[(800_000, "0.015"), (2_500_000, "0.032"), (5_000_000, "0.043"), (31_500_000, "0.049"), (None, "0.059")],
    ),
    "NY": _prog_rule(
        "NY", "New York", "NY DTF",
        std_single_minor=800_000, std_mfj_minor=1_605_000, std_hoh_minor=1_120_000,
        brackets_single=[(850_000, "0.04"), (1_170_000, "0.045"), (1_390_000, "0.0525"), (8_065_000, "0.055"), (21_540_000, "0.06"), (107_755_000, "0.0685"), (500_000_000, "0.0965"), (None, "0.109")],
        brackets_mfj=[(1_715_000, "0.04"), (2_360_000, "0.045"), (2_790_000, "0.0525"), (16_155_000, "0.055"), (32_320_000, "0.06"), (215_535_000, "0.0685"), (500_000_000, "0.0965"), (None, "0.109")],
        has_sdi_vpdi=True,
    ),
    "OH": _prog_rule(
        "OH", "Ohio", "OH Tax",
        std_single_minor=240_000, std_mfj_minor=480_000, std_hoh_minor=240_000,
        brackets_single=[(2_605_000, "0.00"), (10_000_000, "0.0275"), (None, "0.035")],
        brackets_mfj=[(2_605_000, "0.00"), (10_000_000, "0.0275"), (None, "0.035")],
    ),
    "OK": _prog_rule(
        "OK", "Oklahoma", "OK OTC",
        std_single_minor=635_000, std_mfj_minor=1_270_000, std_hoh_minor=935_000,
        brackets_single=[(100_000, "0.0025"), (250_000, "0.0075"), (375_000, "0.0175"), (490_000, "0.0275"), (720_000, "0.0375"), (None, "0.0475")],
    ),
    "OR": _prog_rule(
        "OR", "Oregon", "OR DOR",
        std_single_minor=280_000, std_mfj_minor=560_500, std_hoh_minor=451_500,
        brackets_single=[(430_000, "0.0475"), (1_075_000, "0.0675"), (12_500_000, "0.0875"), (None, "0.099")],
    ),
    "RI": _prog_rule(
        "RI", "Rhode Island", "RI Taxation",
        std_single_minor=1_090_000, std_mfj_minor=2_180_000, std_hoh_minor=1_635_000,
        brackets_single=[(7_990_000, "0.0375"), (18_165_000, "0.0475"), (None, "0.0599")],
        brackets_mfj=[(7_990_000, "0.0375"), (18_165_000, "0.0475"), (None, "0.0599")],
        has_sdi_vpdi=True,
    ),
    "SC": _prog_rule(
        "SC", "South Carolina", "SC DOR",
        std_single_minor=1_500_000, std_mfj_minor=3_000_000, std_hoh_minor=2_250_000,
        brackets_single=[(346_000, "0.00"), (1_733_000, "0.03"), (None, "0.062")],
        brackets_mfj=[(346_000, "0.00"), (1_733_000, "0.03"), (None, "0.062")],
    ),
    "VA": _prog_rule(
        "VA", "Virginia", "VA Tax",
        std_single_minor=850_000, std_mfj_minor=1_700_000, std_hoh_minor=850_000,
        brackets_single=[(300_000, "0.02"), (500_000, "0.03"), (1_700_000, "0.05"), (None, "0.0575")],
        brackets_mfj=[(300_000, "0.02"), (500_000, "0.03"), (1_700_000, "0.05"), (None, "0.0575")],
    ),
    "VT": _prog_rule(
        "VT", "Vermont", "VT Taxes",
        std_single_minor=740_000, std_mfj_minor=1_485_000, std_hoh_minor=1_110_000,
        brackets_single=[(4_790_000, "0.0335"), (11_600_000, "0.066"), (24_200_000, "0.076"), (None, "0.0875")],
        brackets_mfj=[(7_990_000, "0.0335"), (19_300_000, "0.066"), (29_400_000, "0.076"), (None, "0.0875")],
    ),
    "WI": _prog_rule(
        "WI", "Wisconsin", "WI DOR",
        std_single_minor=1_356_000, std_mfj_minor=2_511_000, std_hoh_minor=1_750_000,
        brackets_single=[(1_468_000, "0.035"), (2_937_000, "0.044"), (32_329_000, "0.053"), (None, "0.0765")],
        brackets_mfj=[(1_958_000, "0.035"), (3_915_000, "0.044"), (43_106_000, "0.053"), (None, "0.0765")],
    ),
    "WV": _prog_rule(
        "WV", "West Virginia", "WV Tax",
        std_single_minor=200_000, std_mfj_minor=400_000, std_hoh_minor=200_000,
        brackets_single=[(1_000_000, "0.0222"), (2_500_000, "0.0296"), (4_000_000, "0.0333"), (6_000_000, "0.0444"), (None, "0.0482")],
        brackets_mfj=[(1_000_000, "0.0222"), (2_500_000, "0.0296"), (4_000_000, "0.0333"), (6_000_000, "0.0444"), (None, "0.0482")],
    ),
}


def compute_state_tax(
    state_code: str,
    filing_status: str,
    state_agi_minor: int,
    itemized_deductions_minor: int = 0,
) -> tuple[int, int, StateTaxRule]:
    """Return `(state_taxable_minor, state_liability_minor, rule)` for any US state/DC or NONE."""
    fs = normalize_filing_status(filing_status)
    rule = US_STATE_TAX_RULES[normalize_tax_state(state_code)]
    if fs == "non_us" or rule.tax_type == "none":
        return 0, 0, rule
    std_ded = rule.std_deduction_for(fs)
    deduction = max(std_ded, itemized_deductions_minor) if rule.allows_federal_itemized else std_ded
    taxable = max(0, state_agi_minor - deduction)
    liability = compute_progressive_tax(taxable, rule.brackets_for(fs)) + rule.surtax_for(fs, taxable)
    return taxable, liability, rule


def get_tax_jurisdictions_catalog() -> dict[str, Any]:
    """Return all supported filing statuses and US states + DC + NONE."""
    states = [
        {
            "code": r.code,
            "name": r.name,
            "agency": r.agency,
            "tax_type": r.tax_type,
            "hsa_conforms": r.hsa_conforms,
            "has_sdi_vpdi": r.has_sdi_vpdi,
        }
        for r in sorted(
            US_STATE_TAX_RULES.values(),
            key=lambda item: (1 if item.code == "NONE" else 0, item.name),
        )
    ]
    filing_statuses = [
        {
            "code": code,
            "label": FILING_STATUS_LABELS[code],
            "short_label": FILING_STATUS_SHORT[code],
        }
        for code in VALID_FILING_STATUSES
    ]
    return {"filing_statuses": filing_statuses, "states": states}
