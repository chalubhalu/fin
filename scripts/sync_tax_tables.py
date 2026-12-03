#!/usr/bin/env python3
"""Sync year-versioned Federal IRS tax tables from PolicyEngine/policyengine-us YAML parameters.

Formal upstream source of truth:
  - Brackets & Rates: https://github.com/PolicyEngine/policyengine-us/blob/master/policyengine_us/parameters/gov/irs/income/bracket.yaml
  - Standard Deductions: https://github.com/PolicyEngine/policyengine-us/blob/master/policyengine_us/parameters/gov/irs/deductions/standard/amount.yaml

All thresholds in Fin are stored in integer minor units (USD cents).
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from pathlib import Path
from typing import Any
from urllib.request import Request, urlopen

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUTPUT_DIR = REPO_ROOT / "backend" / "app" / "data" / "tax_tables"

POLICYENGINE_BRACKET_URL = (
    "https://raw.githubusercontent.com/PolicyEngine/policyengine-us/master/"
    "policyengine_us/parameters/gov/irs/income/bracket.yaml"
)
POLICYENGINE_STD_DEDUCTION_URL = (
    "https://raw.githubusercontent.com/PolicyEngine/policyengine-us/master/"
    "policyengine_us/parameters/gov/irs/deductions/standard/amount.yaml"
)

FILING_STATUS_MAP: dict[str, str] = {
    "SINGLE": "single",
    "JOINT": "mfj",
    "SEPARATE": "mfs",
    "HEAD_OF_HOUSEHOLD": "hoh",
}

# Verified IRS statutory HSA limits (minor units): Rev. Proc. 2024-25 (2025), 2025-19 (2026), 2026-24 (2027)
KNOWN_HSA_LIMITS_MINOR: dict[int, dict[str, int]] = {
    2025: {"individual": 430_000, "family": 855_000},
    2026: {"individual": 440_000, "family": 875_000},
    2027: {"individual": 450_000, "family": 900_000},
}

DEFAULT_CTC_PHASEOUT = {
    "mfj": 40_000_000,
    "single": 20_000_000,
    "mfs": 20_000_000,
    "hoh": 20_000_000,
    "non_us": 0,
}

DEFAULT_ADDL_MEDICARE = {
    "mfj": 25_000_000,
    "single": 20_000_000,
    "mfs": 12_500_000,
    "hoh": 20_000_000,
    "non_us": 0,
}

DEFAULT_SAFE_HARBOR_110 = {
    "mfj": 15_000_000,
    "single": 15_000_000,
    "mfs": 7_500_000,
    "hoh": 15_000_000,
    "non_us": 0,
}


def _fetch_text(url: str) -> str:
    req = Request(url, headers={"User-Agent": "fin-tax-table-sync/1.0"})
    with urlopen(req, timeout=20) as resp:  # noqa: S310
        return resp.read().decode("utf-8")


def _usd_to_minor(raw_val: Any) -> int | None:
    if raw_val is None:
        return None
    if isinstance(raw_val, float) and math.isinf(raw_val):
        return None
    if str(raw_val).strip().lower() in (".inf", "inf", "infinity"):
        return None
    return int((Decimal(str(raw_val)) * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))


def _latest_value_for_year(values_map: dict[Any, Any], tax_year: int) -> Any:
    target = f"{tax_year:04d}-01-01"
    best_key: str | None = None
    best_val: Any = None
    for k, v in values_map.items():
        k_str = k.isoformat() if isinstance(k, date) else str(k)[:10]
        if k_str <= target and (best_key is None or k_str > best_key):
            best_key = k_str
            best_val = v
    if best_key is None:
        raise ValueError(f"No parameter value on or before {target} in keys {list(values_map.keys())}")
    return best_val


def _extract_year_reference(bracket_yaml: dict[str, Any], tax_year: int) -> tuple[str, str | None]:
    refs = ((bracket_yaml.get("thresholds") or {}).get("metadata") or {}).get("reference") or []
    prefix = f"{tax_year} "
    for ref in refs:
        if not isinstance(ref, dict):
            continue
        title = str(ref.get("title") or "").strip()
        href = str(ref.get("href") or "").strip() or None
        if title.startswith(prefix):
            return f"PolicyEngine US ({title})", href
    return f"PolicyEngine US / IRS Tax Year {tax_year}", None


def build_tax_table_payload(
    *,
    tax_year: int,
    bracket_yaml: dict[str, Any],
    std_deduction_yaml: dict[str, Any],
    existing_payload: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build deterministic tax table dict from PolicyEngine YAML structures and validate monotonicity."""
    existing = existing_payload or {}

    std_deduction_minor: dict[str, int] = {"single": 0, "mfj": 0, "mfs": 0, "hoh": 0, "non_us": 0}
    for pe_status, fin_status in FILING_STATUS_MAP.items():
        node = std_deduction_yaml.get(pe_status) or {}
        raw_val = _latest_value_for_year(node["values"], tax_year)
        val_minor = _usd_to_minor(raw_val)
        if val_minor is None or val_minor <= 0:
            raise ValueError(f"Invalid standard deduction for {pe_status} in {tax_year}: {raw_val!r}")
        std_deduction_minor[fin_status] = val_minor

    rates_root = bracket_yaml.get("rates") or {}
    thresholds_root = bracket_yaml.get("thresholds") or {}

    # Ordered brackets for consistent JSON keys
    brackets: dict[str, list[list[Any]]] = {}
    for fin_status in ("mfj", "single", "mfs", "hoh"):
        pe_status = next(k for k, v in FILING_STATUS_MAP.items() if v == fin_status)
        rows: list[list[Any]] = []
        prev_cap: int | None = 0
        prev_rate: Decimal | None = None
        for b_idx in range(1, 8):
            b_rate_raw = _latest_value_for_year(rates_root[b_idx], tax_year)
            rate_dec = Decimal(str(b_rate_raw))
            rate_str = f"{rate_dec.quantize(Decimal('0.01')) if rate_dec == rate_dec.quantize(Decimal('0.01')) else rate_dec}"
            if prev_rate is not None and rate_dec <= prev_rate:
                raise ValueError(f"Non-monotonic rate at bracket {b_idx} for {tax_year}: {rate_dec}")
            prev_rate = rate_dec

            b_thresh_raw = _latest_value_for_year(thresholds_root[b_idx][pe_status]["values"], tax_year)
            cap_minor = _usd_to_minor(b_thresh_raw)
            if b_idx < 7:
                if cap_minor is None or (prev_cap is not None and cap_minor <= prev_cap):
                    raise ValueError(f"Non-monotonic cap at bracket {b_idx} ({pe_status}, {tax_year}): {cap_minor}")
                prev_cap = cap_minor
            elif cap_minor is not None:
                raise ValueError(f"Top bracket {b_idx} ({pe_status}, {tax_year}) expected null/inf, got {cap_minor}")
            rows.append([cap_minor, rate_str])
        brackets[fin_status] = rows
    brackets["non_us"] = []

    citation, source_url = _extract_year_reference(bracket_yaml, tax_year)
    if tax_year == 2025:
        citation = f"{citation}; OBBBA Pub. L. 119-21 std deduction"

    hsa_limits = dict(
        KNOWN_HSA_LIMITS_MINOR.get(
            tax_year,
            existing.get("hsa_limits_minor") or KNOWN_HSA_LIMITS_MINOR[max(KNOWN_HSA_LIMITS_MINOR)],
        )
    )

    payload: dict[str, Any] = {
        "tax_year": tax_year,
        "source_citation": citation,
        "upstream_source": "PolicyEngine/policyengine-us",
        "source_url": source_url,
        "standard_deduction_minor": std_deduction_minor,
        "brackets": brackets,
        "hsa_limits_minor": hsa_limits,
        "ctc_phaseout_threshold_minor": existing.get("ctc_phaseout_threshold_minor") or DEFAULT_CTC_PHASEOUT,
        "addl_medicare_threshold_minor": existing.get("addl_medicare_threshold_minor") or DEFAULT_ADDL_MEDICARE,
        "safe_harbor_110_agi_threshold_minor": (
            existing.get("safe_harbor_110_agi_threshold_minor") or DEFAULT_SAFE_HARBOR_110
        ),
    }
    return payload


def sync_tax_tables(
    *,
    years: list[int],
    output_dir: Path,
    bracket_yaml_file: Path | None = None,
    std_deduction_yaml_file: Path | None = None,
    check_only: bool = False,
) -> list[Path]:
    bracket_raw = (
        bracket_yaml_file.read_text(encoding="utf-8")
        if bracket_yaml_file is not None
        else _fetch_text(POLICYENGINE_BRACKET_URL)
    )
    std_raw = (
        std_deduction_yaml_file.read_text(encoding="utf-8")
        if std_deduction_yaml_file is not None
        else _fetch_text(POLICYENGINE_STD_DEDUCTION_URL)
    )
    bracket_yaml = yaml.safe_load(bracket_raw)
    std_deduction_yaml = yaml.safe_load(std_raw)

    output_dir.mkdir(parents=True, exist_ok=True)
    changed_paths: list[Path] = []
    for yr in years:
        target_path = output_dir / f"{yr}.json"
        existing_payload = (
            json.loads(target_path.read_text(encoding="utf-8")) if target_path.exists() else None
        )
        payload = build_tax_table_payload(
            tax_year=yr,
            bracket_yaml=bracket_yaml,
            std_deduction_yaml=std_deduction_yaml,
            existing_payload=existing_payload,
        )
        rendered = json.dumps(payload, indent=2) + "\n"
        current = target_path.read_text(encoding="utf-8") if target_path.exists() else ""
        if rendered != current:
            changed_paths.append(target_path)
            if not check_only:
                target_path.write_text(rendered, encoding="utf-8")
    return changed_paths


def main(argv: list[str] | None = None) -> int:
    now_year = date.today().year
    parser = argparse.ArgumentParser(description="Sync IRS Federal tax tables from PolicyEngine/policyengine-us.")
    parser.add_argument("--years", nargs="+", type=int, default=[now_year - 1, now_year, now_year + 1])
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--bracket-yaml-file", type=Path, default=None)
    parser.add_argument("--std-deduction-yaml-file", type=Path, default=None)
    parser.add_argument("--check", action="store_true", help="Exit 1 if generated tables differ from disk")
    args = parser.parse_args(argv)

    changed = sync_tax_tables(
        years=args.years,
        output_dir=args.output_dir,
        bracket_yaml_file=args.bracket_yaml_file,
        std_deduction_yaml_file=args.std_deduction_yaml_file,
        check_only=args.check,
    )
    if args.check and changed:
        print(f"Tax tables out of sync: {[str(p) for p in changed]}", file=sys.stderr)
        return 1
    print(f"Synced years {args.years}; updated files: {[p.name for p in changed] or 'none (already up to date)'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
