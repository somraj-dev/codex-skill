#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 2 — Market Data Models, Validation, Freshness & Dataset Identity.

Python 3.8+ standard-library only.
Preserves original source prices (never silently deletes/modifies outliers),
computes canonical SHA-256 dataset identities, and performs session-aware
freshness classification (distinguishing weekends, holidays, and closed sessions).
"""

import hashlib
import json
import math
from datetime import datetime, time as dtime, timedelta, timezone

UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30))
ET_STD = timezone(timedelta(hours=-5))

VALIDATION_VERSION = "10.2.0"
NORMALIZATION_VERSION = "10.2.0"
DATASET_SCHEMA_VERSION = "10.2.0"

VALIDATION_STATES = (
    "VALID",
    "VALID_WITH_WARNINGS",
    "DEGRADED",
    "INVALID",
    "INSUFFICIENT_DATA",
)

FRESHNESS_STATES = (
    "LIVE",
    "DELAYED",
    "HISTORICAL",
    "CACHED",
    "STALE",
    "UNKNOWN",
)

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


def utc_iso(dt=None):
    return (dt or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_ts(ts):
    if ts is None or ts == "":
        return None
    if isinstance(ts, (int, float)) and not isinstance(ts, bool):
        if not math.isfinite(float(ts)):
            return None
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
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def build_market_data_request(
    symbol,
    exchange=None,
    asset_class=None,
    timeframe="1d",
    start_date=None,
    end_date=None,
    range_str="6mo",
    data_type="historical",
    preferred_provider=None,
    allow_fallback=True,
    max_age_seconds=None,
    min_quality="DEGRADED",
    accept_delayed=True,
    require_realtime=False,
):
    """Construct a validated MarketDataRequest dict."""
    sym = str(symbol or "").strip().upper()
    if not sym:
        raise ValueError("MarketDataRequest requires a non-empty symbol")
    if start_date and end_date and str(start_date) > str(end_date):
        raise ValueError("Invalid date range: start_date ({0}) > end_date ({1})".format(start_date, end_date))
    return {
        "schema_version": DATASET_SCHEMA_VERSION,
        "symbol": sym,
        "exchange": exchange.upper() if exchange else None,
        "asset_class": asset_class.upper() if asset_class else None,
        "timeframe": str(timeframe or "1d"),
        "start_date": start_date,
        "end_date": end_date,
        "range_str": str(range_str or "6mo"),
        "data_type": str(data_type or "historical").lower(),
        "preferred_provider": preferred_provider,
        "allow_fallback": bool(allow_fallback),
        "max_age_seconds": int(max_age_seconds) if max_age_seconds is not None else None,
        "min_quality": str(min_quality or "DEGRADED").upper(),
        "accept_delayed": bool(accept_delayed) and not bool(require_realtime),
        "require_realtime": bool(require_realtime),
    }


def compute_dataset_identity(
    bars,
    provider,
    symbol,
    exchange,
    timeframe,
    transformations=None,
):
    """Compute canonical SHA-256 dataset identity for reproducible research."""
    canonical_bars = []
    for b in (bars or []):
        canonical_bars.append({
            "t": b.get("timestamp_utc") or b.get("timestamp") or b.get("timestamp_local"),
            "o": b.get("open"),
            "h": b.get("high"),
            "l": b.get("low"),
            "c": b.get("close"),
            "v": b.get("volume"),
        })
    payload = {
        "schema_version": DATASET_SCHEMA_VERSION,
        "validation_version": VALIDATION_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "provider": str(provider or "unknown"),
        "symbol": str(symbol or "").upper(),
        "exchange": str(exchange or "").upper(),
        "timeframe": str(timeframe or "1d"),
        "transformations": list(transformations or []),
        "bars": canonical_bars,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return {
        "dataset_id": "DS-{0}".format(digest[:16].upper()),
        "sha256": digest,
        "schema_version": DATASET_SCHEMA_VERSION,
        "validation_version": VALIDATION_VERSION,
        "normalization_version": NORMALIZATION_VERSION,
        "bar_count": len(canonical_bars),
    }


def _finite_num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except Exception:
        return None


def validate_ohlcv_dataset(
    bars,
    symbol,
    interval="1d",
    start_date=None,
    end_date=None,
    outlier_pct=50.0,
    is_index=False,
    min_bars=1,
):
    """Comprehensive deterministic OHLCV validation preserving original outlier values."""
    if bars is None or not isinstance(bars, list):
        return {
            "validation_status": "INVALID",
            "bars_raw": 0,
            "bars_clean": 0,
            "errors": ["bars_not_a_list"],
            "warnings": [],
            "outliers": [],
            "missing_intervals": [],
            "duplicate_count": 0,
            "out_of_order_count": 0,
            "invalid_candle_count": 0,
            "incomplete_candle_count": 0,
            "clean_bars": [],
        }

    if len(bars) == 0:
        return {
            "validation_status": "INSUFFICIENT_DATA",
            "bars_raw": 0,
            "bars_clean": 0,
            "errors": ["empty_bars"],
            "warnings": [],
            "outliers": [],
            "missing_intervals": [],
            "duplicate_count": 0,
            "out_of_order_count": 0,
            "invalid_candle_count": 0,
            "incomplete_candle_count": 0,
            "clean_bars": [],
        }

    if start_date and end_date and str(start_date) > str(end_date):
        return {
            "validation_status": "INVALID",
            "bars_raw": len(bars),
            "bars_clean": 0,
            "errors": ["invalid_date_range"],
            "warnings": [],
            "outliers": [],
            "missing_intervals": [],
            "duplicate_count": 0,
            "out_of_order_count": 0,
            "invalid_candle_count": 0,
            "incomplete_candle_count": 0,
            "clean_bars": [],
        }

    errors = []
    warnings = []
    outliers = []
    missing_intervals = []
    seen_ts = set()
    prev_dt = None
    prev_close = None
    duplicate_count = 0
    out_of_order_count = 0
    invalid_candle_count = 0
    incomplete_candle_count = 0
    clean_bars = []

    iv_minutes = {"1m": 1, "2m": 2, "5m": 5, "15m": 15, "30m": 30, "60m": 60, "1h": 60}.get(str(interval))

    for idx, bar in enumerate(bars):
        if not isinstance(bar, dict):
            invalid_candle_count += 1
            continue
        ts_raw = bar.get("timestamp_utc") or bar.get("timestamp") or bar.get("timestamp_local")
        dt = parse_ts(ts_raw)
        if dt is None:
            invalid_candle_count += 1
            errors.append("invalid_timestamp_at_{0}".format(idx))
            continue

        ts_key = utc_iso(dt)
        if ts_key in seen_ts:
            duplicate_count += 1
            warnings.append("duplicate_timestamp:{0}".format(ts_key))
            continue
        seen_ts.add(ts_key)

        if prev_dt is not None and dt < prev_dt:
            out_of_order_count += 1
            warnings.append("out_of_order_timestamp:{0}".format(ts_key))

        if iv_minutes and prev_dt is not None:
            diff_m = (dt - prev_dt).total_seconds() / 60.0
            if diff_m > iv_minutes * 1.5 and diff_m <= iv_minutes * 12:
                missing_intervals.append({"after": utc_iso(prev_dt), "before": ts_key, "gap_minutes": round(diff_m, 1)})

        o = _finite_num(bar.get("open"))
        h = _finite_num(bar.get("high"))
        l = _finite_num(bar.get("low"))
        c = _finite_num(bar.get("close"))
        v = _finite_num(bar.get("volume"))

        if o is None or h is None or l is None or c is None:
            incomplete_candle_count += 1
            invalid_candle_count += 1
            errors.append("incomplete_ohlc_at_{0}".format(idx))
            continue

        if o <= 0 or h <= 0 or l <= 0 or c <= 0:
            invalid_candle_count += 1
            errors.append("non_positive_price_at_{0}".format(idx))
            continue

        if h < l or h < o or h < c or l > o or l > c:
            invalid_candle_count += 1
            errors.append("impossible_ohlc_at_{0}".format(idx))
            continue

        if v is not None and v < 0:
            invalid_candle_count += 1
            errors.append("negative_volume_at_{0}".format(idx))
            continue

        if not is_index and v is not None and v == 0:
            warnings.append("zero_volume_at_{0}".format(ts_key))

        # Suspicious price jump outlier: PRESERVE original candle, only flag warning
        if prev_close is not None and prev_close > 0:
            jump_pct = abs((c - prev_close) / prev_close) * 100.0
            if jump_pct >= float(outlier_pct):
                outliers.append({
                    "index": idx,
                    "timestamp": ts_key,
                    "prev_close": prev_close,
                    "close": c,
                    "pct_jump": round(jump_pct, 2),
                })
                warnings.append("outlier_jump:{0}:{1:.2f}%".format(ts_key, jump_pct))

        nb = dict(bar)
        nb.setdefault("timestamp", ts_key)
        nb.setdefault("timestamp_utc", ts_key)
        nb.setdefault("timestamp_local", bar.get("timestamp_local") or ts_key)
        clean_bars.append(nb)
        prev_dt = dt
        prev_close = c

    # Deterministic chronological ordering
    if out_of_order_count > 0:
        clean_bars.sort(key=lambda b: b.get("timestamp_utc") or b.get("timestamp") or "")

    if not clean_bars:
        status = "INVALID"
    elif len(clean_bars) < int(min_bars):
        status = "INSUFFICIENT_DATA"
    elif invalid_candle_count > 0 or len(outliers) > 0:
        status = "DEGRADED"
    elif duplicate_count > 0 or out_of_order_count > 0 or missing_intervals or warnings:
        status = "VALID_WITH_WARNINGS"
    else:
        status = "VALID"

    return {
        "validation_status": status,
        "symbol": str(symbol or "").upper(),
        "interval": str(interval),
        "bars_raw": len(bars),
        "bars_clean": len(clean_bars),
        "errors": errors,
        "warnings": warnings,
        "outliers": outliers,
        "outlier_count": len(outliers),
        "missing_intervals": missing_intervals,
        "missing_count": len(missing_intervals),
        "duplicate_count": duplicate_count,
        "out_of_order_count": out_of_order_count,
        "invalid_candle_count": invalid_candle_count,
        "incomplete_candle_count": incomplete_candle_count,
        "clean_bars": clean_bars,
    }


def evaluate_data_freshness(
    latest_ts,
    market,
    data_status="DELAYED",
    max_age_seconds=None,
    is_cached=False,
    is_market_open_fn=None,
    holidays=None,
    now_dt=None,
):
    """Session-aware freshness classification (LIVE/DELAYED/HISTORICAL/CACHED/STALE/UNKNOWN)."""
    now = now_dt or datetime.now(UTC)
    dt = parse_ts(latest_ts)
    if dt is None:
        return {
            "freshness_status": "UNKNOWN",
            "age_seconds": None,
            "is_stale": True,
            "reason": "Missing or unparseable latest timestamp",
        }

    age_s = max(0.0, (now - dt).total_seconds())
    st_up = str(data_status or "DELAYED").upper()
    mkt = str(market or "us").lower()

    # Check market session state
    if is_market_open_fn is not None:
        mkt_open, sess_state = is_market_open_fn(mkt)
    else:
        local_dt = now.astimezone(IST if mkt in ("nse", "bse") else ET_STD)
        date_str = local_dt.strftime("%Y-%m-%d")
        if holidays and date_str in holidays:
            mkt_open, sess_state = False, "{0}_HOLIDAY".format(mkt.upper())
        elif local_dt.weekday() >= 5:
            mkt_open, sess_state = False, "{0}_WEEKEND_CLOSED".format(mkt.upper())
        else:
            t = local_dt.time()
            if mkt in ("nse", "bse"):
                mkt_open = dtime(9, 15) <= t <= dtime(15, 30)
            else:
                mkt_open = dtime(9, 30) <= t <= dtime(16, 0)
            sess_state = "{0}_{1}".format(mkt.upper(), "OPEN" if mkt_open else "CLOSED")

    # Determine effective threshold
    if max_age_seconds is not None:
        thresh = float(max_age_seconds)
    elif mkt_open:
        thresh = 1800.0 if st_up == "DELAYED" else 120.0
    else:
        # Closed market / weekend / holiday: allow up to 4 days (96h) before marking stale
        thresh = 4 * 86400.0

    if st_up == "HISTORICAL" and max_age_seconds is None:
        return {
            "freshness_status": "CACHED" if is_cached else "HISTORICAL",
            "age_seconds": round(age_s, 1),
            "is_stale": False,
            "market_open": mkt_open,
            "session_state": sess_state,
            "reason": "Historical daily/weekly series ({0})".format(sess_state),
        }

    if age_s > thresh:
        return {
            "freshness_status": "STALE",
            "age_seconds": round(age_s, 1),
            "is_stale": True,
            "market_open": mkt_open,
            "session_state": sess_state,
            "reason": "Age {0:.0f}s exceeds {1:.0f}s threshold during {2}".format(age_s, thresh, sess_state),
        }

    if is_cached:
        return {
            "freshness_status": "CACHED",
            "age_seconds": round(age_s, 1),
            "is_stale": False,
            "market_open": mkt_open,
            "session_state": sess_state,
            "reason": "Cached response within freshness threshold ({0})".format(sess_state),
        }

    if st_up == "LIVE":
        return {
            "freshness_status": "LIVE",
            "age_seconds": round(age_s, 1),
            "is_stale": False,
            "market_open": mkt_open,
            "session_state": sess_state,
            "reason": "Live provider response within {0:.0f}s ({1})".format(thresh, sess_state),
        }

    return {
        "freshness_status": "DELAYED",
        "age_seconds": round(age_s, 1),
        "is_stale": False,
        "market_open": mkt_open,
        "session_state": sess_state,
        "reason": "Delayed provider response ({0}, age={1:.0f}s)".format(sess_state, age_s),
    }


def build_market_data_response(
    request,
    bars,
    provider,
    provider_type,
    data_status,
    validation_result,
    freshness_result,
    selection_reason="",
    fallback_used=False,
    fallback_reason=None,
    is_official_exchange=False,
    cached=False,
    retrieved_at=None,
    transformations=None,
):
    """Construct a complete MarketDataResponse with full provenance & SHA-256 identity."""
    sym = request["symbol"]
    exch = request.get("exchange") or ("NSE" if sym.endswith(".NS") or sym.startswith("^NSE") else "US_EQUITIES")
    tf = request.get("timeframe", "1d")
    clean_bars = validation_result.get("clean_bars") or []
    latest_ts = (clean_bars[-1].get("timestamp_utc") or clean_bars[-1].get("timestamp")) if clean_bars else None
    first_ts = (clean_bars[0].get("timestamp_utc") or clean_bars[0].get("timestamp")) if clean_bars else None
    ret_at = retrieved_at or utc_iso()
    ds_id = compute_dataset_identity(
        clean_bars, provider=provider, symbol=sym, exchange=exch, timeframe=tf, transformations=transformations
    )

    provenance = {
        "provider_identity": provider,
        "provider_type": provider_type,
        "is_official_exchange": bool(is_official_exchange),
        "exchange": exch,
        "instrument": sym,
        "retrieval_timestamp": ret_at,
        "latest_candle_timestamp": latest_ts,
        "timeframe": tf,
        "requested_range": {"start_date": request.get("start_date"), "end_date": request.get("end_date"), "range_str": request.get("range_str")},
        "actual_range": {"start": first_ts, "end": latest_ts, "bars": len(clean_bars)},
        "data_classification": data_status,
        "freshness": freshness_result,
        "validation_summary": {k: v for k, v in validation_result.items() if k != "clean_bars"},
        "transformations": list(transformations or []),
        "cache_status": "HIT" if cached else "MISS",
        "selection_reason": selection_reason,
        "fallback_used": bool(fallback_used),
        "fallback_reason": fallback_reason,
        "dataset_identity": ds_id,
    }

    val_st = validation_result.get("validation_status", "INVALID")
    fresh_st = freshness_result.get("freshness_status", "UNKNOWN")
    ok = val_st in ("VALID", "VALID_WITH_WARNINGS", "DEGRADED") and fresh_st != "STALE"

    return {
        "ok": ok,
        "symbol": sym,
        "exchange": exch,
        "provider": provider,
        "provider_type": provider_type,
        "is_official_exchange": bool(is_official_exchange),
        "retrieved_at": ret_at,
        "latest_timestamp": latest_ts,
        "freshness_status": fresh_st,
        "data_status": "CACHED" if cached else ("STALE" if fresh_st == "STALE" else data_status),
        "validation_status": val_st,
        "missing_count": validation_result.get("missing_count", 0),
        "missing_intervals": validation_result.get("missing_intervals", []),
        "warnings": list(validation_result.get("warnings") or []),
        "errors": list(validation_result.get("errors") or []),
        "outliers": list(validation_result.get("outliers") or []),
        "bars": clean_bars,
        "quality": {k: v for k, v in validation_result.items() if k != "clean_bars"},
        "provenance": provenance,
        "dataset_identity": ds_id,
        "selection_reason": selection_reason,
    }
