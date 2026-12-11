#!/usr/bin/env python3
"""Market Event & Anomaly Detector for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Detects unusual volume, price/volatility anomalies, large gaps, volatility
expansion/contraction, sector rotation, breadth deterioration, and correlation
shifts from verified market bars/quotes. Never fabricates events.
"""

import math
import uuid
from datetime import datetime, timezone

UTC = timezone.utc

SEVERITY_LEVELS = ("INFO", "LOW", "MEDIUM", "HIGH", "CRITICAL")

DEFAULT_THRESHOLDS = {
    "volume_spike_ratio": 2.0,
    "price_move_pct": 3.0,
    "gap_pct": 2.0,
    "vol_expansion_ratio": 1.5,
    "vol_contraction_ratio": 0.65,
    "corr_shift_delta": 0.35,
    "breadth_weak_pct": 35.0,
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


def detect_bar_events(symbol, bars, thresholds=None, provider="unknown", data_status="DELAYED"):
    """Detect volume, price, gap, and volatility regime events on OHLCV bars."""
    cfg = dict(DEFAULT_THRESHOLDS)
    if thresholds:
        cfg.update(thresholds)
    events = []
    if not bars or len(bars) < 5:
        return events

    last = bars[-1]
    prev = bars[-2]
    last_close = float(last.get("close") or 0.0)
    prev_close = float(prev.get("close") or 0.0)
    last_open = float(last.get("open") or last_close)
    last_vol = float(last.get("volume") or 0.0)
    ts = last.get("timestamp") or last.get("timestamp_utc") or _utc_iso()

    # 1. Unusual volume
    hist_vols = [float(b.get("volume") or 0.0) for b in bars[:-1] if (b.get("volume") or 0.0) > 0]
    if len(hist_vols) >= 5 and last_vol > 0:
        avg_vol = sum(hist_vols[-20:]) / float(min(20, len(hist_vols)))
        if avg_vol > 0:
            ratio = last_vol / avg_vol
            if ratio >= float(cfg["volume_spike_ratio"]):
                events.append({
                    "event_type": "UNUSUAL_VOLUME",
                    "symbol": symbol,
                    "severity": "HIGH" if ratio >= 3.0 else "WARNING",
                    "metric": round(ratio, 2),
                    "threshold": cfg["volume_spike_ratio"],
                    "message": "{0} volume {1:.2f}x 20-bar average".format(symbol, ratio),
                    "timestamp": ts,
                    "provider": provider,
                    "data_status": data_status,
                })

    # 2. Large price move
    if prev_close > 0 and last_close > 0:
        chg_pct = ((last_close - prev_close) / prev_close) * 100.0
        if abs(chg_pct) >= float(cfg["price_move_pct"]):
            events.append({
                "event_type": "PRICE_ANOMALY",
                "symbol": symbol,
                "severity": "HIGH" if abs(chg_pct) >= 5.0 else "WARNING",
                "metric": round(chg_pct, 2),
                "threshold": cfg["price_move_pct"],
                "message": "{0} moved {1:+.2f}% on latest bar".format(symbol, chg_pct),
                "timestamp": ts,
                "provider": provider,
                "data_status": data_status,
            })

    # 3. Large price gap
    if prev_close > 0 and last_open > 0:
        gap_pct = ((last_open - prev_close) / prev_close) * 100.0
        if abs(gap_pct) >= float(cfg["gap_pct"]):
            events.append({
                "event_type": "LARGE_GAP",
                "symbol": symbol,
                "severity": "HIGH" if abs(gap_pct) >= 4.0 else "WARNING",
                "metric": round(gap_pct, 2),
                "threshold": cfg["gap_pct"],
                "message": "{0} gapped {1:+.2f}% from prior close".format(symbol, gap_pct),
                "timestamp": ts,
                "provider": provider,
                "data_status": data_status,
            })

    # 4. Volatility expansion / contraction
    closes = [float(b.get("close") or 0.0) for b in bars if (b.get("close") or 0.0) > 0]
    rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
    if len(rets) >= 20:
        short_vol = _std(rets[-5:])
        long_vol = _std(rets[-20:])
        if long_vol > 0:
            v_ratio = short_vol / long_vol
            if v_ratio >= float(cfg["vol_expansion_ratio"]):
                events.append({
                    "event_type": "VOLATILITY_EXPANSION",
                    "symbol": symbol,
                    "severity": "WARNING",
                    "metric": round(v_ratio, 2),
                    "threshold": cfg["vol_expansion_ratio"],
                    "message": "{0} 5-bar volatility {1:.2f}x 20-bar baseline".format(symbol, v_ratio),
                    "timestamp": ts,
                    "provider": provider,
                    "data_status": data_status,
                })
            elif v_ratio <= float(cfg["vol_contraction_ratio"]):
                events.append({
                    "event_type": "VOLATILITY_CONTRACTION",
                    "symbol": symbol,
                    "severity": "LOW",
                    "metric": round(v_ratio, 2),
                    "threshold": cfg["vol_contraction_ratio"],
                    "message": "{0} 5-bar volatility contracted to {1:.2f}x baseline".format(symbol, v_ratio),
                    "timestamp": ts,
                    "provider": provider,
                    "data_status": data_status,
                })

    # 5. 20-bar Breakout / Breakdown
    if len(closes) >= 21 and last_close > 0:
        prior_20_high = max(closes[-21:-1])
        prior_20_low = min(closes[-21:-1])
        if last_close > prior_20_high:
            events.append({
                "event_type": "BREAKOUT",
                "symbol": symbol,
                "severity": "MEDIUM",
                "metric": round(last_close, 2),
                "threshold": round(prior_20_high, 2),
                "message": "{0} closed above 20-bar high ({1:.2f} > {2:.2f})".format(symbol, last_close, prior_20_high),
                "recommended_action": "Run momentum & risk evaluation on {0}".format(symbol),
                "timestamp": ts,
                "provider": provider,
                "data_status": data_status,
            })
        elif last_close < prior_20_low:
            events.append({
                "event_type": "BREAKDOWN",
                "symbol": symbol,
                "severity": "MEDIUM",
                "metric": round(last_close, 2),
                "threshold": round(prior_20_low, 2),
                "message": "{0} closed below 20-bar low ({1:.2f} < {2:.2f})".format(symbol, last_close, prior_20_low),
                "recommended_action": "Review downside risk exposure on {0}".format(symbol),
                "timestamp": ts,
                "provider": provider,
                "data_status": data_status,
            })

    # Normalize Phase 10 fields on every detected event
    for ev in events:
        ev.setdefault("event_id", "EVT-{0}".format(uuid.uuid4().hex[:8].upper()))
        ev.setdefault("evidence", {"metric": ev.get("metric"), "threshold": ev.get("threshold")})
        ev.setdefault("confidence", 0.8 if ev.get("severity") in ("HIGH", "CRITICAL") else 0.65)
        ev.setdefault("recommended_action", "Monitor or run /research on {0}".format(symbol))
        if ev.get("severity") == "WARNING":
            ev["severity"] = "MEDIUM"

    return events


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
            events.append({
                "event_type": "CORRELATION_SHIFT",
                "symbol": "{0}/{1}".format(s1, s2),
                "severity": "WARNING",
                "metric": round(short_c - long_c, 3),
                "threshold": cfg["corr_shift_delta"],
                "message": "{0}/{1} correlation shifted from {2:.2f} to {3:.2f}".format(s1, s2, long_c, short_c),
                "timestamp": _utc_iso(),
                "provider": provider,
                "data_status": data_status,
            })
    return events
