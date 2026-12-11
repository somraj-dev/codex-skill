#!/usr/bin/env python3
"""Controlled Market Monitor (Polling / Delayed-Data Aware) for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Never claims real-time streaming when the provider only supports polling or
delayed data. Never places trades.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone

import market_data
from alert_manager import AlertManager
from event_detector import detect_bar_events, detect_cross_asset_events

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class MarketMonitor(object):
    """Controlled market-monitoring framework with explicit freshness & mode."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.state_path = os.path.join(base_dir, "state", "monitor_state.json")
        self.alerts = AlertManager(base_dir=base_dir)
        self._stop_event = threading.Event()
        self._thread = None

    def _save_state(self, state):
        os.makedirs(os.path.dirname(self.state_path), exist_ok=True)
        with open(self.state_path, "w", encoding="utf-8") as fh:
            json.dump(state, fh, indent=2)

    def status(self):
        cfg = self.alerts.get_config()
        st = {
            "running": bool(self._thread and self._thread.is_alive()),
            "mode": "POLLING_DELAYED",
            "poll_interval_seconds": cfg.get("poll_interval_seconds", 60),
            "provider": "yahoo_finance / nse_mcp_internal_adapter",
            "freshness": "DELAYED",
            "trading_enabled": False,
            "last_run_at": None,
            "last_events_count": 0,
        }
        if os.path.isfile(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as fh:
                    disk = json.load(fh)
                if isinstance(disk, dict):
                    st.update(disk)
                    st["running"] = bool(self._thread and self._thread.is_alive()) or bool(disk.get("running", False))
            except Exception:
                pass
        return st

    def run_once(self, symbols=None, offline_bars_map=None):
        cfg = self.alerts.get_config()
        syms = list(symbols or cfg.get("symbols") or [])
        thresholds = cfg.get("thresholds") or {}
        bars_map = {}
        all_events = []
        provider_used = "offline_fixture" if offline_bars_map else "yahoo_finance"
        freshness = "HISTORICAL" if offline_bars_map else "DELAYED"

        if offline_bars_map:
            for s, bars in offline_bars_map.items():
                bars_map[s] = bars
                all_events.extend(detect_bar_events(s, bars, thresholds=thresholds, provider="offline_fixture", data_status="HISTORICAL"))
        else:
            reg = market_data.ProviderRegistry(base_dir=self.base_dir)
            for s in syms:
                res = reg.get_ohlcv(s, timeframe="1d", range_str="3mo")
                if res.get("ok") and res.get("bars"):
                    bars_map[s] = res["bars"]
                    all_events.extend(detect_bar_events(s, res["bars"], thresholds=thresholds, provider=res.get("provider", "yahoo_finance"), data_status=res.get("data_status", "DELAYED")))

        all_events.extend(detect_cross_asset_events(bars_map, thresholds=thresholds, provider=provider_used, data_status=freshness))
        recorded = self.alerts.record_events(all_events)
        st = {
            "running": bool(self._thread and self._thread.is_alive()),
            "mode": "POLLING_DELAYED",
            "poll_interval_seconds": cfg.get("poll_interval_seconds", 60),
            "provider": provider_used,
            "freshness": freshness,
            "trading_enabled": False,
            "last_run_at": _utc_iso(),
            "last_events_count": len(recorded),
            "symbols_checked": list(bars_map.keys()),
        }
        self._save_state(st)
        return {"ok": True, "status": st, "events": recorded}

    def start(self, run_background=False):
        cfg = self.alerts.get_config()
        st = self.status()
        st["running"] = True
        st["started_at"] = _utc_iso()
        self._save_state(st)
        if run_background and not (self._thread and self._thread.is_alive()):
            self._stop_event.clear()
            interval = max(10, int(cfg.get("poll_interval_seconds", 60)))

            def _loop():
                while not self._stop_event.is_set():
                    try:
                        self.run_once()
                    except Exception:
                        pass
                    self._stop_event.wait(interval)

            self._thread = threading.Thread(target=_loop, daemon=True)
            self._thread.start()
        return self.status()

    def stop(self):
        self._stop_event.set()
        st = self.status()
        st["running"] = False
        st["stopped_at"] = _utc_iso()
        self._save_state(st)
        return st
