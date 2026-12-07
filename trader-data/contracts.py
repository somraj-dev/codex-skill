"""Shared versioned data contracts for Somraj Codex Trading Terminal.

Python 3.8+ standard-library only (no zoneinfo, PEP 585 generics, or match).
All new modules exchange versioned JSON payloads using these contracts while
preserving backward compatibility with existing trader/*.json state files.
"""

from datetime import datetime, timedelta, timezone

SCHEMA_VERSION = "1.0.0"

UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))


def _nth_weekday_of_month(year, month, weekday, nth):
    first = datetime(year, month, 1)
    offset = (weekday - first.weekday()) % 7
    day = 1 + offset + (nth - 1) * 7
    return datetime(year, month, day)


def eastern_offset(utc_dt):
    """Return US Eastern UTC offset (-4h EDT / -5h EST) for a UTC datetime."""
    if utc_dt.tzinfo is None:
        utc_dt = utc_dt.replace(tzinfo=UTC)
    else:
        utc_dt = utc_dt.astimezone(UTC)
    year = utc_dt.year
    # 2nd Sunday in March at 07:00 UTC (02:00 EST)
    dst_start = _nth_weekday_of_month(year, 3, 6, 2).replace(hour=7, tzinfo=UTC)
    # 1st Sunday in November at 06:00 UTC (02:00 EDT)
    dst_end = _nth_weekday_of_month(year, 11, 6, 1).replace(hour=6, tzinfo=UTC)
    if dst_start <= utc_dt < dst_end:
        return timedelta(hours=-4)
    return timedelta(hours=-5)


def to_eastern(dt):
    """Convert an aware or UTC-assumed datetime to US Eastern fixed offset."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    utc_dt = dt.astimezone(UTC)
    offset = eastern_offset(utc_dt)
    return utc_dt.astimezone(timezone(offset))


def to_ist(dt):
    """Convert an aware or UTC-assumed datetime to India Standard Time (+05:30)."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(IST)


def to_market_time(dt, market="us"):
    """Convert a datetime to the canonical market timezone (ET for US, IST for NSE)."""
    m = (market or "us").strip().lower()
    if m in ("nse", "in", "india"):
        return to_ist(dt)
    return to_eastern(dt)


def market_timezone_name(market="us"):
    m = (market or "us").strip().lower()
    if m in ("nse", "in", "india"):
        return "Asia/Kolkata"
    return "America/New_York"


def infer_market(symbol, market=None):
    """Infer 'nse' or 'us' from explicit market flag or symbol suffix."""
    if market:
        m = market.strip().lower()
        if m in ("nse", "in", "india"):
            return "nse"
        if m in ("us", "usa", "nyse", "nasdaq"):
            return "us"
    sym = (symbol or "").strip().upper()
    if sym.endswith(".NS") or sym.endswith(".BO") or sym in ("^NSEI", "^NSEBANK", "^CNXIT"):
        return "nse"
    return "us"


def normalize_symbol(symbol, market=None):
    """Normalize a ticker symbol for US or NSE markets."""
    sym = (symbol or "").strip().upper()
    if not sym:
        raise ValueError("Symbol cannot be empty")
    mkt = infer_market(sym, market)
    if mkt == "nse":
        if not sym.startswith("^") and not (sym.endswith(".NS") or sym.endswith(".BO")):
            sym = sym + ".NS"
    return sym, mkt


def parse_timestamp(value, default_tz=UTC):
    """Parse an ISO-8601 string or epoch seconds into a UTC datetime."""
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(float(value), tz=UTC)
    if isinstance(value, datetime):
        if value.tzinfo is None:
            return value.replace(tzinfo=default_tz).astimezone(UTC)
        return value.astimezone(UTC)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=default_tz)
        return dt.astimezone(UTC)
    raise ValueError("Unsupported timestamp: %r" % (value,))


def utc_iso(dt):
    """Format a datetime as ISO-8601 UTC string with Z suffix."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_data_quality_report(
    symbol,
    market,
    provider,
    interval,
    bars_raw,
    bars_clean,
    duplicate_count,
    invalid_ohlc_count,
    missing_intervals,
    stale_minutes,
    is_fresh,
    warnings=None,
):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "data_quality_report",
        "symbol": symbol,
        "market": market,
        "provider": provider,
        "interval": interval,
        "bars_raw": int(bars_raw),
        "bars_clean": int(bars_clean),
        "duplicate_count": int(duplicate_count),
        "invalid_ohlc_count": int(invalid_ohlc_count),
        "missing_intervals": list(missing_intervals),
        "missing_count": len(missing_intervals),
        "stale_minutes": round(float(stale_minutes), 2) if stale_minutes is not None else None,
        "is_fresh": bool(is_fresh),
        "warnings": list(warnings or []),
    }


def make_ohlcv_series(
    symbol,
    market,
    provider,
    data_class,
    interval,
    bars,
    quality,
    adjusted=False,
    corporate_actions=None,
    fallback_chain=None,
    fetched_at=None,
):
    if data_class == "real_time":
        raise ValueError("Refusing to label unverified feed as real_time")
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "ohlcv_series",
        "symbol": symbol,
        "market": market,
        "timezone": market_timezone_name(market),
        "provider": provider,
        "data_class": data_class,
        "interval": interval,
        "adjusted": bool(adjusted),
        "corporate_actions": corporate_actions or {"splits": [], "dividends": []},
        "fallback_chain": list(fallback_chain or [provider]),
        "fetched_at": fetched_at or utc_iso(datetime.now(UTC)),
        "bars": list(bars),
        "quality": quality,
    }


def make_quant_signal(
    strategy,
    symbols,
    market,
    direction,
    score,
    confidence,
    metrics,
    as_of,
    advisory_only=True,
):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "quant_signal",
        "strategy": strategy,
        "symbols": list(symbols),
        "market": market,
        "direction": direction,
        "score": round(float(score), 6),
        "confidence": round(float(confidence), 4),
        "metrics": dict(metrics or {}),
        "as_of": as_of,
        "advisory_only": bool(advisory_only),
    }


def make_strategy_config(name, market, interval, symbols, params, risk=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "strategy_config",
        "name": name,
        "market": market,
        "interval": interval,
        "symbols": list(symbols),
        "params": dict(params or {}),
        "risk": dict(risk or {}),
    }


def make_backtest_result(
    strategy,
    market,
    symbols,
    interval,
    start_date,
    end_date,
    metrics,
    benchmark,
    trades,
    assumptions,
    seed=None,
):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "backtest_result",
        "strategy": strategy,
        "market": market,
        "symbols": list(symbols),
        "interval": interval,
        "start_date": start_date,
        "end_date": end_date,
        "metrics": dict(metrics or {}),
        "benchmark": dict(benchmark or {}),
        "trades": list(trades or []),
        "assumptions": dict(assumptions or {}),
        "seed": seed,
        "disclaimer": "Historical backtests do not guarantee future performance.",
    }


def make_portfolio_snapshot(as_of, market, cash, equity, positions, metrics, warnings=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "portfolio_snapshot",
        "as_of": as_of,
        "market": market,
        "cash": round(float(cash), 2),
        "equity": round(float(equity), 2),
        "positions": list(positions or []),
        "metrics": dict(metrics or {}),
        "warnings": list(warnings or []),
    }


def make_journal_entry(entry_id, timestamp, symbol, market, stage, payload, strategy=None):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "journal_entry",
        "entry_id": entry_id,
        "timestamp": timestamp,
        "symbol": symbol,
        "market": market,
        "stage": stage,
        "strategy": strategy or "manual",
        "payload": dict(payload or {}),
    }


def make_regime_state(as_of, market, benchmark, trend_regime, vol_regime, risk_sentiment, metrics):
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "regime_state",
        "as_of": as_of,
        "market": market,
        "benchmark": benchmark,
        "trend_regime": trend_regime,
        "vol_regime": vol_regime,
        "risk_sentiment": risk_sentiment,
        "metrics": dict(metrics or {}),
        "auto_modify_risk": False,
    }
