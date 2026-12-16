#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 2 Tests: Provider Selection, Validation, Freshness, Cache & Reproducibility."""

import math
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HERMES = os.path.join(ROOT, "agents", "hermes")
if HERMES not in sys.path:
    sys.path.insert(0, HERMES)

import market_data  # noqa: E402
from market_data_validation import (  # noqa: E402
    build_market_data_request,
    compute_dataset_identity,
    evaluate_data_freshness,
    validate_ohlcv_dataset,
)
from nse_mcp_adapter import NSEMCPAdapter  # noqa: E402
from nse_mcp_health import probe_nse_mcp_health  # noqa: E402
from research_orchestrator import ResearchOrchestrator  # noqa: E402
from strategy_experiment import run_strategy_experiment  # noqa: E402


def _make_bars(n=10, start=100.0, interval_days=1):
    bars = []
    base = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc)
    px = float(start)
    for i in range(n):
        dt = base + timedelta(days=i * interval_days)
        px = px * 1.005
        ts = dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        bars.append({
            "timestamp": ts,
            "timestamp_local": ts,
            "timestamp_utc": ts,
            "open": round(px * 0.995, 2),
            "high": round(px * 1.01, 2),
            "low": round(px * 0.99, 2),
            "close": round(px, 2),
            "volume": 100000 + i * 100,
        })
    return bars


class _StubProvider(market_data.MarketDataProvider):
    def __init__(self, pid, bars=None, fail=False, data_status="DELAYED", supported=("us", "nse")):
        super().__init__()
        self.provider_id = pid
        self.data_status = data_status
        self.supported_markets = supported
        self._bars = bars
        self._fail = fail

    def get_historical_data(self, symbol, range_str="6mo", interval="1d"):
        if self._fail:
            raise RuntimeError("Provider {0} disconnected".format(self.provider_id))
        return {
            "ok": True,
            "provider": self.provider_id,
            "symbol": symbol,
            "data_status": self.data_status,
            "retrieved_at": "2026-12-16T04:00:00Z",
            "bars": list(self._bars or []),
        }


class TestPhase10Stage2MarketData(unittest.TestCase):
    def test_01_provider_selection_fallback_and_realtime_rejection(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp)
            # Preferred unconfigured provider with fallback disabled -> explicit None
            req_nofb = build_market_data_request("RELIANCE.NS", preferred_provider="zerodha_kite", allow_fallback=False)
            pid, reason, _ = reg.select_provider_for_request(req_nofb)
            self.assertIsNone(pid)
            self.assertIn("fallback disabled", reason)

            # Preferred unconfigured provider with fallback enabled -> controlled fallback to yahoo_finance
            req_fb = build_market_data_request("RELIANCE.NS", preferred_provider="zerodha_kite", allow_fallback=True)
            pid2, reason2, _ = reg.select_provider_for_request(req_fb)
            self.assertEqual(pid2, "yahoo_finance")
            self.assertIn("Fallback", reason2)

            # Real-time requirement with delayed-only providers -> rejected
            req_rt = build_market_data_request("AAPL", require_realtime=True)
            pid3, reason3, _ = reg.select_provider_for_request(req_rt)
            self.assertIsNone(pid3)
            self.assertIn("real-time required", reason3)

            # Unsupported instrument/market
            reg.providers["us_only"] = _StubProvider("us_only", supported=("us",))
            req_us = build_market_data_request("RELIANCE.NS", preferred_provider="us_only", allow_fallback=False)
            pid4, reason4, _ = reg.select_provider_for_request(req_us)
            self.assertIsNone(pid4)
            self.assertIn("does not support", reason4)

    def test_02_ohlcv_validation_and_outlier_preservation(self):
        bars = _make_bars(5, start=100.0)
        # Inject duplicate, out-of-order, negative price, NaN, impossible high/low, and outlier
        dup = dict(bars[1])
        bad_neg = dict(bars[2], timestamp="2026-01-06T10:00:00Z", timestamp_utc="2026-01-06T10:00:00Z", close=-5.0)
        bad_nan = dict(bars[2], timestamp="2026-01-07T10:00:00Z", timestamp_utc="2026-01-07T10:00:00Z", high=float("nan"))
        bad_hl = dict(bars[2], timestamp="2026-01-08T10:00:00Z", timestamp_utc="2026-01-08T10:00:00Z", high=90.0, low=95.0)
        outlier_bar = {
            "timestamp": "2026-01-10T10:00:00Z",
            "open": 200.0, "high": 210.0, "low": 195.0, "close": 205.0, "volume": 50000,
        }
        mixed = [bars[0], bars[2], bars[1], dup, bad_neg, bad_nan, bad_hl, outlier_bar]
        val = validate_ohlcv_dataset(mixed, "AAPL", interval="1d", outlier_pct=50.0)
        self.assertEqual(val["validation_status"], "DEGRADED")
        self.assertEqual(val["duplicate_count"], 1)
        self.assertEqual(val["out_of_order_count"], 1)
        self.assertEqual(val["invalid_candle_count"], 3)
        self.assertEqual(val["outlier_count"], 1)
        # Outlier must be preserved, NOT deleted!
        self.assertTrue(any(b["close"] == 205.0 for b in val["clean_bars"]))

        # Invalid date range
        with self.assertRaises(ValueError):
            build_market_data_request("AAPL", start_date="2026-05-01", end_date="2026-01-01")

    def test_03_freshness_session_awareness_and_holidays(self):
        # Active NSE session (2026-12-16 10:00 IST = 04:30 UTC) with 10-min-old delayed data -> DELAYED (not stale)
        now_active = datetime(2026, 12, 16, 4, 30, tzinfo=timezone.utc)
        ts_10m = (now_active - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M:%SZ")
        f_del = evaluate_data_freshness(ts_10m, "nse", data_status="DELAYED", now_dt=now_active)
        self.assertEqual(f_del["freshness_status"], "DELAYED")
        self.assertFalse(f_del["is_stale"])

        # Active NSE session with 2-hour-old data -> STALE
        ts_2h = (now_active - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
        f_stale = evaluate_data_freshness(ts_2h, "nse", data_status="DELAYED", now_dt=now_active)
        self.assertEqual(f_stale["freshness_status"], "STALE")
        self.assertTrue(f_stale["is_stale"])

        # Weekend (Saturday 2026-12-12) with Friday close -> NOT stale
        sat = datetime(2026, 12, 12, 6, 0, tzinfo=timezone.utc)
        fri_close = datetime(2026, 12, 11, 10, 0, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        f_wknd = evaluate_data_freshness(fri_close, "nse", data_status="DELAYED", now_dt=sat)
        self.assertFalse(f_wknd["is_stale"])

        # Holiday awareness (yesterday's close on a market holiday -> NOT stale)
        yest_close = datetime(2026, 12, 15, 10, 0, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        f_hol = evaluate_data_freshness(yest_close, "nse", data_status="DELAYED", holidays={"2026-12-16"}, now_dt=now_active)
        self.assertEqual(f_hol["session_state"], "NSE_HOLIDAY")
        self.assertFalse(f_hol["is_stale"])

    def test_04_provider_isolated_caching_and_reproducibility(self):
        bars_a = _make_bars(5, start=100.0)
        bars_b = _make_bars(5, start=200.0)
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp)
            reg.providers["prov_a"] = _StubProvider("prov_a", bars=bars_a, data_status="HISTORICAL")
            reg.providers["prov_b"] = _StubProvider("prov_b", bars=bars_b, data_status="HISTORICAL")

            r_a = reg.fetch_market_data(build_market_data_request("AAPL", preferred_provider="prov_a", allow_fallback=False))
            r_b = reg.fetch_market_data(build_market_data_request("AAPL", preferred_provider="prov_b", allow_fallback=False))
            self.assertTrue(r_a["ok"])
            self.assertTrue(r_b["ok"])
            self.assertNotEqual(r_a["dataset_identity"]["sha256"], r_b["dataset_identity"]["sha256"])

            # Cache hit preserves provider isolation
            r_a_cached = reg.fetch_market_data(build_market_data_request("AAPL", preferred_provider="prov_a", allow_fallback=False), allow_cache=True)
            self.assertEqual(r_a_cached["data_status"], "CACHED")
            self.assertEqual(r_a_cached["provider"], "prov_a")
            self.assertEqual(r_a_cached["dataset_identity"]["sha256"], r_a["dataset_identity"]["sha256"])

            # Invalidate prov_a only
            inv = reg.invalidate_cache(provider="prov_a")
            self.assertEqual(inv["removed"], 1)

            # Dataset identity stability vs changed candle
            id1 = compute_dataset_identity(bars_a, "prov_a", "AAPL", "US_EQUITIES", "1d")
            id2 = compute_dataset_identity(bars_a, "prov_a", "AAPL", "US_EQUITIES", "1d")
            self.assertEqual(id1["sha256"], id2["sha256"])
            mod = [dict(bars_a[0], close=999.0)] + bars_a[1:]
            id3 = compute_dataset_identity(mod, "prov_a", "AAPL", "US_EQUITIES", "1d")
            self.assertNotEqual(id1["sha256"], id3["sha256"])

    def test_05_consumer_integration_and_nse_adapter_honesty(self):
        # Backtest rejects invalid data
        bad_exp = run_strategy_experiment("RELIANCE.NS", "nse", [{"open": 10, "high": 5, "low": 8, "close": 9}], "momentum_breakout")
        self.assertFalse(bad_exp["ok"])
        self.assertEqual(bad_exp["validation_status"], "INVALID")

        # Research orchestrator records data_provenance and dataset_identity
        with tempfile.TemporaryDirectory() as tmp:
            orch = ResearchOrchestrator(base_dir=tmp, permissions_path=os.path.join(ROOT, "agents", "hermes", "permissions.yaml"))
            bars = _make_bars(60, start=2500.0)
            res = orch.run_investigation(
                "Validate Stage 2 provenance",
                symbols=["RELIANCE.NS"],
                market="nse",
                offline_bars_map={"RELIANCE.NS": bars},
            )
            self.assertIn("RELIANCE.NS", res["data_provenance"])
            self.assertIn("dataset_identity", res["data_provenance"]["RELIANCE.NS"])

            # Internal NSE adapter never claims official NSE
            hc = probe_nse_mcp_health(NSEMCPAdapter(base_dir=tmp), live_probe=False)
            self.assertFalse(hc["is_official_nse"])
            self.assertEqual(hc["mode"], "internal_adapter")


if __name__ == "__main__":
    unittest.main()
