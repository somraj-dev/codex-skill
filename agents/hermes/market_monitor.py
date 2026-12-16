#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 3 — Controlled Market Monitor Lifecycle.

Python 3.8+ standard-library only.
Consumes Stage 2 validated MarketDataResponse objects, prevents overlapping
evaluation runs, supports target registration, pause/resume, Stage 1
cancellation, and restart recovery. Never places trades.
"""

import json
import os
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone

import market_data
from alert_manager import AlertManager
from event_detector import (
    detect_cross_asset_events,
    evaluate_market_data_response,
)
from market_data_validation import (
    build_market_data_request,
    build_market_data_response,
    evaluate_data_freshness,
    validate_ohlcv_dataset,
)

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class MarketMonitor(object):
    """Controlled market-monitoring framework with explicit freshness & mode."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.state_path = os.path.join(base_dir, "state", "monitor_state.json")
        self.history_path = os.path.join(base_dir, "state", "monitor_history.json")
        self.instance_id = "MON-{0}-{1}".format(os.getpid(), uuid.uuid4().hex[:8])
        self.alerts = AlertManager(base_dir=base_dir)
        self._stop_event = threading.Event()
        self._eval_lock = threading.Lock()
        self._thread = None

    def _atomic_write_json(self, path, payload):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "{0}.{1}.tmp".format(path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)

    def _save_state(self, state):
        self._atomic_write_json(self.state_path, state)

    def _append_history(self, entry):
        items = self.history(limit=500)
        items.insert(0, entry)
        self._atomic_write_json(self.history_path, {"entries": items[:200]})

    def history(self, limit=50):
        if not os.path.isfile(self.history_path):
            return []
        try:
            with open(self.history_path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            entries = data.get("entries") if isinstance(data, dict) else (data if isinstance(data, list) else [])
            if not isinstance(entries, list):
                return []
            return entries[:max(1, int(limit))]
        except Exception:
            return []

    def add_target(self, symbol):
        sym = market_data.normalize_market_symbol(symbol)
        if not sym or len(sym) > 24:
            return {"ok": False, "error": "Invalid symbol: {0!r}".format(symbol)}
        cfg = self.alerts.get_config()
        syms = list(cfg.get("symbols") or [])
        if sym in syms:
            return {"ok": True, "added": False, "symbol": sym, "symbols": syms}
        syms.append(sym)
        self.alerts.update_config({"symbols": syms})
        return {"ok": True, "added": True, "symbol": sym, "symbols": syms}

    def remove_target(self, symbol):
        sym = market_data.normalize_market_symbol(symbol)
        cfg = self.alerts.get_config()
        syms = list(cfg.get("symbols") or [])
        new_syms = [s for s in syms if s != sym and s != str(symbol).strip().upper()]
        removed = len(new_syms) != len(syms)
        if removed:
            self.alerts.update_config({"symbols": new_syms})
        return {"ok": True, "removed": removed, "symbol": sym, "symbols": new_syms}

    def status(self):
        cfg = self.alerts.get_config()
        targets = list(cfg.get("symbols") or [])
        thread_alive = bool(self._thread and self._thread.is_alive())
        st = {
            "monitor_instance_id": self.instance_id,
            "running": thread_alive,
            "process_active": thread_alive,
            "configured": bool(targets),
            "paused": False,
            "mode": "POLLING_DELAYED",
            "poll_interval_seconds": cfg.get("poll_interval_seconds", 60),
            "targets": targets,
            "provider": "yahoo_finance / nse_mcp_internal_adapter",
            "freshness": "DELAYED",
            "trading_enabled": False,
            "started_at": None,
            "stopped_at": None,
            "heartbeat_at": None,
            "last_run_at": None,
            "last_attempted_eval_at": None,
            "last_successful_eval_at": None,
            "last_successful_data_at": None,
            "eval_duration_ms": 0,
            "next_scheduled_eval_at": None,
            "last_events_count": 0,
            "provider_failures": 0,
            "errors": [],
            "error_history": [],
            "evaluation_executed": False,
            "data_fetched": False,
            "evaluation_completed": False,
        }
        if os.path.isfile(self.state_path):
            try:
                with open(self.state_path, "r", encoding="utf-8") as fh:
                    disk = json.load(fh)
                if isinstance(disk, dict):
                    st.update(disk)
                    st["targets"] = targets
                    st["configured"] = bool(targets)
                    st["process_active"] = thread_alive
                    # Only report running if thread is alive or explicitly started without stop
                    st["running"] = thread_alive or bool(disk.get("running", False) and not disk.get("stopped_at"))
            except Exception:
                pass
        st["evaluation_executed"] = bool(st.get("last_attempted_eval_at") or st.get("last_run_at"))
        st["data_fetched"] = bool(st.get("last_successful_data_at"))
        st["evaluation_completed"] = bool(st.get("last_successful_eval_at"))
        return st

    def pause(self):
        st = self.status()
        st["paused"] = True
        st["paused_at"] = _utc_iso()
        self._save_state(st)
        return st

    def resume(self):
        st = self.status()
        st["paused"] = False
        st["resumed_at"] = _utc_iso()
        self._save_state(st)
        return st

    def run_once(self, symbols=None, offline_bars_map=None, task_id=None):
        st_cur = self.status()
        if st_cur.get("paused"):
            return {"ok": False, "status": st_cur, "skipped": True, "reason": "Monitor is paused", "events": []}

        if task_id:
            from task_lifecycle import PersistentTaskRegistry
            if PersistentTaskRegistry(base_dir=self.base_dir).is_cancel_requested(task_id):
                return {"ok": False, "status": st_cur, "cancelled": True, "reason": "Task cancelled", "events": []}

        if not self._eval_lock.acquire(blocking=False):
            return {"ok": False, "status": st_cur, "skipped": True, "reason": "Overlapping monitor evaluation prevented", "events": []}

        try:
            t0 = time.time()
            attempted_at = _utc_iso()
            cfg = self.alerts.get_config()
            syms = list(symbols or cfg.get("symbols") or [])
            interval_sec = max(10, int(cfg.get("poll_interval_seconds", 60)))
            thresholds = cfg.get("thresholds") or {}
            bars_map = {}
            all_events = []
            provider_failures = int(st_cur.get("provider_failures", 0))
            errors = []
            error_history = list(st_cur.get("error_history") or [])
            last_data_at = st_cur.get("last_successful_data_at")
            provider_used = "offline_fixture" if offline_bars_map else "yahoo_finance"
            freshness = "HISTORICAL" if offline_bars_map else "DELAYED"

            if offline_bars_map:
                for raw_s, bars in offline_bars_map.items():
                    s = market_data.normalize_market_symbol(raw_s)
                    req = build_market_data_request(s)
                    val_res = validate_ohlcv_dataset(bars, s, interval="1d")
                    fresh_res = evaluate_data_freshness(
                        (val_res["clean_bars"][-1].get("timestamp_utc") if val_res["clean_bars"] else None),
                        "nse" if s.endswith(".NS") or s.startswith("^NSE") else "us",
                        data_status="HISTORICAL",
                    )
                    md_resp = build_market_data_response(
                        req, val_res["clean_bars"], "offline_fixture", "offline_fixture", "HISTORICAL",
                        val_res, fresh_res, selection_reason="Offline fixture provided",
                    )
                    if md_resp.get("ok") and md_resp.get("bars"):
                        bars_map[s] = md_resp["bars"]
                        last_data_at = _utc_iso()
                    all_events.extend(evaluate_market_data_response(md_resp, thresholds=thresholds))
            else:
                reg = market_data.ProviderRegistry(base_dir=self.base_dir)
                for raw_s in syms:
                    s = market_data.normalize_market_symbol(raw_s)
                    md_resp = reg.fetch_market_data(build_market_data_request(s, timeframe="1d", range_str="3mo"))
                    if md_resp.get("provider") not in ("NONE", None):
                        provider_used = md_resp["provider"]
                    if md_resp.get("freshness_status"):
                        freshness = md_resp["freshness_status"]
                    if md_resp.get("ok") and md_resp.get("bars"):
                        bars_map[s] = md_resp["bars"]
                        last_data_at = _utc_iso()
                    elif md_resp.get("data_status") == "DISCONNECTED":
                        provider_failures += 1
                        if md_resp.get("error"):
                            errors.append(md_resp["error"])
                            error_history.append({"at": _utc_iso(), "symbol": s, "error": md_resp["error"]})
                    all_events.extend(evaluate_market_data_response(md_resp, thresholds=thresholds))

            all_events.extend(detect_cross_asset_events(bars_map, thresholds=thresholds, provider=provider_used, data_status=freshness))
            recorded = self.alerts.record_events(all_events)
            now = _utc_iso()
            duration_ms = int((time.time() - t0) * 1000)
            next_eval_at = (datetime.now(UTC) + timedelta(seconds=interval_sec)).strftime("%Y-%m-%dT%H:%M:%SZ")
            eval_ok = bool(bars_map) or not syms
            st = {
                "monitor_instance_id": st_cur.get("monitor_instance_id") or self.instance_id,
                "running": bool(self._thread and self._thread.is_alive()),
                "process_active": bool(self._thread and self._thread.is_alive()),
                "configured": bool(syms),
                "paused": False,
                "mode": "POLLING_DELAYED",
                "poll_interval_seconds": interval_sec,
                "targets": syms,
                "provider": provider_used,
                "freshness": freshness,
                "trading_enabled": False,
                "started_at": st_cur.get("started_at"),
                "stopped_at": st_cur.get("stopped_at"),
                "heartbeat_at": now,
                "last_run_at": now,
                "last_attempted_eval_at": attempted_at,
                "last_successful_eval_at": now if eval_ok else st_cur.get("last_successful_eval_at"),
                "last_successful_data_at": last_data_at,
                "eval_duration_ms": duration_ms,
                "next_scheduled_eval_at": next_eval_at,
                "last_events_count": len(recorded),
                "provider_failures": provider_failures,
                "errors": errors[-10:],
                "error_history": error_history[-25:],
                "symbols_checked": list(bars_map.keys()),
                "evaluation_executed": True,
                "data_fetched": bool(last_data_at),
                "evaluation_completed": eval_ok,
            }
            self._save_state(st)
            self._append_history({
                "timestamp": now,
                "monitor_instance_id": st["monitor_instance_id"],
                "event": "EVALUATION_CYCLE",
                "ok": eval_ok,
                "provider": provider_used,
                "freshness": freshness,
                "targets_count": len(syms),
                "symbols_checked": list(bars_map.keys()),
                "events_recorded": len(recorded),
                "duration_ms": duration_ms,
                "errors": errors[-5:],
            })
            return {"ok": True, "status": st, "events": recorded}
        finally:
            self._eval_lock.release()

    def start(self, run_background=False):
        cfg = self.alerts.get_config()
        st = self.status()
        now = _utc_iso()
        st["monitor_instance_id"] = self.instance_id
        st["running"] = True
        st["paused"] = False
        st["started_at"] = now
        st["stopped_at"] = None
        st["heartbeat_at"] = now
        self._save_state(st)
        self._append_history({
            "timestamp": now,
            "monitor_instance_id": self.instance_id,
            "event": "START",
            "run_background": bool(run_background),
        })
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
        now = _utc_iso()
        st["running"] = False
        st["process_active"] = False
        st["stopped_at"] = now
        self._save_state(st)
        self._append_history({
            "timestamp": now,
            "monitor_instance_id": st.get("monitor_instance_id") or self.instance_id,
            "event": "STOP",
        })
        return st

    def recover(self):
        """Recover monitor state safely after an interrupted process."""
        st = self.status()
        now = _utc_iso()
        interrupted = bool(st.get("running") and not st.get("process_active"))
        if interrupted:
            st["running"] = False
            st["stopped_at"] = now
            st["recovered_at"] = now
            self._save_state(st)
            self._append_history({
                "timestamp": now,
                "monitor_instance_id": st.get("monitor_instance_id") or self.instance_id,
                "event": "RECOVERED_FROM_INTERRUPTION",
            })
        return {"ok": True, "interrupted": interrupted, "status": st}
