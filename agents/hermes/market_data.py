#!/usr/bin/env python3
"""MARCUS Phase 9 Provider-Based Market Data Infrastructure.

Python 3.8+ standard-library only.
Replaces static/local-only assumptions with a unified MarketDataProvider
interface, ProviderRegistry, explicit-TTL cache, market calendar awareness
(NYSE ET & NSE/BSE IST), data-quality validation, and mandatory provenance
disclosure on every quote and OHLCV response.

Never fabricates quotes or prices. Never silently substitutes cached data
for live data.
"""

import json
import os
import sys
import time
from datetime import datetime, time as dtime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
DATA_DIR = os.path.join(ROOT, "trader-data")
NSE_DIR = os.path.join(ROOT, "trader-nse-scanner")

for p in (HERE, DATA_DIR, NSE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import contracts as data_contracts  # noqa: E402
import data as trader_data  # noqa: E402

UTC = timezone.utc


def _utc_now():
    return datetime.now(UTC)


def _utc_iso(dt=None):
    return (dt or _utc_now()).strftime("%Y-%m-%dT%H:%M:%SZ")


def infer_instrument_type(symbol):
    """Infer instrument_type (INDEX, EQUITY, ETF, COMMODITY, CURRENCY)."""
    s = str(symbol or "").strip().upper()
    if s.startswith("^"):
        return "INDEX"
    if s.endswith("=F"):
        return "COMMODITY"
    if s.endswith("=X"):
        return "CURRENCY"
    if s in ("SPY", "QQQ", "IWM", "DIA", "NIFTYBEES.NS", "BANKBEES.NS", "GLD", "SLV"):
        return "ETF"
    return "EQUITY"


def infer_exchange_and_market(symbol):
    """Infer exchange and market calendar from symbol suffix/prefix."""
    s = str(symbol or "").strip().upper()
    if s.endswith(".NS") or s in ("^NSEI", "^NSEBANK", "NIFTY", "BANKNIFTY"):
        return "NSE", "nse"
    if s.endswith(".BO") or s in ("^BSESN", "SENSEX"):
        return "BSE", "nse"
    if s.endswith("=F"):
        return "COMMODITIES", "us"
    if s.endswith("=X"):
        return "FX", "fx"
    return "US_EQUITIES", "us"


def normalize_market_symbol(symbol):
    """Normalize common aliases (RELIANCE -> RELIANCE.NS if Indian shorthand, NIFTY -> ^NSEI)."""
    s = str(symbol or "").strip().upper()
    aliases = {
        "NIFTY": "^NSEI",
        "NIFTY50": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "SENSEX": "^BSESN",
        "GOLD": "GC=F",
        "CRUDE": "CL=F",
        "USDINR": "INR=X",
        "EURUSD": "EURUSD=X",
    }
    if s in aliases:
        return aliases[s]
    indian_bluechips = {
        "RELIANCE", "TCS", "INFY", "HDFCBANK", "ICICIBANK", "SBIN", "ITC",
        "LT", "AXISBANK", "KOTAKBANK", "BHARTIARTL", "HINDUNILVR", "BAJFINANCE",
        "ASIANPAINT", "MARUTI", "SUNPHARMA", "TITAN", "WIPRO", "TATAMOTORS",
    }
    if s in indian_bluechips:
        return s + ".NS"
    return s


def is_market_open(market):
    """Return (market_open: bool, session_state: str) using ET / IST clocks."""
    now_utc = _utc_now()
    if market == "fx":
        wd = now_utc.weekday()
        if wd == 5 or (wd == 6 and now_utc.hour < 22) or (wd == 4 and now_utc.hour >= 22):
            return False, "FX_WEEKEND_CLOSED"
        return True, "FX_24H_OPEN"
    if market == "nse":
        try:
            import nse_market as nse_mkt
            st = nse_mkt.market_status()
            if isinstance(st, dict):
                return bool(st.get("is_open", False)), str(st.get("state") or st.get("status") or "UNKNOWN")
        except Exception:
            pass
        ist_now = now_utc.astimezone(data_contracts.IST)
        if ist_now.weekday() >= 5:
            return False, "NSE_WEEKEND_CLOSED"
        t = ist_now.time()
        if dtime(9, 15) <= t <= dtime(15, 30):
            return True, "NSE_REGULAR_OPEN"
        return False, "NSE_CLOSED"
    et_now = now_utc.astimezone(timezone(timedelta(hours=-5)))
    if et_now.weekday() >= 5:
        return False, "US_WEEKEND_CLOSED"
    t = et_now.time()
    if dtime(9, 30) <= t <= dtime(16, 0):
        return True, "US_REGULAR_OPEN"
    if dtime(4, 0) <= t < dtime(9, 30):
        return False, "US_PRE_MARKET"
    if dtime(16, 0) < t <= dtime(20, 0):
        return False, "US_AFTER_HOURS"
    return False, "US_CLOSED"


class MarketDataProvider(object):
    """Abstract base class for MARCUS Phase 9 Market Data Providers."""

    provider_id = "base"
    data_status = "DELAYED"
    supported_markets = ("us", "nse", "global", "etf", "commodities", "fx")

    def __init__(self):
        self.connected = False
        self.subscriptions = set()
        self.last_error = None
        self.last_health_at = None

    def connect(self):
        raise NotImplementedError

    def disconnect(self):
        self.connected = False
        return {"provider": self.provider_id, "connected": False}

    def health_check(self):
        raise NotImplementedError

    def get_quote(self, symbol):
        raise NotImplementedError

    def get_historical_data(self, symbol, range_str="6mo", interval="1d"):
        raise NotImplementedError

    def get_ohlcv(self, symbol, timeframe="1d", range_str="1mo"):
        return self.get_historical_data(symbol, range_str=range_str, interval=timeframe)

    def get_orderbook(self, symbol):
        return {
            "ok": False,
            "provider": self.provider_id,
            "instrument": symbol,
            "status": "ORDERBOOK_UNAVAILABLE",
            "reason": "Provider '{0}' does not expose L2 orderbook via this feed.".format(self.provider_id),
        }

    def get_instruments(self, market=None):
        return []

    def subscribe(self, symbols):
        for s in (symbols or []):
            self.subscriptions.add(normalize_market_symbol(s))
        return sorted(self.subscriptions)

    def unsubscribe(self, symbols):
        for s in (symbols or []):
            self.subscriptions.discard(normalize_market_symbol(s))
        return sorted(self.subscriptions)


class YahooFinanceProvider(MarketDataProvider):
    """Real Yahoo Finance delayed market data provider via trader-data/data.py."""

    provider_id = "yahoo_finance"
    data_status = "DELAYED"
    supported_markets = ("us", "nse", "bse", "global", "etf", "commodities", "fx", "index")

    def connect(self):
        hc = self.health_check()
        self.connected = bool(hc.get("ok"))
        return hc

    def health_check(self):
        t0 = time.time()
        try:
            raw = trader_data._yahoo_fetch_raw("SPY", interval="1d", range_str="5d", retries=1, pause=0.2)
            chart = (raw.get("chart") or {}).get("result") or []
            ok = bool(chart)
            self.connected = ok
            self.last_error = None if ok else "Empty chart result"
            self.last_health_at = _utc_iso()
            return {
                "ok": ok,
                "provider": self.provider_id,
                "status": "CONNECTED" if ok else "DEGRADED",
                "data_status": self.data_status,
                "latency_ms": round((time.time() - t0) * 1000.0, 1),
                "checked_at": self.last_health_at,
                "error": self.last_error,
            }
        except Exception as exc:
            self.connected = False
            self.last_error = str(exc)
            self.last_health_at = _utc_iso()
            return {
                "ok": False,
                "provider": self.provider_id,
                "status": "DISCONNECTED",
                "data_status": self.data_status,
                "latency_ms": round((time.time() - t0) * 1000.0, 1),
                "checked_at": self.last_health_at,
                "error": self.last_error,
            }

    def get_quote(self, symbol):
        sym = normalize_market_symbol(symbol)
        exchange, market = infer_exchange_and_market(sym)
        mkt_open, sess_state = is_market_open(market)
        raw = trader_data._yahoo_fetch_raw(sym, interval="1d", range_str="5d", retries=2, pause=0.3)
        res_list = (raw.get("chart") or {}).get("result") or []
        if not res_list:
            raise trader_data.ProviderError("No quote data returned for {0}".format(sym))
        meta = res_list[0].get("meta") or {}
        bars, _corp_actions = trader_data._parse_yahoo_chart(raw, sym, "1d", adjusted=False)
        last_bar = bars[-1] if bars else {}
        price = meta.get("regularMarketPrice")
        if price is None and last_bar:
            price = last_bar.get("close")
        prev_close = meta.get("chartPreviousClose") or meta.get("previousClose")
        if prev_close is None and len(bars) >= 2:
            prev_close = bars[-2].get("close")
        change = (float(price) - float(prev_close)) if (price is not None and prev_close) else None
        change_pct = (change / float(prev_close) * 100.0) if (change is not None and prev_close) else None

        ts_raw = meta.get("regularMarketTime")
        if ts_raw:
            ts_dt = data_contracts.parse_timestamp(ts_raw)
            ts_iso = data_contracts.utc_iso(ts_dt)
            freshness = max(0.0, (_utc_now() - ts_dt).total_seconds())
        else:
            ts_iso = last_bar.get("timestamp") or _utc_iso()
            freshness = None

        retrieved_at = _utc_iso()
        inst_type = infer_instrument_type(sym)
        return {
            "ok": True,
            "provider": self.provider_id,
            "symbol": sym,
            "instrument": sym,
            "instrument_type": inst_type,
            "exchange": meta.get("exchangeName") or exchange,
            "market": market,
            "currency": meta.get("currency") or ("INR" if market == "nse" else "USD"),
            "price": round(float(price), 4) if price is not None else None,
            "prev_close": round(float(prev_close), 4) if prev_close is not None else None,
            "change": round(change, 4) if change is not None else None,
            "change_pct": round(change_pct, 2) if change_pct is not None else None,
            "volume": meta.get("regularMarketVolume") or last_bar.get("volume"),
            "timestamp": ts_iso,
            "retrieved_at": retrieved_at,
            "data_status": self.data_status,
            "delay_seconds": 900,
            "delay_note": "Delayed public Yahoo Finance feed (~15m)",
            "freshness_seconds": round(freshness, 1) if freshness is not None else None,
            "market_open": mkt_open,
            "market_session_state": sess_state,
            "validation_status": "VALID" if price is not None else "INVALID",
        }

    def get_historical_data(self, symbol, range_str="6mo", interval="1d"):
        sym = normalize_market_symbol(symbol)
        exchange, market = infer_exchange_and_market(sym)
        inst_type = infer_instrument_type(sym)
        mkt_open, sess_state = is_market_open(market)
        series = trader_data.fetch_series(
            sym, market=market, interval=interval, range_str=range_str,
            provider="yahoo", adjusted=True,
        )
        quality = series.get("quality") or {}
        bars = series.get("bars") or []
        last_ts = (bars[-1].get("timestamp") or bars[-1].get("ts") or bars[-1].get("time")) if bars else None
        last_ts = last_ts or _utc_iso()
        retrieved_at = _utc_iso()
        return {
            "ok": True,
            "provider": self.provider_id,
            "symbol": sym,
            "instrument": sym,
            "instrument_type": inst_type,
            "exchange": exchange,
            "market": market,
            "interval": interval,
            "range": range_str,
            "timestamp": last_ts,
            "retrieved_at": retrieved_at,
            "data_status": "HISTORICAL" if interval in ("1d", "1wk", "1mo") else self.data_status,
            "delay_seconds": 900,
            "delay_note": "Historical/delayed Yahoo Finance OHLCV",
            "freshness_seconds": 0.0,
            "market_open": mkt_open,
            "market_session_state": sess_state,
            "validation_status": "VALID" if bars else "INVALID",
            "series": series,
            "quality": quality,
            "bars": bars,
        }

    def get_instruments(self, market=None):
        us = list(trader_data.DEFAULT_US_OVERVIEW)
        nse = list(trader_data.DEFAULT_NSE_OVERVIEW)
        comm = ["GC=F", "CL=F", "SI=F"]
        fx = ["INR=X", "EURUSD=X", "GBPUSD=X"]
        if market == "us":
            return us
        if market in ("nse", "india", "bse"):
            return nse
        if market == "commodities":
            return comm
        if market == "fx":
            return fx
        return us + nse + comm + fx


class CredentialedProviderStub(MarketDataProvider):
    """Honest status wrapper for broker/licensed APIs requiring user credentials."""

    def __init__(self, provider_id, required_env_vars, supported_markets=("nse", "bse")):
        super().__init__()
        self.provider_id = provider_id
        self.required_env_vars = list(required_env_vars)
        self.supported_markets = tuple(supported_markets)

    def is_configured(self):
        return all(bool(os.environ.get(v, "").strip()) for v in self.required_env_vars)

    def connect(self):
        return self.health_check()

    def health_check(self):
        missing = [v for v in self.required_env_vars if not os.environ.get(v, "").strip()]
        if missing:
            return {
                "ok": False,
                "provider": self.provider_id,
                "status": "NOT_CONFIGURED",
                "missing_env": missing,
                "checked_at": _utc_iso(),
            }
        return {
            "ok": False,
            "provider": self.provider_id,
            "status": "CREDENTIALS_PRESENT_UNVERIFIED",
            "checked_at": _utc_iso(),
        }

    def get_quote(self, symbol):
        raise trader_data.ProviderError(
            "{0} is not connected (missing env: {1})".format(
                self.provider_id, ", ".join(self.required_env_vars)
            )
        )

    def get_historical_data(self, symbol, range_str="6mo", interval="1d"):
        raise trader_data.ProviderError(
            "{0} is not connected (missing env: {1})".format(
                self.provider_id, ", ".join(self.required_env_vars)
            )
        )


class NSEMCPProvider(MarketDataProvider):
    """NSE MCP Market Data Provider (authorized external MCP or internal delayed adapter)."""

    provider_id = "nse_mcp"
    data_status = "DELAYED"
    supported_markets = ("nse", "bse", "index")

    def __init__(self, base_dir="trader"):
        super(NSEMCPProvider, self).__init__()
        self.base_dir = base_dir
        self._adapter = None

    def _get_adapter(self):
        if self._adapter is None:
            from nse_mcp_adapter import NSEMCPAdapter
            self._adapter = NSEMCPAdapter(base_dir=self.base_dir)
        return self._adapter

    def connect(self):
        res = self._get_adapter().connect()
        self.connected = bool(res.get("ok"))
        return res

    def health_check(self):
        from nse_mcp_health import probe_nse_mcp_health
        hc = probe_nse_mcp_health(self._get_adapter(), live_probe=False)
        self.connected = bool(hc.get("ok"))
        return hc

    def get_quote(self, symbol):
        return self._get_adapter().get_quote(symbol)

    def get_historical_data(self, symbol, range_str="6mo", interval="1d"):
        return self._get_adapter().get_history(symbol, range_str=range_str, interval=interval)


class ProviderRegistry(object):
    """Registry with health monitoring, explicit-TTL cache, and provider failover."""

    def __init__(self, base_dir="trader", quote_ttl_seconds=30, hist_ttl_seconds=300):
        self.base_dir = base_dir
        self.quote_ttl_seconds = int(quote_ttl_seconds)
        self.hist_ttl_seconds = int(hist_ttl_seconds)
        self.cache_path = os.path.join(base_dir, "cache", "market_data_ttl.json")
        self.providers = {
            "yahoo_finance": YahooFinanceProvider(),
            "nse_mcp": NSEMCPProvider(base_dir=base_dir),
            "alpaca_data": CredentialedProviderStub("alpaca_data", ["APCA_API_KEY_ID", "APCA_API_SECRET_KEY"], ("us", "etf")),
            "zerodha_kite": CredentialedProviderStub("zerodha_kite", ["KITE_API_KEY", "KITE_ACCESS_TOKEN"], ("nse", "bse")),
            "angel_smartapi": CredentialedProviderStub("angel_smartapi", ["SMARTAPI_API_KEY", "SMARTAPI_CLIENT_CODE"], ("nse", "bse")),
        }

    def select_provider(self, symbol, market=None):
        """Deterministically select the best available provider and expose the reason."""
        sym = normalize_market_symbol(symbol)
        exch, mkt = infer_exchange_and_market(sym)
        target_mkt = market or mkt
        if target_mkt in ("nse", "bse"):
            for pid in ("zerodha_kite", "angel_smartapi"):
                prov = self.providers.get(pid)
                if prov and hasattr(prov, "is_configured") and prov.is_configured():
                    return pid, "Authenticated Indian broker provider '{0}' configured for {1}".format(pid, exch)
            if os.environ.get("MARCUS_NSE_MCP_CMD", "").strip():
                return "nse_mcp", "External authorized NSE MCP server configured for {0}".format(exch)
            return "yahoo_finance", "Delayed public Yahoo Finance selected for {0} (credentialed broker/external MCP not configured)".format(exch)
        if target_mkt == "us":
            prov = self.providers.get("alpaca_data")
            if prov and hasattr(prov, "is_configured") and prov.is_configured():
                return "alpaca_data", "Authenticated Alpaca Data API configured for US equities"
        return "yahoo_finance", "Delayed public Yahoo Finance selected for {0} ({1})".format(exch, target_mkt)

    def select_provider_for_request(self, request):
        """Deterministic provider selection & controlled fallback policy for MarketDataRequest."""
        sym = normalize_market_symbol(request["symbol"])
        exch, mkt = infer_exchange_and_market(sym)
        pref = request.get("preferred_provider")
        allow_fb = bool(request.get("allow_fallback", True))
        req_rt = bool(request.get("require_realtime", False)) or (not bool(request.get("accept_delayed", True)))

        def _is_eligible(pid):
            prov = self.providers.get(pid)
            if prov is None:
                return False, "Provider '{0}' not registered".format(pid)
            if hasattr(prov, "is_configured") and not prov.is_configured():
                return False, "Provider '{0}' is NOT_CONFIGURED (missing credentials)".format(pid)
            if mkt not in getattr(prov, "supported_markets", ()) and exch.lower() not in getattr(prov, "supported_markets", ()):
                return False, "Provider '{0}' does not support market '{1}'".format(pid, mkt)
            if req_rt and getattr(prov, "data_status", "DELAYED") != "LIVE":
                return False, "Provider '{0}' only supplies {1} data (real-time required)".format(pid, getattr(prov, "data_status", "DELAYED"))
            return True, None

        if pref:
            ok_pref, err_pref = _is_eligible(pref)
            if ok_pref:
                fb = ["yahoo_finance"] if (allow_fb and pref != "yahoo_finance" and _is_eligible("yahoo_finance")[0]) else []
                return pref, "Preferred provider '{0}' selected for {1}".format(pref, sym), fb
            if not allow_fb:
                return None, "Preferred provider '{0}' unavailable ({1}) and fallback disabled".format(pref, err_pref), []
            # Controlled fallback
            default_pid, default_reason = self.select_provider(sym, market=mkt)
            ok_def, err_def = _is_eligible(default_pid)
            if ok_def:
                return default_pid, "Fallback from '{0}' ({1}) -> '{2}' ({3})".format(pref, err_pref, default_pid, default_reason), [default_pid]
            return None, "Preferred provider '{0}' unavailable ({1}) and fallback '{2}' ineligible ({3})".format(pref, err_pref, default_pid, err_def), []

        default_pid, default_reason = self.select_provider(sym, market=mkt)
        ok_def, err_def = _is_eligible(default_pid)
        if ok_def:
            fb = ["yahoo_finance"] if (allow_fb and default_pid != "yahoo_finance" and _is_eligible("yahoo_finance")[0]) else []
            return default_pid, default_reason, fb
        return None, "No eligible provider for {0}: {1}".format(sym, err_def), []

    def validate_ohlcv_series(self, bars, symbol, interval="1d", outlier_pct=50.0):
        """Validate OHLCV consistency, duplicates, ordering, and extreme price outliers (preserving outliers)."""
        from market_data_validation import validate_ohlcv_dataset
        sym = normalize_market_symbol(symbol)
        is_idx = infer_instrument_type(sym) == "INDEX"
        return validate_ohlcv_dataset(bars, sym, interval=interval, outlier_pct=outlier_pct, is_index=is_idx)

    def invalidate_cache(self, provider=None, symbol=None):
        """Invalidate provider-isolated cache entries."""
        cache = self._load_cache()
        removed = 0
        for bucket in ("quotes", "historical"):
            items = cache.get(bucket) or {}
            keep = {}
            for k, v in items.items():
                if provider and not str(k).startswith(str(provider) + ":"):
                    keep[k] = v
                    continue
                if symbol and normalize_market_symbol(symbol) not in str(k):
                    keep[k] = v
                    continue
                removed += 1
            cache[bucket] = keep
        self._save_cache(cache)
        return {"removed": removed}

    def fetch_market_data(self, request_or_symbol, allow_cache=False, now_dt=None):
        """Execute full Stage 2 pipeline: Request -> Select -> Retrieve -> Validate -> Freshness -> Provenance -> Cache."""
        from market_data_validation import (
            build_market_data_request,
            build_market_data_response,
            evaluate_data_freshness,
            validate_ohlcv_dataset,
        )
        req = dict(request_or_symbol) if isinstance(request_or_symbol, dict) else build_market_data_request(request_or_symbol)
        sym = normalize_market_symbol(req["symbol"])
        req["symbol"] = sym
        exch, mkt = infer_exchange_and_market(sym)
        req.setdefault("exchange", exch)
        tf = req.get("timeframe", "1d")
        rng = req.get("range_str", "6mo")
        date_key = "{0}_{1}".format(req.get("start_date") or "", req.get("end_date") or "") if (req.get("start_date") or req.get("end_date")) else rng

        pid, sel_reason, fb_chain = self.select_provider_for_request(req)
        if pid is None:
            return {
                "ok": False,
                "symbol": sym,
                "exchange": exch,
                "provider": "NONE",
                "data_status": "DISCONNECTED",
                "validation_status": "INVALID",
                "freshness_status": "UNKNOWN",
                "bars": [],
                "error": sel_reason,
                "selection_reason": sel_reason,
            }

        # Provider-isolated cache key
        cache_key = "{0}:{1}:{2}:{3}:{4}".format(pid, sym, exch, tf, date_key)
        now_ts = time.time()
        if allow_cache:
            cache = self._load_cache()
            entry = (cache.get("historical") or {}).get(cache_key)
            if entry and (now_ts - float(entry.get("cached_epoch", 0))) <= self.hist_ttl_seconds:
                cached_resp = dict(entry["data"])
                cached_resp["data_status"] = "CACHED"
                cached_resp["freshness_status"] = "CACHED"
                if isinstance(cached_resp.get("provenance"), dict):
                    cached_resp["provenance"] = dict(cached_resp["provenance"])
                    cached_resp["provenance"]["cache_status"] = "HIT"
                return cached_resp

        try_pids = [pid] + [p for p in fb_chain if p != pid]
        last_err = None
        for idx, cur_pid in enumerate(try_pids):
            prov = self.providers.get(cur_pid)
            if not prov:
                continue
            try:
                raw_res = prov.get_historical_data(sym, range_str=rng, interval=tf)
                bars = raw_res.get("bars") or []
                val_res = validate_ohlcv_dataset(
                    bars, sym, interval=tf,
                    start_date=req.get("start_date"), end_date=req.get("end_date"),
                    is_index=(infer_instrument_type(sym) == "INDEX"),
                )
                clean_bars = val_res["clean_bars"]
                latest_ts = (clean_bars[-1].get("timestamp_utc") or clean_bars[-1].get("timestamp")) if clean_bars else None
                raw_status = raw_res.get("data_status") or getattr(prov, "data_status", "DELAYED")
                fresh_res = evaluate_data_freshness(
                    latest_ts, mkt, data_status=raw_status,
                    max_age_seconds=req.get("max_age_seconds"),
                    is_market_open_fn=is_market_open,
                    now_dt=now_dt,
                )
                is_official = bool(raw_res.get("is_official_nse", False)) if cur_pid == "nse_mcp" else False
                prov_type = "internal_adapter" if (cur_pid == "nse_mcp" and not is_official) else "public_delayed_feed"
                resp = build_market_data_response(
                    request=req,
                    bars=clean_bars,
                    provider=cur_pid,
                    provider_type=prov_type,
                    data_status=raw_status,
                    validation_result=val_res,
                    freshness_result=fresh_res,
                    selection_reason=sel_reason,
                    fallback_used=(idx > 0 or "Fallback" in sel_reason),
                    fallback_reason=last_err if idx > 0 else None,
                    is_official_exchange=is_official,
                    cached=False,
                    retrieved_at=raw_res.get("retrieved_at"),
                    transformations=["symbol_normalization", "ohlcv_validation", "utc_timestamp_normalization"],
                )
                iso_key = "{0}:{1}:{2}:{3}:{4}".format(cur_pid, sym, exch, tf, date_key)
                cache = self._load_cache()
                cache["historical"][iso_key] = {"cached_epoch": now_ts, "data": resp}
                self._save_cache(cache)
                return resp
            except Exception as exc:
                last_err = str(exc)

        return {
            "ok": False,
            "symbol": sym,
            "exchange": exch,
            "provider": "NONE",
            "data_status": "DISCONNECTED",
            "validation_status": "INVALID",
            "freshness_status": "UNKNOWN",
            "bars": [],
            "error": last_err or "All selected providers failed",
            "selection_reason": sel_reason,
        }

    def _load_cache(self):
        if not os.path.isfile(self.cache_path):
            return {"quotes": {}, "historical": {}}
        try:
            with open(self.cache_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict):
                doc.setdefault("quotes", {})
                doc.setdefault("historical", {})
                return doc
        except Exception:
            pass
        return {"quotes": {}, "historical": {}}

    def _save_cache(self, cache):
        os.makedirs(os.path.dirname(self.cache_path), exist_ok=True)
        with open(self.cache_path, "w", encoding="utf-8") as fh:
            json.dump(cache, fh, indent=2)

    def health_summary(self, live_probe=False):
        summary = {}
        any_connected = False
        for pid, prov in self.providers.items():
            if pid == "yahoo_finance" and not live_probe:
                summary[pid] = {
                    "ok": prov.connected,
                    "provider": pid,
                    "status": "CONNECTED" if prov.connected else "READY_UNPROBED",
                    "data_status": prov.data_status,
                }
            else:
                hc = prov.health_check()
                summary[pid] = hc
                if hc.get("ok"):
                    any_connected = True
        return {
            "connected": any_connected,
            "market_data_banner": "DELAYED (yahoo_finance)" if any_connected else "MARKET DATA: DISCONNECTED",
            "providers": summary,
            "checked_at": _utc_iso(),
        }

    def get_quote(self, symbol, allow_cache=False):
        sym = normalize_market_symbol(symbol)
        now_ts = time.time()
        if allow_cache:
            cache = self._load_cache()
            entry = (cache.get("quotes") or {}).get(sym)
            if entry and (now_ts - float(entry.get("cached_epoch", 0))) <= self.quote_ttl_seconds:
                q = dict(entry["data"])
                q["data_status"] = "CACHED"
                q["cache_age_seconds"] = round(now_ts - float(entry.get("cached_epoch", 0)), 1)
                return q

        last_err = None
        selected_pid, sel_reason = self.select_provider(sym)
        try_order = [selected_pid] + [p for p in ("yahoo_finance",) if p != selected_pid]
        for pid in try_order:
            prov = self.providers.get(pid)
            if not prov:
                continue
            try:
                q = prov.get_quote(sym)
                q["selection_reason"] = sel_reason
                cache = self._load_cache()
                cache["quotes"][sym] = {"cached_epoch": now_ts, "data": q}
                self._save_cache(cache)
                return q
            except Exception as exc:
                last_err = str(exc)

        is_invalid = "404" in str(last_err or "") or "empty" in str(last_err or "").lower()
        return {
            "ok": False,
            "provider": "NONE",
            "symbol": sym,
            "instrument": sym,
            "instrument_type": infer_instrument_type(sym),
            "exchange": infer_exchange_and_market(sym)[0],
            "timestamp": _utc_iso(),
            "retrieved_at": _utc_iso(),
            "data_status": "INVALID" if is_invalid else "DISCONNECTED",
            "delay_seconds": None,
            "freshness_seconds": None,
            "market_open": is_market_open(infer_exchange_and_market(sym)[1])[0],
            "validation_status": "INVALID" if is_invalid else "UNVERIFIED",
            "error": last_err or "MARKET DATA: DISCONNECTED",
        }

    def get_ohlcv(self, symbol, timeframe="1d", range_str="6mo", allow_cache=False):
        sym = normalize_market_symbol(symbol)
        cache_key = "{0}:{1}:{2}".format(sym, timeframe, range_str)
        now_ts = time.time()
        if allow_cache:
            cache = self._load_cache()
            entry = (cache.get("historical") or {}).get(cache_key)
            if entry and (now_ts - float(entry.get("cached_epoch", 0))) <= self.hist_ttl_seconds:
                d = dict(entry["data"])
                d["data_status"] = "CACHED"
                return d

        last_err = None
        selected_pid, sel_reason = self.select_provider(sym)
        try_order = [selected_pid] + [p for p in ("yahoo_finance",) if p != selected_pid]
        for pid in try_order:
            prov = self.providers.get(pid)
            if not prov:
                continue
            try:
                res = prov.get_historical_data(sym, range_str=range_str, interval=timeframe)
                res["selection_reason"] = sel_reason
                cache = self._load_cache()
                cache["historical"][cache_key] = {"cached_epoch": now_ts, "data": res}
                self._save_cache(cache)
                return res
            except Exception as exc:
                last_err = str(exc)

        return {
            "ok": False,
            "provider": "NONE",
            "instrument": sym,
            "exchange": infer_exchange_and_market(sym)[0],
            "timestamp": _utc_iso(),
            "retrieved_at": _utc_iso(),
            "data_status": "DISCONNECTED",
            "freshness_seconds": None,
            "market_open": is_market_open(infer_exchange_and_market(sym)[1])[0],
            "bars": [],
            "error": last_err or "MARKET DATA: DISCONNECTED",
        }

    def get_market_overview(self, market="india"):
        m = str(market or "india").lower()
        if m in ("india", "nse", "bse"):
            symbols = ["^NSEI", "^NSEBANK", "RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"]
        elif m in ("global", "macro"):
            symbols = ["SPY", "QQQ", "^NSEI", "GC=F", "CL=F", "INR=X"]
        else:
            symbols = ["SPY", "QQQ", "AAPL", "MSFT", "NVDA", "TSLA"]
        quotes = [self.get_quote(s) for s in symbols]
        ok_count = sum(1 for q in quotes if q.get("ok"))
        return {
            "ok": ok_count > 0,
            "market": m,
            "status": "DELAYED" if ok_count > 0 else "DISCONNECTED",
            "quotes": quotes,
            "retrieved_at": _utc_iso(),
        }
