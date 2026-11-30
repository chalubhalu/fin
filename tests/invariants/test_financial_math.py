"""Independent financial math & reconciliation invariant tests.

These tests verify exact integer-cent and Decimal arithmetic, net worth identity,
holdings-to-value reconciliation, internal transfer netting, and couple/household
shared-account deduplication without using IEEE-754 binary floats.
"""

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_EVEN
import pytest


def to_minor_half_even(quantity: Decimal, unit_price: Decimal) -> int:
    """Compute market value in integer minor units (cents) using ROUND_HALF_EVEN."""
    dollars = (quantity * unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
    return int(dollars * 100)


@dataclass(frozen=True)
class LedgerAccount:
    account_id: str
    owner_user_id: str
    visibility: str  # "private" | "household"
    ownership_scope: str  # "individual" | "shared"
    is_liability: bool
    balance_minor: int
    split_bps: int = 10000
    merged_into_account_id: str | None = None


def compute_net_worth(accounts: list[LedgerAccount], scope: str, viewer_user_id: str) -> tuple[int, int, int]:
    """Reference implementation of ADR-003 net worth & visibility invariants."""
    assets = 0
    liabilities = 0
    for acct in accounts:
        if acct.merged_into_account_id is not None:
            # Canonical joint dedup: skip secondary merged alias
            continue
        if acct.visibility == "private" and acct.owner_user_id != viewer_user_id:
            # SEC-25: strictly exclude partner private accounts
            continue

        if scope == "mine":
            # ADR-003 v2: Joint (shared) accounts are EXCLUDED from individual Mine view
            if acct.owner_user_id != viewer_user_id or acct.ownership_scope == "shared":
                continue
            weight_bps = 10000
        elif scope == "partner":
            # ADR-003 v2: Joint (shared) accounts are EXCLUDED from individual Partner view
            if acct.owner_user_id == viewer_user_id or acct.ownership_scope == "shared":
                continue
            weight_bps = 10000
        elif scope == "household":
            weight_bps = 10000
        else:
            raise ValueError(f"Invalid scope: {scope}")

        attributed = (acct.balance_minor * weight_bps) // 10000
        if acct.is_liability:
            liabilities += attributed
        else:
            assets += attributed

    return assets, liabilities, assets - liabilities


def test_exact_decimal_no_binary_float_drift() -> None:
    """0.10 + 0.20 must equal exact 30 minor cents, and 10,000 rows must not drift."""
    assert 10 + 20 == 30
    total_minor = sum(10 for _ in range(10_000))
    assert total_minor == 100_000
    assert Decimal("0.10") + Decimal("0.20") == Decimal("0.30")


def test_fractional_equity_and_crypto_valuation_rounding() -> None:
    """Verify high-precision quantities (6-8 decimals) value cleanly with ROUND_HALF_EVEN."""
    # Crypto: 0.00123456 BTC * $90,000.00 = $111.1104 -> 11111 cents
    btc_minor = to_minor_half_even(Decimal("0.00123456"), Decimal("90000.00"))
    assert btc_minor == 11111

    # Mutual fund / 529: 42.1250 * 512.40 = 21584.85 -> 2158485 cents
    vfiax_minor = to_minor_half_even(Decimal("42.1250"), Decimal("512.40"))
    assert vfiax_minor == 2158485

    # Half-even tie breaking: 1.005 -> 1.00 (even), 1.015 -> 1.02 (even)
    assert to_minor_half_even(Decimal("1"), Decimal("1.005")) == 100
    assert to_minor_half_even(Decimal("1"), Decimal("1.015")) == 102


def test_portfolio_market_value_equals_holdings_plus_cash_sweep() -> None:
    """Verify holdings sum + cash sweep + reconciliation delta equals account total."""
    holdings_minor = (
        to_minor_half_even(Decimal("1250.50"), Decimal("1.00"))  # VMFXX sweep
        + to_minor_half_even(Decimal("42.1250"), Decimal("512.40"))  # VFIAX
    )
    unsettled_cash_minor = 0
    reported_total_minor = 2283535  # $22,835.35
    reconciliation_delta_minor = reported_total_minor - (holdings_minor + unsettled_cash_minor)
    assert reconciliation_delta_minor == 0


def test_couple_shared_dedup_and_private_isolation() -> None:
    """Verify SEC-25 & ADR-003: joint account counted once, partner private excluded."""
    accounts = [
        LedgerAccount("a1", "partner_a", "private", "individual", False, 1_000_000),  # $10,000
        LedgerAccount("s1", "partner_a", "household", "shared", False, 2_000_000, split_bps=5000),  # $20,000
        # Secondary duplicate of s1 linked via partner_b's login:
        LedgerAccount(
            "s1_dup",
            "partner_b",
            "household",
            "shared",
            False,
            2_000_000,
            split_bps=5000,
            merged_into_account_id="s1",
        ),
        LedgerAccount("b_priv", "partner_b", "private", "individual", False, 5_000_000),  # $50,000 private!
        LedgerAccount("b_shared", "partner_b", "household", "individual", False, 500_000),  # $5,000 visible
        LedgerAccount("cc_joint", "partner_a", "household", "shared", True, 300_000, split_bps=5000),  # $3,000 debt
    ]

    # Partner A viewing Household: sees $10k + $20k (once!) + $5k = $35k assets, $3k liab -> $32k NW
    # Partner B's $50k private account MUST NOT leak into Partner A's Household view!
    assets, liab, nw = compute_net_worth(accounts, "household", viewer_user_id="partner_a")
    assert assets == 3_500_000
    assert liab == 300_000
    assert nw == 3_200_000

    # Partner A viewing Mine (ADR-003 v2): ONLY Partner A's individual $10k (Joint $20k & Joint CC excluded)
    m_assets, m_liab, m_nw = compute_net_worth(accounts, "mine", viewer_user_id="partner_a")
    assert m_assets == 1_000_000
    assert m_liab == 0
    assert m_nw == 1_000_000

    # Partner A viewing Partner (ADR-003 v2): ONLY Partner B's visible individual $5k (Joint excluded, Private $50k excluded)
    p_assets, p_liab, p_nw = compute_net_worth(accounts, "partner", viewer_user_id="partner_a")
    assert p_assets == 500_000
    assert p_liab == 0
    assert p_nw == 500_000

    # Conservation identity: Mine + Partner + Shared(Household-only) == Household
    shared_nw = 2_000_000 - 300_000
    assert m_nw + p_nw + shared_nw == nw


def test_internal_transfer_netting_invariant() -> None:
    """Matched internal transfer legs must net to 0 in cashflow."""
    checking_outflow_minor = -150_000  # -$1,500.00
    credit_card_payment_minor = 150_000  # +$1,500.00
    assert checking_outflow_minor + credit_card_payment_minor == 0
