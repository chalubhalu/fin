"""Decoupled MarketDataService ($0, zero dev keys) using yfinance / Stooq / CoinGecko with circuit breaker."""

from __future__ import annotations

import csv
import io
import os
import threading
import time
from datetime import date, datetime, timedelta, UTC
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any
from collections.abc import Callable

import httpx
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.db.models import BalanceSnapshot, Holding, Security, SecurityQuote
from app.db.repository import ViewerContext, scoped_accounts_stmt
from app.services.egress_monitor import egress_monitor
from app.services.portfolio_math import compute_market_value_minor

QuoteFetcher = Callable[[list[str]], dict[str, tuple[str, str] | tuple[str, str, str | None]]]
HistoryFetcher = Callable[[list[str], date, date], dict[str, dict[date, Decimal]]]
IntradayFetcher = Callable[[list[str], str], dict[str, list[tuple[str, Decimal]]]]

_INTRADAY_CACHE_TTL_SECONDS = 300.0
_INTRADAY_CACHE: dict[tuple[str, ...], tuple[float, dict[str, list[tuple[datetime, Decimal]]]]] = {}
_INTRADAY_CACHE_LOCK = threading.Lock()
_INTRADAY_IN_FLIGHT: set[tuple[str, ...]] = set()

_NON_MARKET_TICKERS = {"MY529-PLAN"}
_KNOWN_INDEX_TICKERS = {"^GSPC", "^DJI", "^IXIC", "^RUT", "^VIX"}

_VALID_QUOTE_PROVIDERS = {"auto", "finnhub", "tiingo", "stooq", "offline"}


class _YfinanceCircuitBreaker:
    """Thread-safe cooldown circuit breaker when unofficial yfinance endpoints fail or rate-limit."""

    def __init__(self, failure_threshold: int = 3, cooldown_seconds: float = 600.0) -> None:
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._failures = 0
        self._open_until = 0.0

    @property
    def is_open(self) -> bool:
        with self._lock:
            return time.monotonic() < self._open_until

    def allow(self) -> bool:
        with self._lock:
            now = time.monotonic()
            if now < self._open_until:
                return False
            if self._open_until > 0.0:
                self._open_until = 0.0
                self._failures = 0
            return True

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0

    def record_failure(self) -> None:
        with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold:
                self._open_until = time.monotonic() + self.cooldown_seconds

    def reset(self) -> None:
        with self._lock:
            self._failures = 0
            self._open_until = 0.0


_YFINANCE_BREAKER = _YfinanceCircuitBreaker()


def get_configured_quote_provider() -> str:
    """Return configured quote provider mode: 'auto', 'finnhub', 'tiingo', 'stooq', or 'offline'."""
    raw = os.environ.get("FIN_QUOTE_PROVIDER", "auto").strip().lower()
    return raw if raw in _VALID_QUOTE_PROVIDERS else "auto"


def _get_finnhub_api_key() -> str | None:
    val = os.environ.get("FIN_FINNHUB_API_KEY", "").strip()
    return val or None


def _get_tiingo_api_key() -> str | None:
    val = os.environ.get("FIN_TIINGO_API_KEY", "").strip()
    return val or None


def _is_market_ticker(sym: str) -> bool:
    s = (sym or "").strip().upper()
    if not s or any(ch.isspace() for ch in s):
        return False
    if ":" in s or s in _NON_MARKET_TICKERS:
        return False
    if s.count(".") >= 2 and len(s) > 8 and s not in _KNOWN_INDEX_TICKERS:
        return False
    return True

_COINGECKO_IDS: dict[str, str] = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "SOL": "solana",
    "ADA": "cardano",
    "DOGE": "dogecoin",
    "AVAX": "avalanche-2",
    "DOT": "polkadot",
    "MATIC": "matic-network",
    "LINK": "chainlink",
    "XRP": "ripple",
    "LTC": "litecoin",
    "BCH": "bitcoin-cash",
    "UNI": "uniswap",
    "ATOM": "cosmos",
}


def _normalize_crypto_base(symbol: str) -> str | None:
    s = (symbol or "").strip().upper()
    if s.endswith("-USD"):
        s = s[:-4]
    return s if s in _COINGECKO_IDS else None


def _fetch_stooq_quotes(
    symbols: list[str],
    http_get: Callable[[str], httpx.Response] | None = None,
) -> dict[str, tuple[str, str, str | None]]:
    """Fetch US equity/ETF closing/last quotes from Stooq CSV endpoint."""
    results: dict[str, tuple[str, str, str | None]] = {}
    for sym in symbols:
        if _normalize_crypto_base(sym) is not None:
            continue
        clean = sym.strip().lower().replace(".", "-")
        if not clean:
            continue
        url = f"https://stooq.com/q/l/?s={clean}.us&f=sd2t2ohlcv&h&e=csv"
        allowed, _reason = egress_monitor.check_outbound(url, provider="stooq", method="GET")
        if not allowed:
            break
        try:
            if http_get is not None:
                resp = http_get(url)
            else:
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    resp = client.get(url)
            egress_monitor.record_allowed(
                url,
                provider="stooq",
                method="GET",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                continue
            reader = csv.DictReader(io.StringIO(resp.text))
            for row in reader:
                close_raw = (row.get("Close") or "").strip()
                open_raw = (row.get("Open") or "").strip()
                if not close_raw or close_raw.upper() == "N/D":
                    continue
                px = Decimal(close_raw).quantize(Decimal("0.0001"))
                if px > 0:
                    prev_dec = None
                    if open_raw and open_raw.upper() != "N/D":
                        try:
                            opx = Decimal(open_raw).quantize(Decimal("0.0001"))
                            if opx > 0:
                                prev_dec = str(opx)
                        except Exception:
                            pass
                    results[sym] = (str(px), "stooq", prev_dec)
                    break
        except Exception:
            continue
    return results


def _fetch_coingecko_quotes(
    symbols: list[str],
    http_get: Callable[[str], httpx.Response] | None = None,
) -> dict[str, tuple[str, str, str | None]]:
    """Fetch crypto USD prices + 24h change via CoinGecko free API."""
    sym_to_id: dict[str, str] = {}
    for sym in symbols:
        base = _normalize_crypto_base(sym)
        if base is not None:
            sym_to_id[sym] = _COINGECKO_IDS[base]
    if not sym_to_id:
        return {}
    ids_param = ",".join(sorted(set(sym_to_id.values())))
    url = f"https://api.coingecko.com/api/v3/simple/price?ids={ids_param}&vs_currencies=usd&include_24hr_change=true"
    allowed, _reason = egress_monitor.check_outbound(url, provider="coingecko", method="GET")
    if not allowed:
        return {}
    results: dict[str, tuple[str, str, str | None]] = {}
    try:
        if http_get is not None:
            resp = http_get(url)
        else:
            with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                resp = client.get(url)
        egress_monitor.record_allowed(
            url,
            provider="coingecko",
            method="GET",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )
        if resp.status_code != 200:
            return {}
        data: dict[str, Any] = resp.json()
        for sym, cid in sym_to_id.items():
            entry = data.get(cid)
            if not isinstance(entry, dict) or entry.get("usd") is None:
                continue
            px = Decimal(str(entry["usd"])).quantize(Decimal("0.0001"))
            if px <= 0:
                continue
            prev_dec: str | None = None
            chg_pct = entry.get("usd_24h_change")
            if chg_pct is not None:
                try:
                    denom = Decimal("1") + (Decimal(str(chg_pct)) / Decimal("100"))
                    if denom > 0:
                        prev_dec = str((px / denom).quantize(Decimal("0.0001")))
                except Exception:
                    prev_dec = None
            results[sym] = (str(px), "coingecko", prev_dec)
    except Exception:
        return {}
    return results


def _fetch_stooq_history(
    symbols: list[str],
    start_date: date,
    end_date: date,
    http_get: Callable[[str], httpx.Response] | None = None,
) -> dict[str, dict[date, Decimal]]:
    """Fetch weekly historical closing prices from Stooq CSV as resilient fallback."""
    out: dict[str, dict[date, Decimal]] = {}
    d1 = start_date.strftime("%Y%m%d")
    d2 = end_date.strftime("%Y%m%d")
    for sym in symbols:
        if _normalize_crypto_base(sym) is not None or sym.strip().upper().startswith("^"):
            continue
        clean = sym.strip().lower().replace(".", "-")
        if not clean:
            continue
        url = f"https://stooq.com/q/d/l/?s={clean}.us&d1={d1}&d2={d2}&i=w"
        allowed, _reason = egress_monitor.check_outbound(url, provider="stooq", method="GET")
        if not allowed:
            break
        try:
            if http_get is not None:
                resp = http_get(url)
            else:
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    resp = client.get(url)
            egress_monitor.record_allowed(
                url,
                provider="stooq",
                method="GET",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                continue
            sym_map: dict[date, Decimal] = {}
            reader = csv.DictReader(io.StringIO(resp.text))
            for row in reader:
                dt_raw = (row.get("Date") or "").strip()
                close_raw = (row.get("Close") or "").strip()
                if not dt_raw or not close_raw or close_raw.upper() == "N/D":
                    continue
                try:
                    dt = date.fromisoformat(dt_raw[:10])
                    px = Decimal(close_raw).quantize(Decimal("0.0001"))
                    if px > 0:
                        sym_map[dt] = px
                except Exception:
                    continue
            if sym_map:
                out[sym] = sym_map
        except Exception:
            continue
    return out


def _fetch_finnhub_quotes(
    symbols: list[str],
    api_key: str,
    http_get: Callable[[str, dict[str, str]], httpx.Response] | None = None,
) -> dict[str, tuple[str, str, str | None]]:
    """Fetch real-time US equity/ETF quotes from Finnhub REST API (`X-Finnhub-Token` header)."""
    if not api_key:
        return {}
    results: dict[str, tuple[str, str, str | None]] = {}
    headers = {"X-Finnhub-Token": api_key}
    for sym in symbols:
        if _normalize_crypto_base(sym) is not None or sym.strip().upper().startswith("^"):
            continue
        clean = sym.strip().upper()
        if not clean:
            continue
        url = f"https://finnhub.io/api/v1/quote?symbol={clean}"
        allowed, _reason = egress_monitor.check_outbound(url, provider="finnhub", method="GET")
        if not allowed:
            break
        try:
            if http_get is not None:
                resp = http_get(url, headers)
            else:
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    resp = client.get(url, headers=headers)
            egress_monitor.record_allowed(
                url,
                provider="finnhub",
                method="GET",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                continue
            payload = resp.json()
            if not isinstance(payload, dict):
                continue
            c_raw = payload.get("c")
            if c_raw is None or Decimal(str(c_raw)) <= 0:
                continue
            px = Decimal(str(c_raw)).quantize(Decimal("0.0001"))
            prev_dec: str | None = None
            pc_raw = payload.get("pc")
            if pc_raw is not None:
                try:
                    pc_val = Decimal(str(pc_raw)).quantize(Decimal("0.0001"))
                    if pc_val > 0:
                        prev_dec = str(pc_val)
                except Exception:
                    prev_dec = None
            results[sym] = (str(px), "finnhub", prev_dec)
        except Exception:
            continue
    return results


def _fetch_tiingo_quotes(
    symbols: list[str],
    api_key: str,
    http_get: Callable[[str, dict[str, str]], httpx.Response] | None = None,
) -> dict[str, tuple[str, str, str | None]]:
    """Fetch batched IEX/EOD stock & ETF quotes from Tiingo REST API (`Authorization: Token` header)."""
    if not api_key:
        return {}
    equity_syms = [
        s for s in symbols if _normalize_crypto_base(s) is None and not s.strip().upper().startswith("^")
    ]
    if not equity_syms:
        return {}
    clean_map = {s.strip().upper(): s for s in equity_syms if s.strip()}
    if not clean_map:
        return {}
    tickers_param = ",".join(sorted(clean_map.keys()))
    url = f"https://api.tiingo.com/iex/?tickers={tickers_param}"
    allowed, _reason = egress_monitor.check_outbound(url, provider="tiingo", method="GET")
    if not allowed:
        return {}
    headers = {"Authorization": f"Token {api_key}"}
    results: dict[str, tuple[str, str, str | None]] = {}
    try:
        if http_get is not None:
            resp = http_get(url, headers)
        else:
            with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                resp = client.get(url, headers=headers)
        egress_monitor.record_allowed(
            url,
            provider="tiingo",
            method="GET",
            status_code=resp.status_code,
            bytes_received=len(resp.content or b""),
        )
        if resp.status_code != 200:
            return {}
        data = resp.json()
        if not isinstance(data, list):
            return {}
        for item in data:
            if not isinstance(item, dict):
                continue
            ticker = str(item.get("ticker") or "").strip().upper()
            orig_sym = clean_map.get(ticker)
            if not orig_sym:
                continue
            raw_last = item.get("tngoLast") or item.get("last")
            if raw_last is None or Decimal(str(raw_last)) <= 0:
                continue
            px = Decimal(str(raw_last)).quantize(Decimal("0.0001"))
            prev_dec: str | None = None
            raw_prev = item.get("prevClose")
            if raw_prev is not None:
                try:
                    pc_val = Decimal(str(raw_prev)).quantize(Decimal("0.0001"))
                    if pc_val > 0:
                        prev_dec = str(pc_val)
                except Exception:
                    prev_dec = None
            results[orig_sym] = (str(px), "tiingo", prev_dec)
    except Exception:
        return {}
    return results


def _fetch_tiingo_history(
    symbols: list[str],
    start_date: date,
    end_date: date,
    api_key: str,
    http_get: Callable[[str, dict[str, str]], httpx.Response] | None = None,
) -> dict[str, dict[date, Decimal]]:
    """Fetch weekly adjusted/closing historical prices from Tiingo Daily API."""
    if not api_key:
        return {}
    out: dict[str, dict[date, Decimal]] = {}
    headers = {"Authorization": f"Token {api_key}"}
    s_iso = start_date.isoformat()
    e_iso = end_date.isoformat()
    for sym in symbols:
        if _normalize_crypto_base(sym) is not None or sym.strip().upper().startswith("^"):
            continue
        clean = sym.strip().upper()
        if not clean:
            continue
        url = f"https://api.tiingo.com/tiingo/daily/{clean}/prices?startDate={s_iso}&endDate={e_iso}&resampleFreq=weekly"
        allowed, _reason = egress_monitor.check_outbound(url, provider="tiingo", method="GET")
        if not allowed:
            break
        try:
            if http_get is not None:
                resp = http_get(url, headers)
            else:
                with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                    resp = client.get(url, headers=headers)
            egress_monitor.record_allowed(
                url,
                provider="tiingo",
                method="GET",
                status_code=resp.status_code,
                bytes_received=len(resp.content or b""),
            )
            if resp.status_code != 200:
                continue
            rows = resp.json()
            if not isinstance(rows, list):
                continue
            sym_map: dict[date, Decimal] = {}
            for row in rows:
                if not isinstance(row, dict):
                    continue
                dt_raw = str(row.get("date") or "")[:10]
                px_raw = row.get("adjClose") if row.get("adjClose") is not None else row.get("close")
                if not dt_raw or px_raw is None:
                    continue
                try:
                    dt = date.fromisoformat(dt_raw)
                    px = Decimal(str(px_raw)).quantize(Decimal("0.0001"))
                    if px > 0:
                        sym_map[dt] = px
                except Exception:
                    continue
            if sym_map:
                out[sym] = sym_map
        except Exception:
            continue
    return out


def default_quote_fetcher(symbols: list[str]) -> dict[str, tuple[str, str, str | None]]:
    """Fetch latest quotes via FIN_QUOTE_PROVIDER chain (Finnhub -> Tiingo -> yfinance w/ breaker -> Stooq -> CoinGecko)."""
    clean_symbols = [s for s in symbols if _is_market_ticker(s)]
    if not clean_symbols:
        return {}
    mode = get_configured_quote_provider()
    if mode == "offline":
        return {}

    results: dict[str, tuple[str, str, str | None]] = {}
    fh_key = _get_finnhub_api_key()
    ti_key = _get_tiingo_api_key()

    if mode in ("auto", "finnhub") and fh_key:
        results.update(_fetch_finnhub_quotes(clean_symbols, fh_key))

    missing = [s for s in clean_symbols if s not in results]
    if missing and mode in ("auto", "tiingo") and ti_key:
        results.update(_fetch_tiingo_quotes(missing, ti_key))

    missing = [s for s in clean_symbols if s not in results]
    if missing and mode == "auto" and _YFINANCE_BREAKER.allow():
        allowed, _reason = egress_monitor.check_outbound("https://query1.finance.yahoo.com", provider="yfinance", method="GET")
        if not allowed:
            return {}
        try:
            import yfinance as yf  # type: ignore[import-untyped]

            tickers = yf.Tickers(" ".join(missing))
            yf_found = 0
            for sym in missing:
                try:
                    t = tickers.tickers.get(sym)
                    if t is None:
                        continue
                    info = t.fast_info
                    last_price = getattr(info, "last_price", None)
                    prev_close = getattr(info, "previous_close", None)
                    prev_dec = (
                        str(Decimal(str(prev_close)).quantize(Decimal("0.0001")))
                        if prev_close is not None and float(prev_close) > 0
                        else None
                    )
                    if last_price is not None and float(last_price) > 0:
                        results[sym] = (str(Decimal(str(last_price)).quantize(Decimal("0.0001"))), "yfinance", prev_dec)
                        yf_found += 1
                except Exception:
                    continue
            if yf_found > 0:
                _YFINANCE_BREAKER.record_success()
                egress_monitor.record_allowed("https://query1.finance.yahoo.com", provider="yfinance", method="GET", status_code=200)
            else:
                _YFINANCE_BREAKER.record_failure()
        except Exception:
            _YFINANCE_BREAKER.record_failure()

    missing = [s for s in clean_symbols if s not in results]
    if missing and mode in ("auto", "stooq"):
        results.update(_fetch_stooq_quotes(missing))
    missing = [s for s in clean_symbols if s not in results]
    if missing:
        results.update(_fetch_coingecko_quotes(missing))
    return results


def refresh_portfolio_quotes(
    db: Session,
    ctx: ViewerContext,
    quote_fetcher: QuoteFetcher | None = None,
) -> dict:
    """Refresh quotes for all securities in viewer's visible accounts and revalue holdings."""
    accounts = list(db.scalars(scoped_accounts_stmt(ctx, "household")))
    acc_ids = [a.id for a in accounts if a.is_active and not a.is_hidden]
    now_iso = datetime.now(UTC).isoformat()

    if not acc_ids:
        return {"updated_count": 0, "stale_count": 0, "as_of": now_iso}

    rows = db.execute(
        select(Holding, Security)
        .join(Security, Holding.security_id == Security.id)
        .where(Holding.account_id.in_(acc_ids))
    ).all()

    if not rows:
        return {"updated_count": 0, "stale_count": 0, "as_of": now_iso}

    symbols = sorted({sec.symbol for _h, sec in rows})
    fetcher = quote_fetcher or default_quote_fetcher
    if not db.new and not db.dirty and not db.deleted:
        db.rollback()
    fetched = fetcher(symbols)

    updated_count = 0
    stale_count = 0
    acc_market_delta: dict[str, int] = {}
    quotes_by_sec_id: dict[str, SecurityQuote] = {}

    for holding, sec in rows:
        quote = quotes_by_sec_id.get(sec.id)
        if quote is None:
            quote = db.get(SecurityQuote, sec.id)
            if quote is not None:
                quotes_by_sec_id[sec.id] = quote

        if sec.symbol in fetched:
            raw_tuple = fetched[sec.symbol]
            price_dec = raw_tuple[0]
            source = raw_tuple[1]
            prev_close_dec = raw_tuple[2] if len(raw_tuple) >= 3 else None
            if quote is None:
                quote = SecurityQuote(
                    security_id=sec.id,
                    price_decimal=price_dec,
                    previous_close_decimal=prev_close_dec,
                    as_of=now_iso,
                    source=source,
                    is_stale=False,
                )
                db.add(quote)
                quotes_by_sec_id[sec.id] = quote
            else:
                quote.price_decimal = price_dec
                if prev_close_dec is not None:
                    quote.previous_close_decimal = prev_close_dec
                quote.as_of = now_iso
                quote.source = source
                quote.is_stale = False

            old_mv = int(holding.market_value_minor or 0)
            new_mv = compute_market_value_minor(holding.quantity_decimal, price_dec)
            holding.unit_price_decimal = price_dec
            holding.market_value_minor = new_mv
            holding.quote_as_of = now_iso
            holding.price_is_stale = False
            holding.quote_source = source
            holding.as_of = now_iso
            acc_market_delta[holding.account_id] = acc_market_delta.get(holding.account_id, 0) + (new_mv - old_mv)
            updated_count += 1
        else:
            # Graceful offline fallback: retain existing unit_price_decimal and mark stale
            holding.price_is_stale = True
            if quote is not None:
                quote.is_stale = True
            stale_count += 1

    # Apply ONLY pure market-price delta to positive account balances so cash & unquoted holdings are NEVER wiped out
    for acc in accounts:
        if not acc.is_active or acc.is_hidden or acc.is_liability:
            continue
        if acc.id in acc_market_delta and acc.current_balance_minor > 0:
            acc.current_balance_minor = max(0, acc.current_balance_minor + acc_market_delta[acc.id])
            acc.last_synced_at = now_iso

    db.commit()
    return {"updated_count": updated_count, "stale_count": stale_count, "as_of": now_iso}


def default_history_fetcher(symbols: list[str], start_date: date, end_date: date) -> dict[str, dict[date, Decimal]]:
    """Fetch weekly historical closing prices via Tiingo -> yfinance (with circuit breaker) -> Stooq fallback."""
    if not symbols:
        return {}
    mode = get_configured_quote_provider()
    if mode == "offline":
        return {}
    out: dict[str, dict[date, Decimal]] = {}
    ti_key = _get_tiingo_api_key()
    if mode in ("auto", "tiingo") and ti_key:
        out.update(_fetch_tiingo_history(symbols, start_date, end_date, ti_key))

    missing = [s for s in symbols if s not in out]
    if missing and mode == "auto" and _YFINANCE_BREAKER.allow():
        allowed, _reason = egress_monitor.check_outbound("https://query1.finance.yahoo.com", provider="yfinance", method="GET")
        if not allowed:
            return {}
        try:
            import yfinance as yf  # type: ignore[import-untyped]

            df = yf.download(
                tickers=missing,
                start=start_date.isoformat(),
                end=(end_date + timedelta(days=1)).isoformat(),
                interval="1wk",
                progress=False,
                group_by="ticker",
            )
            yf_found = 0
            if df is not None and not df.empty:
                for sym in missing:
                    series = None
                    if len(missing) == 1 and "Close" in df:
                        series = df["Close"]
                    elif sym in df and "Close" in df[sym]:
                        series = df[sym]["Close"]
                    if series is None:
                        continue
                    sym_map: dict[date, Decimal] = {}
                    for idx, val in series.dropna().items():
                        try:
                            dt = idx.date() if hasattr(idx, "date") else date.fromisoformat(str(idx)[:10])
                            price = Decimal(str(float(val)))
                            if price > 0:
                                sym_map[dt] = price
                        except Exception:
                            continue
                    if sym_map:
                        out[sym] = sym_map
                        yf_found += 1
            if yf_found > 0:
                _YFINANCE_BREAKER.record_success()
            else:
                _YFINANCE_BREAKER.record_failure()
        except Exception:
            _YFINANCE_BREAKER.record_failure()

    missing = [s for s in symbols if s not in out]
    if missing and mode in ("auto", "stooq"):
        out.update(_fetch_stooq_history(missing, start_date, end_date))
    return out


def _fetch_intraday_raw_bars(clean_syms: tuple[str, ...]) -> dict[str, list[tuple[datetime, Decimal]]]:
    """Fetch 5d/5m intraday bars synchronously and update _INTRADAY_CACHE."""
    raw_bars: dict[str, list[tuple[datetime, Decimal]]] = {}
    try:
        import yfinance as yf  # type: ignore[import-untyped]

        df = yf.download(
            tickers=list(clean_syms),
            period="5d",
            interval="5m",
            progress=False,
            group_by="ticker",
        )
        if df is not None and not df.empty:
            for sym in clean_syms:
                series = None
                if len(clean_syms) == 1 and "Close" in df:
                    series = df["Close"]
                elif sym in df and "Close" in df[sym]:
                    series = df[sym]["Close"]
                if series is None:
                    continue

                bars: list[tuple[datetime, Decimal]] = []
                for idx, val in series.dropna().items():
                    try:
                        dt = idx.to_pydatetime() if hasattr(idx, "to_pydatetime") else datetime.fromisoformat(str(idx)[:19])
                        price = Decimal(str(float(val)))
                        if price > 0:
                            bars.append((dt, price))
                    except Exception:
                        continue
                if bars:
                    bars.sort(key=lambda b: b[0])
                    raw_bars[sym] = bars
        if raw_bars:
            _YFINANCE_BREAKER.record_success()
        else:
            _YFINANCE_BREAKER.record_failure()
    except Exception:
        _YFINANCE_BREAKER.record_failure()
        return {}

    with _INTRADAY_CACHE_LOCK:
        _INTRADAY_CACHE[clean_syms] = (time.monotonic(), raw_bars)
    try:
        from app.services.analytics import net_worth as nw_mod

        nw_mod._HISTORY_CACHE.clear()
    except Exception:
        pass
    return raw_bars


def _slice_intraday_bars(
    raw_bars: dict[str, list[tuple[datetime, Decimal]]],
    range_key: str,
) -> dict[str, list[tuple[str, Decimal]]]:
    out: dict[str, list[tuple[str, Decimal]]] = {}
    for sym, bars in raw_bars.items():
        if not bars:
            continue
        if range_key == "1D":
            latest_day = max(b[0].date() for b in bars)
            sel = [b for b in bars if b[0].date() == latest_day]
        else:
            sel = bars[::3]
            if sel and sel[-1][0] != bars[-1][0]:
                sel.append(bars[-1])
        out[sym] = [(b[0].strftime("%Y-%m-%dT%H:%M:%S"), b[1]) for b in sel]
    return out


def default_intraday_fetcher(
    symbols: list[str],
    range_key: str,
    *,
    allow_blocking: bool = False,
) -> dict[str, list[tuple[str, Decimal]]]:
    """Fetch 5d/5m intraday bars via yfinance (300s TTL SWR cache) and slice for 1D (5m) or 1W (15m)."""
    if not symbols or range_key not in ("1D", "1W"):
        return {}

    clean_syms = tuple(sorted({s.strip().upper() for s in symbols if _is_market_ticker(s)}))
    if not clean_syms:
        return {}

    now_mono = time.monotonic()
    with _INTRADAY_CACHE_LOCK:
        cached = _INTRADAY_CACHE.get(clean_syms)
    if cached is not None and (now_mono - cached[0]) < _INTRADAY_CACHE_TTL_SECONDS:
        return _slice_intraday_bars(cached[1], range_key)
    if get_configured_quote_provider() != "auto" or not _YFINANCE_BREAKER.allow():
        return _slice_intraday_bars(cached[1], range_key) if cached is not None else {}

    allowed, _reason = egress_monitor.check_outbound("https://query1.finance.yahoo.com", provider="yfinance", method="GET")
    if not allow_blocking:
        if allowed:
            should_spawn = False
            with _INTRADAY_CACHE_LOCK:
                if clean_syms not in _INTRADAY_IN_FLIGHT:
                    _INTRADAY_IN_FLIGHT.add(clean_syms)
                    should_spawn = True
            if should_spawn:
                def _bg_refresh() -> None:
                    try:
                        _fetch_intraday_raw_bars(clean_syms)
                    finally:
                        with _INTRADAY_CACHE_LOCK:
                            _INTRADAY_IN_FLIGHT.discard(clean_syms)

                threading.Thread(target=_bg_refresh, daemon=True).start()
        return _slice_intraday_bars(cached[1], range_key) if cached is not None else {}

    if not allowed:
        return _slice_intraday_bars(cached[1], range_key) if cached is not None else {}
    raw_bars = _fetch_intraday_raw_bars(clean_syms)
    return _slice_intraday_bars(raw_bars, range_key)


def backfill_portfolio_history(
    db: Session,
    ctx: ViewerContext,
    *,
    years: int = 5,
    history_fetcher: HistoryFetcher | None = None,
) -> dict[str, int]:
    """Backfill weekly/monthly BalanceSnapshot(source='market_backfill') rows for held securities."""
    accounts = [
        a
        for a in db.scalars(scoped_accounts_stmt(ctx, "household"))
        if a.is_active and not a.is_hidden and a.account_class in ("investment", "retirement")
    ]
    if not accounts:
        return {"accounts_backfilled": 0, "snapshots_written": 0, "tickers_priced": 0}

    acc_ids = [a.id for a in accounts]
    rows = db.execute(
        select(Holding, Security)
        .join(Security, Holding.security_id == Security.id)
        .where(and_(Holding.account_id.in_(acc_ids), Security.symbol != "CASH/FUND"))
    ).all()
    if not rows:
        return {"accounts_backfilled": 0, "snapshots_written": 0, "tickers_priced": 0}

    holdings_by_acc: dict[str, list[tuple[Holding, Security]]] = {}
    symbols_set: set[str] = set()
    for h, sec in rows:
        holdings_by_acc.setdefault(h.account_id, []).append((h, sec))
        symbols_set.add(sec.symbol)

    today = date.today()
    start_date = (
        date(today.year - years, today.month, 1)
        if today.month != 2 or today.day != 29
        else date(today.year - years, 2, 28)
    )
    fetcher = history_fetcher or default_history_fetcher
    price_map = fetcher(sorted(symbols_set), start_date, today)
    if not price_map:
        return {"accounts_backfilled": 0, "snapshots_written": 0, "tickers_priced": 0}

    all_hist_dates = sorted({d for sym_d in price_map.values() for d in sym_d.keys() if start_date <= d < today})
    if not all_hist_dates:
        return {"accounts_backfilled": 0, "snapshots_written": 0, "tickers_priced": len(price_map)}

    accounts_backfilled = 0
    snapshots_written = 0

    for acc in accounts:
        acc_holdings = holdings_by_acc.get(acc.id, [])
        if not acc_holdings:
            continue
        existing_snaps = {
            s.snapshot_date: s
            for s in db.scalars(select(BalanceSnapshot).where(BalanceSnapshot.account_id == acc.id))
        }
        current_holdings_mv_minor = sum(h.market_value_minor for h, _ in acc_holdings)
        residual_cash_minor = max(0, acc.current_balance_minor - current_holdings_mv_minor)
        acc_wrote = False
        for d in all_hist_dates:
            existing = existing_snaps.get(d)
            if existing is not None and existing.source != "market_backfill":
                continue  # Never overwrite manual or plaid snapshots
            total_val = Decimal(residual_cash_minor) / Decimal("100")
            any_priced = False
            for h, sec in acc_holdings:
                sym_prices = price_map.get(sec.symbol)
                prior_dates = [pd for pd in sym_prices.keys() if pd <= d] if sym_prices else []
                if prior_dates:
                    close_px = sym_prices[max(prior_dates)]  # type: ignore[index]
                    qty = Decimal(h.quantity_decimal or "0")
                    total_val += qty * close_px
                    any_priced = True
                else:
                    # Preserve unpriced/529/money-market holdings instead of dropping them to $0
                    total_val += Decimal(h.market_value_minor) / Decimal("100")
            if not any_priced:
                continue
            mv_minor = int((total_val * Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))
            if existing is not None:
                existing.balance_minor = mv_minor
            else:
                db.add(
                    BalanceSnapshot(
                        account_id=acc.id,
                        snapshot_date=d,
                        balance_minor=mv_minor,
                        source="market_backfill",
                    )
                )
            snapshots_written += 1
            acc_wrote = True
        if acc_wrote:
            accounts_backfilled += 1

    db.commit()
    return {
        "accounts_backfilled": accounts_backfilled,
        "snapshots_written": snapshots_written,
        "tickers_priced": len(price_map),
    }


# ---------------------------------------------------------------------------
# Trailing 10Y Holdings Return Stats (v3.23.8) — 24h TTL cache + curated ref
# ---------------------------------------------------------------------------

_HOLDINGS_10Y_TTL_SECONDS = 86400.0
_HOLDINGS_10Y_CAP_BPS = 2500
_HOLDINGS_10Y_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_HOLDINGS_10Y_LOCK = threading.Lock()
_HOLDINGS_10Y_IN_FLIGHT: set[str] = set()

# Curated trailing 10-year (2016–2025) annualized total-return & dividend-yield reference (integer bps)
# Format: SYMBOL -> (raw_return_10y_bps, dividend_yield_bps)
_CURATED_10Y_REFERENCE: dict[str, tuple[int, int]] = {
    "VOO": (1340, 140),
    "VTI": (1280, 150),
    "SPY": (1330, 140),
    "QQQ": (1860, 60),
    "VXUS": (720, 300),
    "BND": (190, 350),
    "AGG": (190, 350),
    "SGOV": (220, 420),
    "VNQ": (540, 400),
    "SCHD": (1150, 340),
    "VGT": (2050, 65),
    "VUG": (1620, 55),
    "VTV": (1040, 240),
    "SCHG": (1680, 45),
    "FXAIX": (1340, 140),
    "FSKAX": (1280, 150),
    "VFIAX": (1340, 140),
    "VTSAX": (1280, 150),
    "SPAXX": (220, 420),
    "VMFXX": (220, 420),
    "AAPL": (2450, 50),
    "MSFT": (2580, 75),
    "GOOG": (1890, 20),
    "GOOGL": (1890, 20),
    "AMZN": (1980, 0),
    "NVDA": (6800, 3),
    "META": (1920, 35),
    "TSLA": (3400, 0),
    "BRK.B": (1320, 0),
    "NFLX": (2450, 0),
    "AVGO": (3250, 150),
    "AMD": (3800, 0),
    "COST": (2050, 55),
    "JPM": (1650, 220),
    "UNH": (1580, 150),
    "V": (1620, 75),
    "MA": (1820, 60),
}


def _build_holding_10y_entry(
    symbol: str,
    raw_return_10y_bps: int,
    dividend_yield_bps: int,
    *,
    years_observed: float,
    source: str,
) -> dict[str, Any]:
    capped = raw_return_10y_bps > _HOLDINGS_10Y_CAP_BPS
    return {
        "symbol": symbol,
        "raw_return_10y_bps": int(raw_return_10y_bps),
        "return_10y_bps": _HOLDINGS_10Y_CAP_BPS if capped else int(raw_return_10y_bps),
        "dividend_yield_bps": max(0, int(dividend_yield_bps)),
        "capped": capped,
        "years_observed": round(float(years_observed), 2),
        "source": source,
    }


def _refresh_holdings_10y_background(
    symbols: list[str],
    history_fetcher: HistoryFetcher | None = None,
) -> None:
    try:
        fetcher = history_fetcher or default_history_fetcher
        end_dt = date.today()
        start_dt = end_dt - timedelta(days=3653)
        price_map = fetcher(symbols, start_dt, end_dt) or {}
        now_mono = time.monotonic()
        for sym in symbols:
            series = price_map.get(sym) or {}
            if len(series) < 2:
                continue
            d_min = min(series.keys())
            d_max = max(series.keys())
            years = (d_max - d_min).days / 365.25
            if years < 3.0:
                continue
            p_start = float(series[d_min])
            p_end = float(series[d_max])
            if p_start <= 0 or p_end <= 0:
                continue
            cagr = (p_end / p_start) ** (1.0 / years) - 1.0
            raw_bps = max(-5000, min(15000, int(round(cagr * 10000))))
            ref = _CURATED_10Y_REFERENCE.get(sym)
            div_bps = ref[1] if ref else 100
            entry = _build_holding_10y_entry(
                sym,
                raw_bps,
                div_bps,
                years_observed=years,
                source="actual_10y",
            )
            with _HOLDINGS_10Y_LOCK:
                _HOLDINGS_10Y_CACHE[sym] = (now_mono + _HOLDINGS_10Y_TTL_SECONDS, entry)
    except Exception:
        pass
    finally:
        with _HOLDINGS_10Y_LOCK:
            for sym in symbols:
                _HOLDINGS_10Y_IN_FLIGHT.discard(sym)


def get_holdings_10y_return_stats(
    symbols: list[str],
    *,
    allow_live_fetch: bool = True,
    history_fetcher: HistoryFetcher | None = None,
) -> dict[str, dict[str, Any]]:
    """Return cached/curated 10Y total-return stats per ticker; trigger non-blocking background refresh for unknown tickers."""
    norm_syms = list(dict.fromkeys((s or "").strip().upper() for s in symbols if (s or "").strip()))
    if not norm_syms:
        return {}

    now_mono = time.monotonic()
    out: dict[str, dict[str, Any]] = {}
    to_fetch: list[str] = []

    with _HOLDINGS_10Y_LOCK:
        for sym in norm_syms:
            cached = _HOLDINGS_10Y_CACHE.get(sym)
            if cached is not None and cached[0] > now_mono:
                out[sym] = dict(cached[1])
                continue
            ref = _CURATED_10Y_REFERENCE.get(sym)
            if ref is not None:
                entry = _build_holding_10y_entry(
                    sym,
                    ref[0],
                    ref[1],
                    years_observed=10.0,
                    source="reference_10y",
                )
                _HOLDINGS_10Y_CACHE[sym] = (now_mono + _HOLDINGS_10Y_TTL_SECONDS, entry)
                out[sym] = dict(entry)
                continue
            if (
                allow_live_fetch
                and get_configured_quote_provider() != "offline"
                and _is_market_ticker(sym)
                and sym not in _HOLDINGS_10Y_IN_FLIGHT
            ):
                _HOLDINGS_10Y_IN_FLIGHT.add(sym)
                to_fetch.append(sym)

    if to_fetch:
        t = threading.Thread(
            target=_refresh_holdings_10y_background,
            args=(to_fetch, history_fetcher),
            daemon=True,
        )
        t.start()

    return out
