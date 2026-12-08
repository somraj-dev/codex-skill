#!/usr/bin/env python3
"""Unified market data engine for Somraj Codex Trading Terminal (US & NSE India).

Python 3.8+ standard-library only. Supports Yahoo Finance, Stooq, optional
Alpaca Data API (env vars only), honest TradingView status fallback, and
deterministic offline fixtures. Never labels delayed data as real-time.
"""

import argparse
import csv
import gzip
import io
import json
import math
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, time as dtime

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from contracts import (  # noqa: E402
    IST,
    UTC,
    infer_market,
    make_data_quality_report,
    make_ohlcv_series,
    normalize_symbol,
    parse_timestamp,
    to_market_time,
    utc_iso,
)

USER_AGENT = "Mozilla/5.0 (compatible; SomrajCodexTerminal/1.0)"
INTERVAL_MINUTES = {"1m": 1, "2m": 2, "5m": 5, "15m": 15, "30m": 30, "60m": 60, "1h": 60}
DEFAULT_US_OVERVIEW = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "TSLA"]
DEFAULT_NSE_OVERVIEW = ["^NSEI", "^NSEBANK", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"]


class ProviderError(RuntimeError):
    """Raised when a market data provider fails or is unavailable."""


def _http_get(url, headers=None, timeout=15):
    req_headers = {"User-Agent": USER_AGENT}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="replace")


def _yahoo_fetch_raw(symbol, interval="1d", range_str="1mo", retries=2, pause=0.5):
    hosts = ("query2.finance.yahoo.com", "query1.finance.yahoo.com")
    q_sym = urllib.parse.quote(symbol, safe="^.-")
    last_err = None
    for host in hosts:
        url = "https://{0}/v8/finance/chart/{1}?range={2}&interval={3}&events=div,split".format(
            host, q_sym, urllib.parse.quote(range_str), urllib.parse.quote(interval)
        )
        for attempt in range(retries + 1):
            try:
                body = _http_get(url)
                return json.loads(body)
            except urllib.error.HTTPError as exc:
                last_err = exc
                if exc.code in (429, 500, 502, 503, 504) and attempt < retries:
                    time.sleep(pause * (attempt + 1))
                    continue
                if exc.code in (429, 500, 502, 503, 504):
                    break
                raise ProviderError("Yahoo HTTP {0} for {1}".format(exc.code, symbol))
            except Exception as exc:
                last_err = exc
                if attempt < retries:
                    time.sleep(pause)
                    continue
                break
    raise ProviderError("Yahoo fetch failed for {0}: {1}".format(symbol, last_err))


def _parse_yahoo_chart(doc, symbol, interval, adjusted=False):
    chart = doc.get("chart") or {}
    if chart.get("error"):
        raise ProviderError("Yahoo chart error: {0}".format(chart["error"]))
    results = chart.get("result") or []
    if not results:
        raise ProviderError("Yahoo returned empty result for {0}".format(symbol))
    res = results[0]
    timestamps = res.get("timestamp") or []
    quote_list = (res.get("indicators") or {}).get("quote") or []
    if not quote_list:
        raise ProviderError("Yahoo returned no quote indicators for {0}".format(symbol))
    q = quote_list[0]
    adj_list = (res.get("indicators") or {}).get("adjclose") or []
    adj_closes = adj_list[0].get("adjclose") if adj_list else None

    events = res.get("events") or {}
    splits = []
    for k, ev in (events.get("splits") or {}).items():
        splits.append({
            "date": utc_iso(parse_timestamp(ev.get("date", int(k)))),
            "numerator": ev.get("numerator"),
            "denominator": ev.get("denominator"),
            "split_ratio": ev.get("splitRatio"),
        })
    dividends = []
    for k, ev in (events.get("dividends") or {}).items():
        dividends.append({
            "date": utc_iso(parse_timestamp(ev.get("date", int(k)))),
            "amount": ev.get("amount"),
        })

    raw_bars = []
    for i, ts in enumerate(timestamps):
        try:
            o = q["open"][i]
            h = q["high"][i]
            l = q["low"][i]
            c = q["close"][i]
            v = q["volume"][i]
        except (KeyError, IndexError, TypeError):
            continue
        if o is None or h is None or l is None or c is None:
            continue
        if v is None:
            v = 0
        factor = 1.0
        if adjusted and adj_closes and i < len(adj_closes) and adj_closes[i] is not None and float(c) > 0:
            factor = float(adj_closes[i]) / float(c)
        raw_bars.append({
            "ts": ts,
            "open": float(o) * factor,
            "high": float(h) * factor,
            "low": float(l) * factor,
            "close": float(c) * factor,
            "volume": float(v),
        })
    return raw_bars, {"splits": sorted(splits, key=lambda x: x["date"]), "dividends": sorted(dividends, key=lambda x: x["date"])}


def _stooq_symbol(symbol, market):
    s = symbol.strip().lower()
    if market == "us":
        if s.startswith("^"):
            return s
        return s.replace(".", "-") + ".us"
    if s == "^nsei":
        return "^nifty"
    if s.endswith(".ns"):
        return s[:-3] + ".in"
    return s


def _stooq_fetch(symbol, market, interval="1d"):
    if interval not in ("1d", "d"):
        raise ProviderError("Stooq supports daily (1d) bars only, requested {0}".format(interval))
    stq = _stooq_symbol(symbol, market)
    url = "https://stooq.com/q/d/l/?s={0}&i=d".format(urllib.parse.quote(stq))
    text = _http_get(url)
    return _parse_stooq_csv(text, symbol)


def _parse_stooq_csv(text, symbol):
    reader = csv.DictReader(io.StringIO(text.strip()))
    raw_bars = []
    for row in reader:
        date_str = (row.get("Date") or row.get("DATE") or "").strip()
        if not date_str or date_str.upper() == "N/D":
            continue
        try:
            o = float(row["Open"])
            h = float(row["High"])
            l = float(row["Low"])
            c = float(row["Close"])
            v = float(row.get("Volume") or 0)
        except (KeyError, TypeError, ValueError):
            continue
        raw_bars.append({
            "ts": date_str + "T00:00:00Z",
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": v,
        })
    if not raw_bars:
        raise ProviderError("Stooq returned no bars for {0}".format(symbol))
    return raw_bars, {"splits": [], "dividends": []}


def _alpaca_fetch(symbol, market, interval="1d", range_str="1mo"):
    if market != "us":
        raise ProviderError("Alpaca data provider supports US equities only")
    api_key = os.environ.get("ALPACA_API_KEY", "").strip()
    secret_key = os.environ.get("ALPACA_SECRET_KEY", "").strip()
    if not api_key or not secret_key:
        raise ProviderError("Alpaca API credentials not set in environment")
    tf_map = {"1m": "1Min", "5m": "5Min", "15m": "15Min", "60m": "1Hour", "1h": "1Hour", "1d": "1Day"}
    tf = tf_map.get(interval)
    if not tf:
        raise ProviderError("Unsupported Alpaca interval: {0}".format(interval))
    days_map = {"1d": 2, "5d": 7, "1mo": 35, "3mo": 95, "6mo": 185, "1y": 370, "2y": 735, "5y": 1830}
    days = days_map.get(range_str, 35)
    start_dt = datetime.now(UTC) - timedelta(days=days)
    url = (
        "https://data.alpaca.markets/v2/stocks/{0}/bars?timeframe={1}&start={2}&limit=1000&feed=iex"
    ).format(urllib.parse.quote(symbol), tf, urllib.parse.quote(utc_iso(start_dt)))
    body = _http_get(
        url,
        headers={"APCA-API-KEY-ID": api_key, "APCA-API-SECRET-KEY": secret_key},
    )
    doc = json.loads(body)
    bars = doc.get("bars") or []
    if not bars:
        raise ProviderError("Alpaca returned no bars for {0}".format(symbol))
    raw_bars = [
        {
            "ts": b["t"],
            "open": float(b["o"]),
            "high": float(b["h"]),
            "low": float(b["l"]),
            "close": float(b["c"]),
            "volume": float(b["v"]),
        }
        for b in bars
    ]
    return raw_bars, {"splits": [], "dividends": []}


def _tradingview_fetch(symbol, market, interval="1d"):
    # TradingView MCP is a Node MCP server (not a direct REST endpoint in Python);
    # never fabricate quotes. Report unavailability honestly so fallback runs.
    raise ProviderError("TradingView MCP does not expose a direct Python REST API; falling back")


def _load_offline_path(offline_path, symbol, interval="1d", adjusted=False):
    target = offline_path
    if os.path.isdir(offline_path):
        candidates = [
            "{0}_{1}.json".format(symbol, interval),
            "{0}.json".format(symbol),
            "{0}.json.gz".format(symbol),
            "{0}.csv".format(symbol),
            "{0}_{1}.csv".format(symbol, interval),
        ]
        target = None
        for name in candidates:
            p = os.path.join(offline_path, name)
            if os.path.isfile(p):
                target = p
                break
        if target is None:
            raise ProviderError("No offline fixture found for {0} in {1}".format(symbol, offline_path))
    if not os.path.isfile(target):
        raise ProviderError("Offline file not found: {0}".format(target))

    with open(target, "rb") as fh:
        raw = fh.read()
    if target.endswith(".gz") or raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8", errors="replace")

    if target.endswith(".csv"):
        return _parse_stooq_csv(text, symbol)

    doc = json.loads(text)
    if isinstance(doc, dict) and doc.get("contract") == "ohlcv_series":
        raw_bars = [
            {
                "ts": b["timestamp_utc"],
                "open": float(b["open"]),
                "high": float(b["high"]),
                "low": float(b["low"]),
                "close": float(b["close"]),
                "volume": float(b["volume"]),
            }
            for b in (doc.get("bars") or [])
        ]
        return raw_bars, doc.get("corporate_actions") or {"splits": [], "dividends": []}
    return _parse_yahoo_chart(doc, symbol, interval, adjusted=adjusted)


def _is_valid_ohlc(o, h, l, c, v):
    vals = (o, h, l, c, v)
    if not all(math.isfinite(x) for x in vals):
        return False
    if min(o, h, l, c) <= 0 or v < 0:
        return False
    if h < max(o, c) or l > min(o, c) or h < l:
        return False
    return True


def _detect_missing_intervals(clean_bars, market, interval):
    missing = []
    if len(clean_bars) < 2:
        return missing
    if interval in INTERVAL_MINUTES:
        step = timedelta(minutes=INTERVAL_MINUTES[interval])
        sess_start = dtime(9, 15) if market == "nse" else dtime(9, 30)
        sess_end = dtime(15, 30) if market == "nse" else dtime(16, 0)
        for i in range(1, len(clean_bars)):
            prev_local = parse_timestamp(clean_bars[i - 1]["timestamp_utc"])
            curr_local = parse_timestamp(clean_bars[i]["timestamp_utc"])
            prev_m = to_market_time(prev_local, market)
            curr_m = to_market_time(curr_local, market)
            if prev_m.date() == curr_m.date():
                expected = prev_m + step
                while expected < curr_m and sess_start <= expected.time() < sess_end:
                    missing.append(expected.isoformat())
                    expected += step
                    if len(missing) >= 50:
                        return missing
    elif interval == "1d":
        for i in range(1, len(clean_bars)):
            prev_d = to_market_time(parse_timestamp(clean_bars[i - 1]["timestamp_utc"]), market).date()
            curr_d = to_market_time(parse_timestamp(clean_bars[i]["timestamp_utc"]), market).date()
            gap = (curr_d - prev_d).days
            # Flag gaps > 4 calendar days (accounts for 3-day holiday weekends)
            if gap > 4:
                missing.append("{0}..{1} ({2}d gap)".format(prev_d.isoformat(), curr_d.isoformat(), gap))
    return missing


def normalize_and_validate(
    raw_bars,
    symbol,
    market,
    provider,
    interval,
    now_utc=None,
    max_age_minutes=None,
):
    """Normalize timestamps to UTC & market time, deduplicate, and audit quality."""
    now_dt = now_utc or datetime.now(UTC)
    seen_utc = set()
    duplicate_count = 0
    invalid_ohlc_count = 0
    clean = []
    warnings = []

    for item in raw_bars:
        try:
            dt_utc = parse_timestamp(item["ts"])
            o = float(item["open"])
            h = float(item["high"])
            l = float(item["low"])
            c = float(item["close"])
            v = float(item.get("volume", 0))
        except (KeyError, TypeError, ValueError):
            invalid_ohlc_count += 1
            continue

        if not _is_valid_ohlc(o, h, l, c, v):
            invalid_ohlc_count += 1
            continue

        key = utc_iso(dt_utc)
        if key in seen_utc:
            duplicate_count += 1
            continue
        seen_utc.add(key)

        dt_local = to_market_time(dt_utc, market)
        clean.append({
            "timestamp_utc": key,
            "timestamp_local": dt_local.isoformat(),
            "open": round(o, 6),
            "high": round(h, 6),
            "low": round(l, 6),
            "close": round(c, 6),
            "volume": round(v, 2),
        })

    clean.sort(key=lambda b: b["timestamp_utc"])
    missing_intervals = _detect_missing_intervals(clean, market, interval)

    if max_age_minutes is None:
        max_age_minutes = 15.0 if interval in INTERVAL_MINUTES else 4320.0

    stale_minutes = None
    is_fresh = False
    if clean:
        last_dt = parse_timestamp(clean[-1]["timestamp_utc"])
        stale_minutes = (now_dt - last_dt).total_seconds() / 60.0
        is_fresh = 0.0 <= stale_minutes <= float(max_age_minutes)
        if stale_minutes < 0:
            warnings.append("Latest bar timestamp is in the future relative to clock")
        elif not is_fresh:
            warnings.append("Data is stale ({0:.1f} min old > {1} min limit)".format(stale_minutes, max_age_minutes))
    else:
        warnings.append("No valid bars remaining after validation")

    if duplicate_count:
        warnings.append("Removed {0} duplicate timestamp(s)".format(duplicate_count))
    if invalid_ohlc_count:
        warnings.append("Dropped {0} invalid OHLC bar(s)".format(invalid_ohlc_count))
    if missing_intervals:
        warnings.append("Detected {0} missing interval(s) or multi-day gap(s)".format(len(missing_intervals)))

    quality = make_data_quality_report(
        symbol=symbol,
        market=market,
        provider=provider,
        interval=interval,
        bars_raw=len(raw_bars),
        bars_clean=len(clean),
        duplicate_count=duplicate_count,
        invalid_ohlc_count=invalid_ohlc_count,
        missing_intervals=missing_intervals,
        stale_minutes=stale_minutes,
        is_fresh=is_fresh,
        warnings=warnings,
    )
    return clean, quality


def _cache_path(cache_dir, market, symbol, interval, range_str, adjusted):
    safe = symbol.replace("^", "_").replace("/", "_")
    adj_tag = "adj" if adjusted else "raw"
    return os.path.join(cache_dir, "v1_{0}_{1}_{2}_{3}_{4}.json".format(market, safe, interval, range_str, adj_tag))


def _read_cache(path, ttl_seconds, now_dt):
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        fetched_at = doc.get("fetched_at")
        if not fetched_at:
            return None
        age = (now_dt - parse_timestamp(fetched_at)).total_seconds()
        if 0.0 <= age <= float(ttl_seconds):
            q = doc.get("quality") or {}
            q["cache_hit"] = True
            q["cache_age_seconds"] = round(age, 2)
            doc["quality"] = q
            return doc
    except Exception:
        return None
    return None


def fetch_series(
    symbol,
    market=None,
    interval="1d",
    range_str="1mo",
    provider="auto",
    adjusted=False,
    offline_path=None,
    now_utc=None,
    max_age_minutes=None,
    use_cache=False,
    cache_dir="trader/cache",
    cache_ttl_seconds=60,
):
    """Fetch, normalize, and validate OHLCV data with provider fallback."""
    norm_sym, norm_mkt = normalize_symbol(symbol, market)
    now_dt = now_utc or datetime.now(UTC)
    cpath = None
    if use_cache and not offline_path:
        cpath = _cache_path(cache_dir, norm_mkt, norm_sym, interval, range_str, adjusted)
        cached = _read_cache(cpath, cache_ttl_seconds, now_dt)
        if cached is not None:
            return cached

    fallback_chain = []
    warnings = []

    if offline_path:
        raw_bars, actions = _load_offline_path(offline_path, norm_sym, interval=interval, adjusted=adjusted)
        used_provider = "offline"
        data_class = "offline_fixture"
        fallback_chain.append("offline")
    else:
        if provider == "auto":
            order = ["yahoo", "stooq"] if norm_mkt == "nse" else ["yahoo", "stooq"]
        else:
            order = [provider]
            if provider in ("alpaca", "tradingview"):
                order.extend(["yahoo", "stooq"])

        raw_bars = None
        actions = {"splits": [], "dividends": []}
        used_provider = None
        data_class = "delayed"
        last_err = None

        for prov in order:
            fallback_chain.append(prov)
            try:
                if prov == "yahoo":
                    doc = _yahoo_fetch_raw(norm_sym, interval=interval, range_str=range_str)
                    raw_bars, actions = _parse_yahoo_chart(doc, norm_sym, interval, adjusted=adjusted)
                    used_provider = "yahoo"
                    data_class = "delayed"
                    break
                elif prov == "stooq":
                    raw_bars, actions = _stooq_fetch(norm_sym, norm_mkt, interval=interval)
                    used_provider = "stooq"
                    data_class = "delayed"
                    break
                elif prov == "alpaca":
                    raw_bars, actions = _alpaca_fetch(norm_sym, norm_mkt, interval=interval, range_str=range_str)
                    used_provider = "alpaca"
                    data_class = "paper_api"
                    break
                elif prov == "tradingview":
                    raw_bars, actions = _tradingview_fetch(norm_sym, norm_mkt, interval=interval)
                    used_provider = "tradingview"
                    data_class = "delayed"
                    break
                else:
                    raise ProviderError("Unknown provider: {0}".format(prov))
            except Exception as exc:
                last_err = exc
                warnings.append("Provider {0} skipped: {1}".format(prov, exc))
                continue

        if raw_bars is None:
            raise ProviderError("All providers failed for {0}: {1}".format(norm_sym, last_err))

    clean, quality = normalize_and_validate(
        raw_bars,
        symbol=norm_sym,
        market=norm_mkt,
        provider=used_provider,
        interval=interval,
        now_utc=now_utc,
        max_age_minutes=max_age_minutes,
    )
    quality["warnings"] = warnings + quality["warnings"]
    quality["cache_hit"] = False
    series = make_ohlcv_series(
        symbol=norm_sym,
        market=norm_mkt,
        provider=used_provider,
        data_class=data_class,
        interval=interval,
        bars=clean,
        quality=quality,
        adjusted=adjusted,
        corporate_actions=actions,
        fallback_chain=fallback_chain,
        fetched_at=utc_iso(now_dt),
    )
    if cpath and clean:
        try:
            _write_json(cpath, series)
        except Exception:
            pass
    return series


def _default_out_path(symbol, market, interval):
    safe = symbol.replace("^", "_").replace("/", "_")
    return os.path.join("trader", "data", "{0}_{1}_{2}.json".format(market, safe, interval))


def _write_json(path, payload):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
    os.replace(tmp, path)


def _parse_now(now_str):
    if not now_str:
        return None
    return parse_timestamp(now_str, default_tz=UTC)


def cmd_fetch(args):
    series = fetch_series(
        symbol=args.symbol,
        market=args.market,
        interval=args.interval,
        range_str=args.range,
        provider=args.provider,
        adjusted=args.adjusted,
        offline_path=args.offline,
        now_utc=_parse_now(args.now),
        max_age_minutes=args.max_age_minutes,
        use_cache=args.cache,
        cache_ttl_seconds=args.cache_ttl,
    )
    out_path = args.out or _default_out_path(series["symbol"], series["market"], series["interval"])
    if args.write:
        _write_json(out_path, series)
    if args.json:
        print(json.dumps(series, indent=2))
    else:
        q = series["quality"]
        last_close = series["bars"][-1]["close"] if series["bars"] else None
        print("{0} ({1}, {2}) | provider={3} [{4}] | bars={5}/{6} | last={7} | fresh={8}".format(
            series["symbol"], series["market"].upper(), series["timezone"],
            series["provider"], series["data_class"],
            q["bars_clean"], q["bars_raw"], last_close, q["is_fresh"]
        ))
        if args.write:
            print("Saved: {0}".format(out_path))
    return 0


def cmd_quality(args):
    series = fetch_series(
        symbol=args.symbol,
        market=args.market,
        interval=args.interval,
        range_str=args.range,
        provider=args.provider,
        adjusted=args.adjusted,
        offline_path=args.offline,
        now_utc=_parse_now(args.now),
        max_age_minutes=args.max_age_minutes,
        use_cache=args.cache,
        cache_ttl_seconds=args.cache_ttl,
    )
    q = series["quality"]
    if args.json:
        print(json.dumps(q, indent=2))
    else:
        print("DATA QUALITY REPORT: {0} ({1})".format(q["symbol"], q["market"].upper()))
        print("  Provider: {0} | Interval: {1} | Clean/Raw: {2}/{3}".format(
            q["provider"], q["interval"], q["bars_clean"], q["bars_raw"]
        ))
        print("  Duplicates: {0} | Invalid OHLC: {1} | Missing intervals: {2}".format(
            q["duplicate_count"], q["invalid_ohlc_count"], q["missing_count"]
        ))
        print("  Stale minutes: {0} | Fresh: {1}".format(q["stale_minutes"], q["is_fresh"]))
        for w in q["warnings"]:
            print("  Warning: {0}".format(w))
    return 0 if q["bars_clean"] > 0 else 1


def cmd_overview(args):
    mkt = (args.market or "all").strip().lower()
    if args.symbols:
        pairs = [normalize_symbol(s, None if mkt == "all" else mkt) for s in args.symbols.split(",") if s.strip()]
    else:
        pairs = []
        if mkt in ("us", "all"):
            pairs.extend((s, "us") for s in DEFAULT_US_OVERVIEW)
        if mkt in ("nse", "in", "india", "all"):
            pairs.extend((s, "nse") for s in DEFAULT_NSE_OVERVIEW)

    rows = []
    errors = []
    now_dt = _parse_now(args.now)
    for sym, m in pairs:
        try:
            series = fetch_series(
                symbol=sym,
                market=m,
                interval="1d",
                range_str="5d",
                provider=args.provider,
                offline_path=args.offline,
                now_utc=now_dt,
                use_cache=args.cache,
                cache_ttl_seconds=args.cache_ttl,
            )
            bars = series["bars"]
            if len(bars) >= 2:
                prev_c = bars[-2]["close"]
                last_c = bars[-1]["close"]
                chg_pct = ((last_c - prev_c) / prev_c) * 100.0 if prev_c else 0.0
            elif len(bars) == 1:
                last_c = bars[-1]["close"]
                chg_pct = 0.0
            else:
                last_c = None
                chg_pct = 0.0
            rows.append({
                "symbol": series["symbol"],
                "market": series["market"],
                "provider": series["provider"],
                "data_class": series["data_class"],
                "last_close": last_c,
                "change_pct": round(chg_pct, 2),
                "as_of_local": bars[-1]["timestamp_local"] if bars else None,
            })
        except Exception as exc:
            errors.append({"symbol": sym, "market": m, "error": str(exc)})

    payload = {"market": mkt, "rows": rows, "errors": errors}
    if args.json:
        print(json.dumps(payload, indent=2))
    else:
        print("MARKET OVERVIEW ({0}) [delayed/end-of-day public feeds]".format(mkt.upper()))
        for r in rows:
            print("  {0:<12} {1:<4} close={2:<10} chg={3:+.2f}% ({4})".format(
                r["symbol"], r["market"].upper(), r["last_close"], r["change_pct"], r["provider"]
            ))
        for e in errors:
            print("  {0:<12} {1:<4} ERROR: {2}".format(e["symbol"], e["market"].upper(), e["error"]))
    return 0 if rows else 1


def build_parser():
    p = argparse.ArgumentParser(description="Unified market data layer (US & NSE India)")
    sub = p.add_subparsers(dest="command", required=True)

    for name, handler in (("fetch", cmd_fetch), ("quality", cmd_quality)):
        sp = sub.add_parser(name)
        sp.add_argument("symbol", help="Ticker symbol (e.g. AAPL, RELIANCE.NS, ^NSEI)")
        sp.add_argument("--market", choices=["us", "nse"], default=None)
        sp.add_argument("--interval", default="1d")
        sp.add_argument("--range", default="1mo")
        sp.add_argument("--provider", choices=["auto", "yahoo", "stooq", "alpaca", "tradingview", "offline"], default="auto")
        sp.add_argument("--adjusted", action="store_true")
        sp.add_argument("--offline", default=None)
        sp.add_argument("--now", default=None)
        sp.add_argument("--max-age-minutes", type=float, default=None)
        sp.add_argument("--cache", action="store_true")
        sp.add_argument("--cache-ttl", type=int, default=60)
        if name == "fetch":
            sp.add_argument("--write", action="store_true")
            sp.add_argument("--out", default=None)
        sp.add_argument("--json", action="store_true")
        sp.set_defaults(func=handler)

    ov = sub.add_parser("overview")
    ov.add_argument("--market", choices=["us", "nse", "all"], default="all")
    ov.add_argument("--symbols", default=None)
    ov.add_argument("--provider", choices=["auto", "yahoo", "stooq", "alpaca", "offline"], default="auto")
    ov.add_argument("--offline", default=None)
    ov.add_argument("--now", default=None)
    ov.add_argument("--cache", action="store_true")
    ov.add_argument("--cache-ttl", type=int, default=60)
    ov.add_argument("--json", action="store_true")
    ov.set_defaults(func=cmd_overview)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print("Error: {0}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
