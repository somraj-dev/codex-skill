import os
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from _load import load

data_mod = load("trader-data", "data")


class TestDataCache(unittest.TestCase):
    def test_ttl_cache_hit_and_expiry(self):
        sample_doc = {
            "chart": {
                "result": [{
                    "timestamp": [1796481000, 1796567400],
                    "indicators": {"quote": [{"open": [100, 101], "high": [102, 103], "low": [99, 100], "close": [101, 102], "volume": [5000, 6000]}]},
                }],
                "error": None,
            }
        }
        t0 = datetime(2026, 12, 9, 10, 0, 0, tzinfo=timezone.utc)
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.object(data_mod, "_yahoo_fetch_raw", return_value=sample_doc) as mocked:
                # 1. Cache miss -> fetches once
                s1 = data_mod.fetch_series(
                    "RELIANCE", market="nse", interval="1d", range_str="5d",
                    now_utc=t0, use_cache=True, cache_dir=tmp, cache_ttl_seconds=60,
                )
                self.assertEqual(mocked.call_count, 1)
                self.assertFalse(s1["quality"]["cache_hit"])

                # 2. Cache hit at t0 + 30s -> 0 additional fetches
                s2 = data_mod.fetch_series(
                    "RELIANCE.NS", market="nse", interval="1d", range_str="5d",
                    now_utc=t0 + timedelta(seconds=30), use_cache=True, cache_dir=tmp, cache_ttl_seconds=60,
                )
                self.assertEqual(mocked.call_count, 1)
                self.assertTrue(s2["quality"]["cache_hit"])

                # 3. Cache expired at t0 + 90s -> fetches again
                s3 = data_mod.fetch_series(
                    "RELIANCE.NS", market="nse", interval="1d", range_str="5d",
                    now_utc=t0 + timedelta(seconds=90), use_cache=True, cache_dir=tmp, cache_ttl_seconds=60,
                )
                self.assertEqual(mocked.call_count, 2)
                self.assertFalse(s3["quality"]["cache_hit"])


if __name__ == "__main__":
    unittest.main()
