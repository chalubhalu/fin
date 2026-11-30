"""Verify synthetic golden parser fixtures for all 8 priority institutions."""

from pathlib import Path
import re

EXPECTED_FIXTURES = [
    "stanford_fcu.ofx",
    "stanford_fcu.csv",
    "robinhood_banking.csv",
    "robinhood_brokerage.csv",
    "schwab.csv",
    "vanguard_dual.csv",
    "my529.csv",
    "healthequity.csv",
    "chase_checking.csv",
    "chase_credit.csv",
    "xxe_evil.ofx",
    "formula_injection.csv",
]

FORBIDDEN_REAL_PATTERNS = [
    re.compile(r"access-(?:sandbox|development|production)-[0-9a-f-]{10,}", re.I),
    re.compile(r"sk_live_[0-9a-zA-Z]{10,}"),
    re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
]


def test_all_priority_institution_fixtures_present(parsers_fixtures_dir: Path) -> None:
    missing = [f for f in EXPECTED_FIXTURES if not (parsers_fixtures_dir / f).is_file()]
    assert not missing, f"Missing golden fixtures: {missing}"


def test_fixtures_are_strictly_synthetic(parsers_fixtures_dir: Path) -> None:
    for path in parsers_fixtures_dir.iterdir():
        if path.is_file():
            content = path.read_text(encoding="utf-8", errors="replace")
            for pattern in FORBIDDEN_REAL_PATTERNS:
                assert not pattern.search(content), f"Suspicious secret pattern in {path.name}"
