#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 3 — Unified Market Event Model, Detection & Confidence.

Python 3.8+ standard-library only.
Consumes Stage 2 validated MarketDataResponse objects, separates severity from
evidence-based confidence, prevents INVALID/STALE data from generating normal
market signals, and produces deduplication-ready event records.
"""

import math
import uuid
from datetime import datetime, timezone

from nse_mcp_models import sanitize_untrusted_payload

UTC = timezone.utc

EVENT_SCHEMA_VERSION = "10.3.0"

SEVERITY_LEVELS = ("INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL")
SEVERITY_RANK = {"INFO": 0, "LOW": 1, "MEDIUM": 2, "HIGH": 3, "CRITICAL": 4}

CONFIDENCE_LEVELS = ("LOW", "MEDIUM", "HIGH")

EVENT_CATEGORIES = (
    "PRICE",
    "VOLUME",
    "VOLATILITY",
    "MARKET",
    "DATA_QUALITY",
    "EXTERNAL",
)

EVENT_STATES = (
    "DETECTED",
    "VALIDATING",
    "ACTIVE",
    "UPDATED",
    "RESOLVED",
    "REJECTED",
    "EXPIRED",
    "SUPPRESSED",
)

DEFAULT_THRESHOLDS = {
    "volume_spike_ratio": 2.0,
    "price_move_pct": 3.0,
    "gap_pct": 2.0,
    "vol_expansion_ratio": 1.5,
    "vol_contraction_ratio": 0.65,
    "corr_shift_delta": 0.35,
    "breadth_weak_pct": 35.0,
    "min_history_bars": 20,
    "min_confidence": 0.3,
}


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _std(vals):
    if len(vals) < 2:
        return 0.0
    m = sum(vals) / float(len(vals))
    var = sum((x - m) ** 2 for x in vals) / float(len(vals) - 1)
    return math.sqrt(max(0.0, var))


def _corr(xs, ys):
    n = min(len(xs), len(ys))
    if n < 3:
        return None
    x = xs[-n:]
    y = ys[-n:]
    mx = sum(x) / float(n)
    my = sum(y) / float(n)
    num = sum((x[i] - mx) * (y[i] - my) for i in range(n))
    den = math.sqrt(sum((x[i] - mx) ** 2 for i in range(n)) * sum((y[i] - my) ** 2 for i in range(n)))
    if den <= 0:
        return 0.0
    return num / den


def compute_confidence(validation_status="VALID", freshness_status="DELAYED", bar_count=20, supporting_count=1):
    """Evidence-based confidence calculation independent of event severity."""
    score = 0.5
    reasons = []
    val = str(validation_status or "VALID").upper()
    fresh = str(freshness_status or "DELAYED").upper()

    if val == "VALID":
        score += 0.25
        reasons.append("valid_dataset")
    elif val == "VALID_WITH_WARNINGS":
        score += 0.15
        reasons.append("valid_with_warnings")
    elif val == "DEGRADED":
        score -= 0.15
        reasons.append("degraded_dataset")
    else:
        score -= 0.35
        reasons.append("invalid_or_insufficient_dataset")

    if fresh in ("LIVE", "HISTORICAL"):
        score += 0.15
    elif fresh in ("DELAYED", "CACHED"):
        score += 0.05
        reasons.append("delayed_or_cached")
    else:
        score -= 0.25
        reasons.append("stale_or_unknown_freshness")

    if int(bar_count or 0) >= 30:
        score += 0.1
    elif int(bar_count or 0) < 10:
        score -= 0.15
        reasons.append("short_history")

    if int(supporting_count or 1) >= 2:
        score += 0.1
        reasons.append("multi_observation_support")

    score = max(0.05, min(0.99, round(score, 2)))
    level = "HIGH" if score >= 0.75 else ("MEDIUM" if score >= 0.45 else "LOW")
    return level, score, "; ".join(reasons) if reasons else "baseline_evidence"


def build_event_record(
    event_type,
    symbol,
    category="PRICE",
    title="",
    description="",
    exchange="UNKNOWN",
    market_segment="EQUITY",
    occurred_at=None,
    severity="MEDIUM",
    confidence_level="MEDIUM",
    confidence_score=0.65,
    confidence_reason="",
    status="ACTIVE",
    evidence=None,
    provider="unknown",
    dataset_identity=None,
    freshness="DELAYED",
    timeframe="1d",
    recommended_action=None,
    related_event_ids=None,
    related_alert_ids=None,
):
    """Build a versioned, deduplication-ready Phase 10 Stage 3 event record."""
    now = _utc_iso()
    sev = str(severity or "MEDIUM").upper()
    if sev == "WARNING":
        sev = "MEDIUM"
    if sev not in SEVERITY_LEVELS:
        sev = "MEDIUM"
    cat = str(category or "PRICE").upper()
    if cat not in EVENT_CATEGORIES:
        cat = "MARKET"
    occ = str(occurred_at or now)
    window_key = occ[:13]  # hourly occurrence window for deterministic deduplication
    sym_u = str(symbol or "").strip().upper()
    exch_u = str(exchange or "UNKNOWN").strip().upper()
    dedup_key = "{0}:{1}:{2}:{3}:{4}".format(event_type, sym_u, exch_u, timeframe, window_key)
    eid = "EVT-{0}".format(uuid.uuid4().hex[:8].upper())

    clean_title = sanitize_untrusted_payload(str(title or "{0} on {1}".format(event_type, sym_u)))
    clean_desc = sanitize_untrusted_payload(str(description or clean_title))

    return {
        "schema_version": EVENT_SCHEMA_VERSION,
        "event_id": eid,
        "event_type": str(event_type),
        "event_category": cat,
        "category": cat,
        "title": clean_title,
        "description": clean_desc,
        "message": clean_desc,
        "symbol": sym_u,
        "exchange": exch_u,
        "market_segment": str(market_segment or "EQUITY").upper(),
        "timeframe": str(timeframe or "1d"),
        "detected_at": now,
        "timestamp": occ,
        "occurred_at": occ,
        "severity": sev,
        "confidence_level": confidence_level,
        "confidence": float(confidence_score),
        "confidence_score": float(confidence_score),
        "confidence_reason": str(confidence_reason or ""),
        "status": str(status or "ACTIVE").upper(),
        "evidence": sanitize_untrusted_payload(dict(evidence or {})),
        "provider": str(provider or "unknown"),
        "dataset_identity": dict(dataset_identity or {}) if dataset_identity else None,
        "freshness": str(freshness or "UNKNOWN").upper(),
        "data_status": str(freshness or "UNKNOWN").upper(),
        "dedup_key": dedup_key,
        "observation_count": 1,
        "related_event_ids": list(related_event_ids or []),
        "related_alert_ids": list(related_alert_ids or []),
        "recommended_action": str(recommended_action or "Inspect {0} via /research or /data validate".format(sym_u)),
        "first_detected_at": now,
        "last_updated_at": now,
        "resolved_at": None,
        "history": [{"status": str(status or "ACTIVE").upper(), "timestamp": now, "note": "Initial detection"}],
    }


def detect_bar_events(
    symbol,
    bars,
    thresholds=None,
    provider="unknown",
    data_status="DELAYED",
    exchange="UNKNOWN",
    timeframe="1d",
    validation_status="VALID",
    dataset_identity=None,
):
    """Detect price, volume, breakout, and volatility events on OHLCV bars."""
    cfg = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        cfg.update(thresholds)
    events = []

    if str(validation_status).upper() in ("INVALID", "INSUFFICIENT_DATA") or not bars or len(bars) < 5:
        return events

    last = bars[-1]
    prev = bars[-2]
    last_close = float(last.get("close") or 0.0)
    prev_close = float(prev.get("close") or 0.0)
    last_open = float(last.get("open") or last_close)
    last_vol = float(last.get("volume") or 0.0)
    ts = last.get("timestamp_utc") or last.get("timestamp") or last.get("timestamp_local") or _utc_iso()

    conf_lvl, conf_score, conf_reason = compute_confidence(
        validation_status=validation_status,
        freshness_status=data_status,
        bar_count=len(bars),
    )

    def _emit(ev_type, cat, sev, metric, thresh, msg, action=None):
        ev = build_event_record(
            event_type=ev_type,
            symbol=symbol,
            category=cat,
            title="{0}: {1}".format(symbol, ev_type),
            description=msg,
            exchange=exchange,
            occurred_at=ts,
            severity=sev,
            confidence_level=conf_lvl,
            confidence_score=conf_score,
            confidence_reason=conf_reason,
            evidence={"metric": metric, "threshold": thresh, "close": last_close, "prev_close": prev_close, "volume": last_vol, "timeframe": timeframe},
            provider=provider,
            dataset_identity=dataset_identity,
            freshness=data_status,
            timeframe=timeframe,
            recommended_action=action,
        )
        ev["metric"] = metric
        ev["threshold"] = thresh
        events.append(ev)

    # 1. Unusual volume
    hist_vols = [float(b.get("volume") or 0.0) for b in bars[:-1] if (b.get("volume") or 0.0) > 0]
    if len(hist_vols) >= 5 and last_vol > 0:
        avg_vol = sum(hist_vols[-20:]) / float(min(20, len(hist_vols)))
        if avg_vol > 0:
            ratio = last_vol / avg_vol
            if ratio >= float(cfg["volume_spike_ratio"]):
                _emit(
                    "UNUSUAL_VOLUME", "VOLUME",
                    "HIGH" if ratio >= 3.0 else "MEDIUM",
                    round(ratio, 2), cfg["volume_spike_ratio"],
                    "{0} volume {1:.2f}x 20-bar average ({2})".format(symbol, ratio, data_status),
                )

    # 2. Large price move
    if prev_close > 0 and last_close > 0:
        chg_pct = ((last_close - prev_close) / prev_close) * 100.0
        if abs(chg_pct) >= float(cfg["price_move_pct"]):
            _emit(
                "PRICE_ANOMALY", "PRICE",
                "HIGH" if abs(chg_pct) >= 5.0 else "MEDIUM",
                round(chg_pct, 2), cfg["price_move_pct"],
                "{0} moved {1:+.2f}% on latest bar ({2})".format(symbol, chg_pct, data_status),
            )

    # 3. Large price gap
    if prev_close > 0 and last_open > 0:
        gap_pct = ((last_open - prev_close) / prev_close) * 100.0
        if abs(gap_pct) >= float(cfg["gap_pct"]):
            _emit(
                "LARGE_GAP", "PRICE",
                "HIGH" if abs(gap_pct) >= 4.0 else "MEDIUM",
                round(gap_pct, 2), cfg["gap_pct"],
                "{0} gapped {1:+.2f}% from prior close ({2})".format(symbol, gap_pct, data_status),
            )

    # 4. Volatility expansion / contraction
    closes = [float(b.get("close") or 0.0) for b in bars if (b.get("close") or 0.0) > 0]
    rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) >= 20:
        short_vol = _std(rets[-5:])
        long_vol = _std(rets[-20:])
        if long_vol > 0:
            v_ratio = short_vol / long_vol
            if v_ratio >= float(cfg["vol_expansion_ratio"]):
                _emit(
                    "VOLATILITY_EXPANSION", "VOLATILITY", "MEDIUM",
                    round(v_ratio, 2), cfg["vol_expansion_ratio"],
                    "{0} 5-bar volatility {1:.2f}x 20-bar baseline".format(symbol, v_ratio),
                )
            elif v_ratio <= float(cfg["vol_contraction_ratio"]):
                _emit(
                    "VOLATILITY_CONTRACTION", "VOLATILITY", "LOW",
                    round(v_ratio, 2), cfg["vol_contraction_ratio"],
                    "{0} 5-bar volatility contracted to {1:.2f}x baseline".format(symbol, v_ratio),
                )

    # 5. 20-bar Breakout / Breakdown
    if len(closes) >= 21 and last_close > 0:
        prior_20_high = max(closes[-21:-1])
        prior_20_low = min(closes[-21:-1])
        if last_close > prior_20_high:
            _emit(
                "BREAKOUT", "PRICE", "MEDIUM",
                round(last_close, 2), round(prior_20_high, 2),
                "{0} closed above 20-bar high ({1:.2f} > {2:.2f})".format(symbol, last_close, prior_20_high),
                action="Run momentum & risk evaluation on {0}".format(symbol),
            )
        elif last_close < prior_20_low:
            _emit(
                "BREAKDOWN", "PRICE", "MEDIUM",
                round(last_close, 2), round(prior_20_low, 2),
                "{0} closed below 20-bar low ({1:.2f} < {2:.2f})".format(symbol, last_close, prior_20_low),
                action="Review downside risk exposure on {0}".format(symbol),
            )

    return events


def evaluate_market_data_response(md_response, thresholds=None):
    """Evaluate a Stage 2 MarketDataResponse into data-quality or market-signal events."""
    sym = md_response.get("symbol", "UNKNOWN")
    exch = md_response.get("exchange", "UNKNOWN")
    prov = md_response.get("provider", "NONE")
    val_st = str(md_response.get("validation_status") or "INVALID").upper()
    fresh_st = str(md_response.get("freshness_status") or md_response.get("data_status") or "UNKNOWN").upper()
    ds_id = md_response.get("dataset_identity")
    bars = md_response.get("bars") or []

    # Data & infrastructure events: never emit normal signal events on INVALID / DISCONNECTED / STALE
    if md_response.get("data_status") == "DISCONNECTED" or prov == "NONE":
        return [build_event_record(
            "PROVIDER_DISCONNECTED", sym, category="DATA_QUALITY",
            description="Provider unavailable for {0}: {1}".format(sym, md_response.get("error") or "DISCONNECTED"),
            exchange=exch, severity="HIGH", confidence_level="HIGH", confidence_score=0.9,
            confidence_reason="provider_probe_failed", provider=prov, dataset_identity=ds_id, freshness="DISCONNECTED",
            evidence={"error": md_response.get("error")},
        )]

    if val_st == "INVALID":
        return [build_event_record(
            "INVALID_OHLCV_DATASET", sym, category="DATA_QUALITY",
            description="Rejected invalid OHLCV dataset for {0}: {1}".format(sym, md_response.get("errors")),
            exchange=exch, severity="HIGH", confidence_level="HIGH", confidence_score=0.95,
            confidence_reason="validation_failed", provider=prov, dataset_identity=ds_id, freshness=fresh_st,
            evidence={"errors": md_response.get("errors")},
        )]

    if fresh_st == "STALE":
        return [build_event_record(
            "STALE_MARKET_DATA", sym, category="DATA_QUALITY",
            description="Stale market data detected for {0} from {1}".format(sym, prov),
            exchange=exch, severity="MEDIUM", confidence_level="HIGH", confidence_score=0.9,
            confidence_reason="freshness_threshold_exceeded", provider=prov, dataset_identity=ds_id, freshness="STALE",
            evidence={"freshness": (md_response.get("provenance") or {}).get("freshness")},
        )]

    if val_st == "INSUFFICIENT_DATA" or len(bars) < 5:
        return [build_event_record(
            "INSUFFICIENT_HISTORY", sym, category="DATA_QUALITY",
            description="Insufficient history ({0} bars) for {1}".format(len(bars), sym),
            exchange=exch, severity="LOW", confidence_level="HIGH", confidence_score=0.85,
            confidence_reason="insufficient_bar_count", provider=prov, dataset_identity=ds_id, freshness=fresh_st,
            evidence={"bar_count": len(bars)},
        )]

    out = []
    if val_st == "DEGRADED":
        out.append(build_event_record(
            "DATA_QUALITY_DEGRADED", sym, category="DATA_QUALITY",
            description="Dataset for {0} is DEGRADED (warnings/outliers present)".format(sym),
            exchange=exch, severity="LOW", confidence_level="MEDIUM", confidence_score=0.7,
            confidence_reason="degraded_validation", provider=prov, dataset_identity=ds_id, freshness=fresh_st,
            evidence={"warnings": md_response.get("warnings", [])[:5]},
        ))

    out.extend(detect_bar_events(
        sym, bars, thresholds=thresholds, provider=prov, data_status=fresh_st,
        exchange=exch, validation_status=val_st, dataset_identity=ds_id,
    ))
    return out


def detect_cross_asset_events(bars_map, thresholds=None, provider="unknown", data_status="DELAYED"):
    """Detect correlation shifts across symbol pairs."""
    cfg = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        cfg.update(thresholds)
    events = []
    syms = sorted(bars_map.keys())
    if len(syms) < 2:
        return events
    s1, s2 = syms[0], syms[1]
    c1 = [float(b.get("close") or 0.0) for b in bars_map[s1] if (b.get("close") or 0.0) > 0]
    c2 = [float(b.get("close") or 0.0) for b in bars_map[s2] if (b.get("close") or 0.0) > 0]
    n = min(len(c1), len(c2))
    if n >= 25:
        r1 = [(c1[i] - c1[i - 1]) / c1[i - 1] for i in range(1, n)]
        r2 = [(c2[i] - c2[i - 1]) / c2[i - 1] for i in range(1, n)]
        short_c = _corr(r1[-10:], r2[-10:])
        long_c = _corr(r1[-25:], r2[-25:])
        if short_c is not None and long_c is not None and abs(short_c - long_c) >= float(cfg["corr_shift_delta"]):
            ev = build_event_record(
                "CORRELATION_SHIFT", "{0}/{1}".format(s1, s2), category="MARKET",
                description="{0}/{1} correlation shifted from {2:.2f} to {3:.2f}".format(s1, s2, long_c, short_c),
                severity="MEDIUM", provider=provider, freshness=data_status,
                evidence={"short_corr": round(short_c, 3), "long_corr": round(long_c, 3), "delta": round(short_c - long_c, 3)},
            )
            ev["metric"] = round(short_c - long_c, 3)
            ev["threshold"] = cfg["corr_shift_delta"]
            events.append(ev)
    return events
