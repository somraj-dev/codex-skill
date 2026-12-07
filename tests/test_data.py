import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

from _load import ROOT, load

contracts = load("trader-data", "contracts")
data_mod = load("trader-data", "data")
FIXTURES = os.path.join(ROOT, "tests", "fixtures", "trader-data")


class TestContractsAndTimezones(unittest.TestCase):
    def test_symbol_normalization_us_and_nse(self):
        self.assertEqual(contracts.normalize_symbol("aapl", "us"), ("AAPL", "us"))
        self.assertEqual(contracts.normalize_symbol("reliance", "nse"), ("RELIANCE.NS", "nse"))
        self.assertEqual(contracts.normalize_symbol("TCS.NS"), ("TCS.NS", "nse"))
        self.assertEqual(contracts.normalize_symbol("^nsei"), ("^NSEI", "nse"))

    def test_eastern_dst_and_ist_conversions(self):
        # Winter EST (-05:00)
        jan_utc = datetime(2026, 1, 15, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(contracts.to_eastern(jan_utc).strftime("%H:%M%z"), "10:00-0500")
        # Summer EDT (-04:00)
        jul_utc = datetime(2026, 7, 15, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(contracts.to_eastern(jul_utc).strftime("%H:%M%z"), "11:00-0400")
        # India IST (+05:30) year-round
        self.assertEqual(contracts.to_ist(jan_utc).strftime("%H:%M%z"), "20:30+0530")
        self.assertEqual(contracts.to_ist(jul_utc).strftime("%H:%M%z"), "20:30+0530")

    def test_refuses_real_time_label(self):
        with self.assertRaises(ValueError):
            contracts.make_ohlcv_series(
                symbol="AAPL", market="us", provider="yahoo", data_class="real_time",
                interval="1d", bars=[], quality={}
            )


class TestDataQualityAndProviders(unittest.TestCase):
    def test_nse_5m_deduplication_and_missing_candle_detection(self):
        # 2026-12-07 03:45 UTC = 09:15 IST (NSE open)
        base_dt = datetime(2026, 12, 7, 3, 45, tzinfo=timezone.utc)
        ts0 = int(base_dt.timestamp())
        raw = [
            {"ts": ts0, "open": 2950, "high": 2956, "low": 2948, "close": 2955, "volume": 1000},
            {"ts": ts0 + 300, "open": 2955, "high": 2963, "low": 2954, "close": 2961, "volume": 1200},
            {"ts": ts0 + 300, "open": 2955, "high": 2963, "low": 2954, "close": 2961, "volume": 1200},  # duplicate
            {"ts": ts0 + 900, "open": 2962, "high": 2970, "low": 2960, "close": 2968, "volume": 1500},  # skipped +600
            {"ts": ts0 + 1200, "open": 2968, "high": 2960, "low": 2975, "close": 2965, "volume": 100},  # invalid high < low
        ]
        now_utc = datetime.fromtimestamp(ts0 + 1000, tz=timezone.utc)
        clean, quality = data_mod.normalize_and_validate(
            raw, symbol="RELIANCE.NS", market="nse", provider="yahoo", interval="5m", now_utc=now_utc
        )
        self.assertEqual(quality["bars_raw"], 5)
        self.assertEqual(quality["bars_clean"], 3)
        self.assertEqual(quality["duplicate_count"], 1)
        self.assertEqual(quality["invalid_ohlc_count"], 1)
        self.assertEqual(quality["missing_count"], 1)
        self.assertTrue(quality["is_fresh"])
        self.assertTrue(clean[0]["timestamp_local"].endswith("+05:30"))

    def test_corporate_action_adjustment_from_offline_fixture(self):
        path = os.path.join(FIXTURES, "AAPL_1d.json")
        series = data_mod.fetch_series(
            "AAPL", market="us", interval="1d", adjusted=True, offline_path=path
        )
        self.assertEqual(series["market"], "us")
        self.assertEqual(series["timezone"], "America/New_York")
        self.assertTrue(series["adjusted"])
        self.assertEqual(len(series["corporate_actions"]["splits"]), 1)
        self.assertEqual(len(series["corporate_actions"]["dividends"]), 1)
        # First bar close 202.0 adjusted by adjclose 101.0 -> 101.0
        self.assertAlmostEqual(series["bars"][0]["close"], 101.0, places=4)

    def test_provider_fallback_to_yahoo(self):
        sample_doc = {
            "chart": {
                "result": [{
                    "timestamp": [1796481000],
                    "indicators": {"quote": [{"open": [100], "high": [102], "low": [99], "close": [101], "volume": [5000]}]},
                }],
                "error": None,
            }
        }
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop("ALPACA_API_KEY", None)
            os.environ.pop("ALPACA_SECRET_KEY", None)
            with mock.patch.object(data_mod, "_yahoo_fetch_raw", return_value=sample_doc):
                series = data_mod.fetch_series("AAPL", market="us", provider="alpaca")
        self.assertEqual(series["provider"], "yahoo")
        self.assertEqual(series["data_class"], "delayed")
        self.assertEqual(series["fallback_chain"], ["alpaca", "yahoo"])

    def test_cli_fetch_quality_and_overview_offline(self):
        with tempfile.TemporaryDirectory() as tmp:
            out_file = os.path.join(tmp, "nse_rel.json")
            rc = data_mod.main([
                "fetch", "RELIANCE", "--market", "nse", "--interval", "5m",
                "--offline", FIXTURES, "--write", "--out", out_file, "--json"
            ])
            self.assertEqual(rc, 0)
            self.assertTrue(os.path.isfile(out_file))
            with open(out_file, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved["symbol"], "RELIANCE.NS")
            self.assertEqual(saved["schema_version"], "1.0.0")

            rc_q = data_mod.main([
                "quality", "RELIANCE.NS", "--market", "nse", "--interval", "5m",
                "--offline", FIXTURES
            ])
            self.assertEqual(rc_q, 0)

            rc_ov = data_mod.main([
                "overview", "--market", "all", "--symbols", "AAPL,RELIANCE.NS",
                "--offline", FIXTURES
            ])
            self.assertEqual(rc_ov, 0)


if __name__ == "__main__":
    unittest.main()
