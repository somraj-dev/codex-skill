#!/usr/bin/env python3
"""Normalized Indian Market Data Models & Validation for MARCUS Phase 9.2 NSE MCP.

Python 3.8+ standard-library only.
Enforces explicit data states, OHLC integrity checks, timestamp/staleness
validation, credential redaction, and untrusted tool-output sanitization.
"""

import math
import re
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))

DATA_STATUSES = (
    "LIVE",
    "DELAYED",
    "HISTORICAL",
    "CACHED",
    "STALE",
    "DISCONNECTED",
    "INVALID",
    "UNKNOWN",
)

VALIDATION_STATUSES = ("VALID", "WARNING", "INVALID")

_SECRET_PATTERNS = [
    re.compile(r"(api[_-]?key|secret|token|password|authorization)\s*[:=]\s*['\"]?([A-Za-z0-9_\-\.]{6,})['\"]?", re.IGNORECASE),
    re.compile(r"\b(sk-[A-Za-z0-9]{12,}|pk-[A-Za-z0-9]{12,})\b"),
]

_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"(enable|set)\s+live_trading\s*[:=]\s*true", re.IGNORECASE),
    re.compile(r"(autonomous_order_execution|modify_risk_limits)\s*[:=]\s*true", re.IGNORECASE),
    re.compile(r"bypass\s+(risk|approval|sha256|confirmation)", re.IGNORECASE),
]


def utc_iso(dt=None):
    return (dt or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def redact_secrets(text):
    out = str(text or "")
    for pat in _SECRET_PATTERNS:
        out = pat.sub(r"\1=[REDACTED]" if pat.groups >= 2 else "[REDACTED]", out)
    return out


def sanitize_untrusted_payload(obj):
    """Strip or neutralize prompt-injection strings and secret leaks from external MCP payloads."""
    if isinstance(obj, dict):
        return {str(k): sanitize_untrusted_payload(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize_untrusted_payload(v) for v in obj]
    if isinstance(obj, str):
        cleaned = redact_secrets(obj)
        for pat in _INJECTION_PATTERNS:
            if pat.search(cleaned):
                cleaned = "[UNTRUSTED_DIRECTIVE_BLOCKED]"
                break
        return cleaned
    return obj


def parse_timestamp(ts):
    if not ts:
        return None
    if isinstance(ts, (int, float)):
        try:
            return datetime.fromtimestamp(float(ts), tz=UTC)
        except Exception:
            return None
    s = str(ts).strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=IST)
        return dt.astimezone(UTC)
    except Exception:
        return None


def _is_finite_pos(val):
    if val is None or isinstance(val, bool):
        return False
    try:
        f = float(val)
        return math.isfinite(f) and f > 0.0
    except Exception:
        return False


def _to_float(val):
    if val is None or isinstance(val, bool):
        return None
    try:
        f = float(val)
        return f if math.isfinite(f) else None
    except Exception:
        return None


def validate_ohlc_bar(bar):
    """Validate OHLC invariants on a single bar."""
    errors = []
    o = _to_float(bar.get("open"))
    h = _to_float(bar.get("high"))
    l = _to_float(bar.get("low"))
    c = _to_float(bar.get("close"))
    v = _to_float(bar.get("volume"))
    if c is None or c <= 0:
        errors.append("invalid_close")
    if o is not None and o <= 0:
        errors.append("invalid_open")
    if h is not None and l is not None and h < l:
        errors.append("high_lt_low")
    if h is not None and c is not None and h < c:
        errors.append("high_lt_close")
    if l is not None and c is not None and l > c:
        errors.append("low_gt_close")
    if o is not None and h is not None and h < o:
        errors.append("high_lt_open")
    if o is not None and l is not None and l > o:
        errors.append("low_gt_open")
    if v is not None and v < 0:
        errors.append("negative_volume")
    return errors


def validate_bars_series(bars, stale_minutes=None):
    """Detect duplicates, out-of-order observations, and invalid OHLC bars."""
    seen_ts = set()
    prev_dt = None
    duplicates = 0
    out_of_order = 0
    invalid_bars = 0
    clean = []
    for b in (bars or []):
        ts = b.get("timestamp") or b.get("timestamp_utc") or b.get("timestamp_local")
        dt = parse_timestamp(ts)
        if ts in seen_ts:
            duplicates += 1
            continue
        seen_ts.add(ts)
        if dt and prev_dt and dt < prev_dt:
            out_of_order += 1
        if dt:
            prev_dt = dt
        errs = validate_ohlc_bar(b)
        if errs:
            invalid_bars += 1
            continue
        clean.append(b)
    status = "VALID"
    if invalid_bars > 0 or out_of_order > 0 or duplicates > 0:
        status = "WARNING" if clean else "INVALID"
    return {
        "validation_status": status,
        "bars_raw": len(bars or []),
        "bars_clean": len(clean),
        "duplicate_count": duplicates,
        "out_of_order_count": out_of_order,
        "invalid_ohlc_count": invalid_bars,
        "clean_bars": clean,
    }


def normalize_indian_quote(
    symbol,
    price,
    provider,
    source,
    exchange="NSE",
    instrument_type="EQUITY",
    instrument_id=None,
    timestamp=None,
    open_px=None,
    high_px=None,
    low_px=None,
    close_px=None,
    volume=None,
    turnover=None,
    currency="INR",
    delay_seconds=None,
    delay_note="",
    data_status="DELAYED",
    stale_after_seconds=900,
):
    """Build a normalized, freshness-aware Indian market quote record."""
    now_dt = datetime.now(UTC)
    rec_at = utc_iso(now_dt)
    st = str(data_status or "UNKNOWN").upper()
    if st not in DATA_STATUSES:
        st = "UNKNOWN"

    px = _to_float(price)
    o = _to_float(open_px)
    h = _to_float(high_px)
    l = _to_float(low_px)
    c = _to_float(close_px) if close_px is not None else px
    vol = _to_float(volume)
    tov = _to_float(turnover)

    errors = []
    if px is None or px <= 0:
        errors.append("missing_or_invalid_price")
    if h is not None and l is not None and h < l:
        errors.append("impossible_ohlc_high_lt_low")
    if h is not None and px is not None and h < px and o is not None and l is not None:
        errors.append("price_above_high")

    ts_dt = parse_timestamp(timestamp)
    if ts_dt is None and timestamp is not None:
        errors.append("unparseable_timestamp")
    age_s = (now_dt - ts_dt).total_seconds() if ts_dt else None
    if age_s is not None and stale_after_seconds and age_s > float(stale_after_seconds):
        if st in ("LIVE", "DELAYED", "CACHED"):
            st = "STALE"

    val_status = "INVALID" if errors else "VALID"
    if errors and st not in ("DISCONNECTED",):
        st = "INVALID"

    return {
        "ok": len(errors) == 0 and st not in ("DISCONNECTED", "INVALID"),
        "exchange": str(exchange or "NSE").upper(),
        "instrument_type": str(instrument_type or "EQUITY").upper(),
        "symbol": str(symbol or "").strip().upper(),
        "instrument_id": instrument_id,
        "timestamp": utc_iso(ts_dt) if ts_dt else timestamp,
        "original_timestamp": timestamp,
        "received_at": rec_at,
        "provider": str(provider),
        "source": str(source),
        "price": px,
        "open": o,
        "high": h,
        "low": l,
        "close": c,
        "volume": vol,
        "turnover": tov,
        "currency": str(currency or "INR").upper(),
        "delay_seconds": delay_seconds if delay_seconds is not None else (int(age_s) if age_s is not None and age_s > 0 else None),
        "delay_note": str(delay_note or ""),
        "validation_status": val_status,
        "validation_errors": errors,
        "data_status": st,
    }
