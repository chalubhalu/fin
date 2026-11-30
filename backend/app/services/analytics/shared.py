"""Shared financial math constants, symbol maps, and text/window helpers (v2.25.0)."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_EVEN

from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import (
    Account,
    BalanceSnapshot,
    Category,
    Holding,
    HouseholdWealthSnapshot,
    PortfolioStatement,
    ProjectionSettings,
    Security,
    SecurityQuote,
    Transaction,
)
from app.db.repository import (
    ScopeType,
    ViewerContext,
    get_account_split_bps,
    scoped_accounts_stmt,
)

STALE_AFTER_DAYS = 7
ZERO_DECIMAL_CURRENCIES = {"JPY", "KRW", "VND", "CLP", "ISK", "TWD"}


def currency_exponent(currency: str) -> int:
    """Return minor-unit exponent for ISO-4217 currency (0 for JPY/KRW, 2 otherwise)."""
    return 0 if currency.upper() in ZERO_DECIMAL_CURRENCIES else 2


def compute_market_value_minor(quantity_decimal: str, unit_price_decimal: str) -> int:
    """Compute exact market value in minor units (cents) using ROUND_HALF_EVEN."""
    qty = Decimal(quantity_decimal)
    price = Decimal(unit_price_decimal)
    cents = (qty * price * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
    return int(cents)


def attribute_minor(amount_minor: int, split_bps: int) -> int:
    """Attribute an integer minor-unit balance by split_bps (0..10000) using ROUND_HALF_EVEN."""
    if split_bps == 10000:
        return amount_minor
    val = (Decimal(amount_minor) * Decimal(split_bps) / Decimal("10000")).quantize(
        Decimal("1"), rounding=ROUND_HALF_EVEN
    )
    return int(val)


def is_account_stale(account: Account, now: datetime | None = None) -> bool:
    if account.sync_health == "stale":
        return True
    if not account.last_synced_at:
        return False
    try:
        ref = now or datetime.now(timezone.utc)
        synced = datetime.fromisoformat(account.last_synced_at)
        return (ref - synced) > timedelta(days=STALE_AFTER_DAYS)
    except Exception:
        return False

_NON_NW_TRANSFER_KEYWORDS = (
    "internal transfer",
    "online transfer",
    "account transfer",
    "wire transfer",
    "payment thank you",
    "autopay",
    "credit card payment",
    "ach transfer",
    "funds transfer",
)
_KNOWN_BROKERAGE_TOKENS = {
    "robinhood",
    "schwab",
    "vanguard",
    "fidelity",
    "my529",
    "healthequity",
    "etrade",
    "morgan stanley",
}
_GENERIC_ACCOUNT_WORDS = {
    "custom",
    "plaid",
    "account",
    "investment",
    "retirement",
    "brokerage",
    "checking",
    "savings",
    "individual",
    "joint",
}


def _build_inv_tokens(accounts: list[Account]) -> set[str]:
    tokens = set(_KNOWN_BROKERAGE_TOKENS)
    for acc in accounts:
        if acc.account_class in ("investment", "retirement"):
            for raw in (acc.institution_id or "", acc.custom_institution_name or "", acc.name or ""):
                for part in re.split(r"[^a-z0-9]+", raw.lower()):
                    if len(part) >= 4 and part not in _GENERIC_ACCOUNT_WORDS:
                        tokens.add(part)
    return tokens


def _is_non_nw_transfer_tx(tx: Transaction, inv_tokens: set[str]) -> bool:
    """Return True if tx is an internal/excluded/quarantined/investment-funding transfer that would double-count NW."""
    if tx.is_internal_transfer or tx.is_excluded_from_cashflow or tx.is_quarantined:
        return True
    if (tx.external_tx_id or "").startswith("plaid_inv:"):
        return True
    text = f"{tx.merchant_normalized or ''} {tx.description_raw or ''}".lower()
    if any(kw in text for kw in _NON_NW_TRANSFER_KEYWORDS):
        return True
    if any(tok in text for tok in inv_tokens):
        return True
    return False

_CASH_SYMBOLS = {
    "VMFXX", "VUSXX", "SPAXX", "FDRXX", "FDLXX", "SPRXX", "SWVXX", "SNSXX",
    "TTTXX", "FZFXX", "USD", "CUR:USD", "CASH",
}
_US_BONDS_SYMBOLS = {
    "SGOV", "BIL", "SHV", "USFR", "TFLO", "TBIL", "GBIL", "CLTL", "VGSH",
    "SHY", "IEI", "IEF", "TLT", "EDV", "ZROZ", "BND", "AGG", "SCHZ", "FBND",
    "VBTLX", "FXNAX", "SWAGX", "TIP", "VTIP", "SCHP", "STIP", "MUB", "VTEB",
    "VCIT", "VCSH", "LQD", "HYG", "JNK", "JPST", "PULS", "MINT", "BIV", "BLV",
    "BSV", "GOVT", "SPTL", "SPTI", "SPTS", "VGLT", "VGIT",
}
_CRYPTO_SYMBOLS = {"BTC", "ETH", "SOL", "IBIT", "FBTC", "GBTC", "BITB", "ARKB", "ETHA", "ETHE", "FETH"}
_INTL_EQUITY_SYMBOLS = {
    "VXUS", "IXUS", "VEA", "VWO", "IEFA", "IEMG", "EFA", "EEM", "VTIAX",
    "FSPSX", "FTIHX", "SWISX", "SCHF", "SCHE", "VEU", "VSS", "ACWX", "IDEV",
}
_US_ETFS_SYMBOLS = {
    "VTI", "VOO", "SPY", "IVV", "SPLG", "ITOT", "SCHB", "SCHX", "SCHD", "SCHG",
    "SCHV", "QQQ", "QQQM", "VUG", "VTV", "VGT", "VIG", "VYM", "VO", "VB", "VV",
    "VNQ", "IWM", "IWF", "IWD", "IWB", "DIA", "XLK", "XLF", "XLV", "XLE", "XLI",
    "XLY", "XLP", "VT", "VTSAX", "VFIAX", "FXAIX", "FSKAX", "SWTSX", "SWPPX",
    "VFIFX", "VFFVX", "VTTSX", "VIIIX", "VINIX", "VEMPX",
}


def _classify_portfolio_asset_type(
    symbol: str,
    name: str,
    asset_class: str,
    quote_source: str | None = None,
) -> str:
    """Classify a holding into granular portfolio asset buckets in strict priority order."""
    if quote_source == "account_balance":
        return "other"

    sym = (symbol or "").strip().upper()
    nm = (name or "").lower()
    ac = (asset_class or "").lower()

    if (
        sym in _CASH_SYMBOLS
        or ac in ("cash", "money_market")
        or any(k in nm for k in ("money market", "cash reserve", "cash sweep", "settlement fund", "fdic", "core cash"))
    ):
        return "cash"

    if (
        sym in _US_BONDS_SYMBOLS
        or ac in ("bonds", "bond", "fixed_income", "treasury", "us_bonds")
        or any(
            k in nm
            for k in (
                "treasury", "t-bill", "0-3 month", "bond", "fixed income", "muni",
                "municipal", "aggregate", "tips", "inflation-protected", "short-term gov", "floating rate",
            )
        )
    ):
        return "us_bonds"

    if (
        sym in _CRYPTO_SYMBOLS
        or ac in ("crypto", "cryptocurrency")
        or any(k in nm for k in ("bitcoin", "ethereum", "crypto"))
    ):
        return "crypto"

    if (
        sym in _INTL_EQUITY_SYMBOLS
        or ac in ("intl_stocks", "intl_equity", "international", "international_equity")
        or any(k in nm for k in ("international", "intl", "ex-us", "ex us", "emerging market", "developed market", "foreign", "eafe"))
    ):
        return "intl_equity"

    if (
        sym in _US_ETFS_SYMBOLS
        or ac in ("etf", "us_etfs", "mutual_fund", "index_fund")
        or any(
            k in nm
            for k in (
                "etf", "index", "s&p 500", "s&p500", "total stock", "total us stock",
                "total market", "nasdaq", "russell", "target retirement", "target date",
                "mutual fund", "vanguard ", "ishares ", "spdr ", "schwab ", "invesco ", "fidelity ",
            )
        )
    ):
        return "us_etfs"

    if ac in ("us_stocks", "us_equity", "equity", "stocks", "stock"):
        return "us_stocks"

    return "other"


def _classify_portfolio_account_type(acc: Account) -> str:
    """Classify an account into one of 5 portfolio allocation buckets in strict priority order."""
    ac = (acc.account_class or "").lower()
    sub = (acc.account_subtype or "").lower()
    name = (acc.name or "").lower()
    inst = (acc.institution_id or "").lower()
    cust = (acc.custom_institution_name or "").lower()

    hsa_hay = " ".join(p for p in (sub, name, inst, cust) if p)
    if re.search(r"(?<![a-z0-9])hsa(?![a-z0-9])", hsa_hay) or any(
        k in hsa_hay for k in ("health savings", "healthequity", "health equity")
    ):
        return "hsa"

    edu_hay = " ".join(p for p in (sub, ac, name, inst, cust) if p)
    if any(k in edu_hay for k in ("529", "my529", "coverdell", "education", "college savings")) or re.search(
        r"(?<![a-z0-9])esa(?![a-z0-9])", edu_hay
    ):
        return "education"

    ret_hay = " ".join(p for p in (sub, name) if p)
    if (
        ac == "retirement"
        or any(k in ret_hay for k in ("401k", "401(k)", "403b", "457b", "roth", "pension", "retirement"))
        or re.search(r"(?<![a-z0-9])(ira|sep|tsp)(?![a-z0-9])", ret_hay)
    ):
        return "retirement"

    if ac == "depository" or sub in ("checking", "savings", "money_market", "cd", "hysa", "cash"):
        return "bank_accounts"

    if ac == "real_asset":
        return "real_asset"
    if acc.is_liability or ac in ("credit", "loan"):
        return "liability"

    tax_hay = " ".join(p for p in (sub, name, inst, cust) if p)
    if ac == "investment" or any(
        k in tax_hay
        for k in (
            "brokerage",
            "individual",
            "taxable",
            "rsu",
            "espp",
            "equity",
            "stock",
            "schwab",
            "robinhood",
            "vanguard",
            "fidelity",
            "etrade",
            "morgan stanley",
        )
    ):
        return "taxable_brokerage"

    return "taxable_brokerage"


def _is_misplaced_my529_holding(acc: Account, symbol: str | None, name: str | None) -> bool:
    """Return True when a MY529-* or my529-named holding sits on a non-education account."""
    sym_u = (symbol or "").strip().upper()
    name_l = (name or "").strip().lower()
    if sym_u.startswith("MY529-") or "my529" in name_l:
        return _classify_portfolio_account_type(acc) != "education"
    return False

_RSU_VEST_KEYWORDS = (
    "rsu",
    "gsu",
    "google stock",
    "vest",
    "vesting",
    "equity award",
    "stock plan",
    "stock grant",
    "stock award",
    "restricted stock",
    "rs lapse",
    "journaled shares",
    "share deposit",
    "stock deposit",
    "stock distribution",
    "schwab eac",
)

_RSU_VEST_BOUNDARY_RE = re.compile(r"\b(rsu|gsu|lapse)\b", re.IGNORECASE)
_EQUITY_TRADE_RE = re.compile(
    r"\b(buy|bought|purchase|purchased|sell|sold|market buy|limit buy|recurring buy|reinvest|reinvestment|dividend reinvestment|drip)\b",
    re.IGNORECASE,
)
_UNAMBIGUOUS_VEST_TOKENS = (
    "vest",
    "vesting",
    "rsu",
    "gsu",
    "rs lapse",
    "stock plan",
    "equity award",
    "restricted stock",
    "stock distribution",
)


def _is_equity_trade_text(text: str | None) -> bool:
    t = (text or "").strip()
    if not t:
        return False
    tl = t.lower()
    if any(tok in tl for tok in _UNAMBIGUOUS_VEST_TOKENS):
        return False
    return bool(_EQUITY_TRADE_RE.search(t))


def _is_rsu_vest_text(text: str | None) -> bool:
    t = (text or "").strip()
    if not t or _is_equity_trade_text(t):
        return False
    tl = t.lower()
    return any(k in tl for k in _RSU_VEST_KEYWORDS) or bool(_RSU_VEST_BOUNDARY_RE.search(t))


def _is_schwab_or_equity_account(acc: Account | None) -> bool:
    if acc is None:
        return False
    inst = (acc.institution_id or "").lower()
    name = (acc.name or "").lower()
    return inst == "schwab" or "schwab" in name or "equity" in name


_OWN_INFLOW_TRANSFER_PHRASES = (
    "online transfer",
    "internal transfer",
    "account transfer",
    "internet transfer",
    "mobile transfer",
    "funds transfer",
    "transfer from",
    "from checking",
    "from savings",
    "ach transfer",
    "ach deposit from",
    "xfer from",
)


def _is_own_account_inflow_transfer(
    tx: Transaction,
    acc: Account,
    all_accounts: list[Account],
    cat: Category | None,
) -> bool:
    """Return True when a positive inflow on a depository/investment account is an unpaired own-account transfer."""
    if acc.is_liability:
        return False
    desc_low = f"{tx.merchant_normalized or ''} {tx.description_raw or ''} {tx.merchant_raw or ''}".lower()
    cat_name = (cat.name if cat else "").lower()
    combined = f"{cat_name} {desc_low}"
    if _is_rsu_vest_text(combined):
        return False
    if any(
        k in combined
        for k in (
            "dividend",
            "interest",
            "capital gain",
            "distribution",
            "payroll",
            "direct dep",
            "salary",
            "paycheck",
            "wages",
            "bonus",
            "gusto",
            "adp",
            "workday",
        )
    ):
        return False

    if acc.account_class in ("investment", "retirement"):
        return any(k in desc_low for k in ("deposit", "contribution", "transfer", "funding", "wire", "ach"))

    if acc.account_class != "depository":
        return False

    if cat is not None and (cat.group_type == "transfer" or "transfer" in cat_name):
        return True
    if any(p in desc_low for p in _OWN_INFLOW_TRANSFER_PHRASES):
        return True
    if "deposit from" in desc_low:
        return True
    if "transfer" in desc_low:
        for other in all_accounts:
            if other.id == acc.id or other.account_class != "depository" or other.is_liability:
                continue
            tokens = [
                t.strip().lower()
                for t in f"{other.name or ''} {other.institution_id or ''} {other.custom_institution_name or ''}".split()
                if len(t.strip()) >= 4 and t.strip().lower() not in ("custom", "plaid", "account", "bank", "manual")
            ]
            if any(tok in desc_low for tok in tokens):
                return True
    return False


def _resolve_cashflow_window(month: str, months: int | None = None) -> tuple[date, date]:
    try:
        year_s, mon_s = month.split("-")
        year, mon = int(year_s), int(mon_s)
        end = date(year + 1, 1, 1) if mon == 12 else date(year, mon + 1, 1)
        span = max(1, months or 1)
        start_total_months = (year * 12 + (mon - 1)) - (span - 1)
        start_year, start_mon_zero = divmod(start_total_months, 12)
        start = date(start_year, start_mon_zero + 1, 1)
        return start, end
    except Exception:
        raise ValueError("Invalid month format, expected YYYY-MM")
