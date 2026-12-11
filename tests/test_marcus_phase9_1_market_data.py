import os
import sys
import tempfile
import unittest
from unittest import mock

from _load import ROOT

HERMES_DIR = os.path.join(ROOT, "agents", "hermes")
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import market_data  # noqa: E402


class TestPhase91MarketData(unittest.TestCase):
    def test_provider_interface_and_provenance_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp, quote_ttl_seconds=60)
            fake_q = {
                "ok": True, "provider": "yahoo_finance", "symbol": "RELIANCE.NS",
                "instrument": "RELIANCE.NS", "instrument_type": "EQUITY", "exchange": "NSI",
                "market": "nse", "currency": "INR", "price": 1278.8, "prev_close": 1270.0,
                "change": 8.8, "change_pct": 0.69, "timestamp": "2026-12-10T10:09:35Z",
                "retrieved_at": "2026-12-11T03:00:00Z", "data_status": "DELAYED",
                "delay_seconds": 900, "freshness_seconds": 100.0,
                "market_open": False, "market_session_state": "NSE_CLOSED", "validation_status": "VALID",
            }
            with mock.patch.object(reg.providers["yahoo_finance"], "get_quote", return_value=fake_q):
                q = reg.get_quote("RELIANCE")
            for field in ("provider", "symbol", "instrument_type", "exchange", "timestamp", "retrieved_at", "data_status", "freshness_seconds", "market_open", "validation_status"):
                self.assertIn(field, q)
            self.assertEqual(q["data_status"], "DELAYED")

            # Cached must never be labeled LIVE
            q_c = reg.get_quote("RELIANCE", allow_cache=True)
            self.assertEqual(q_c["data_status"], "CACHED")

    def test_invalid_symbol_and_disconnection_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = market_data.ProviderRegistry(base_dir=tmp)
            with mock.patch.object(reg.providers["yahoo_finance"], "get_quote", side_effect=RuntimeError("HTTP 404 Not Found")):
                q = reg.get_quote("ZZZFAKE_INVALID_999")
            self.assertFalse(q["ok"])
            self.assertEqual(q["data_status"], "INVALID")
            self.assertEqual(q["validation_status"], "INVALID")


if __name__ == "__main__":
    unittest.main()
