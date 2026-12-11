#!/usr/bin/env python3
"""Persistent Alert Manager & Threshold Configuration for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
"""

import json
import os
import uuid
from datetime import datetime, timezone

import bus
from event_detector import DEFAULT_THRESHOLDS

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class AlertManager(object):
    """Manages market-intelligence alert configuration and alert history."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.alerts_path = os.path.join(base_dir, "state", "market_alerts.json")
        self.config_path = os.path.join(base_dir, "state", "monitor_config.json")

    def get_config(self):
        defaults = {
            "poll_interval_seconds": 60,
            "symbols": ["^NSEI", "RELIANCE.NS", "TCS.NS", "SPY"],
            "thresholds": dict(DEFAULT_THRESHOLDS),
        }
        if not os.path.isfile(self.config_path):
            return defaults
        try:
            with open(self.config_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict):
                defaults.update(doc)
        except Exception:
            pass
        return defaults

    def update_config(self, updates):
        cfg = self.get_config()
        if "poll_interval_seconds" in updates:
            cfg["poll_interval_seconds"] = max(10, int(updates["poll_interval_seconds"]))
        if "symbols" in updates and isinstance(updates["symbols"], list):
            cfg["symbols"] = [str(s).strip().upper() for s in updates["symbols"] if str(s).strip()]
        if "thresholds" in updates and isinstance(updates["thresholds"], dict):
            cfg["thresholds"].update(updates["thresholds"])
        os.makedirs(os.path.dirname(self.config_path), exist_ok=True)
        with bus.FileLock(self.config_path):
            with open(self.config_path, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, indent=2)
        return cfg

    def record_events(self, events):
        if not events:
            return []
        os.makedirs(os.path.dirname(self.alerts_path), exist_ok=True)
        added = []
        with bus.FileLock(self.alerts_path):
            existing = []
            if os.path.isfile(self.alerts_path):
                try:
                    with open(self.alerts_path, "r", encoding="utf-8") as fh:
                        doc = json.load(fh)
                    if isinstance(doc, dict) and isinstance(doc.get("alerts"), list):
                        existing = doc["alerts"]
                except Exception:
                    existing = []
            for ev in events:
                item = dict(ev)
                item.setdefault("alert_id", "ALT-{0}".format(uuid.uuid4().hex[:8].upper()))
                item.setdefault("recorded_at", _utc_iso())
                existing.append(item)
                added.append(item)
            existing = existing[-200:]
            with open(self.alerts_path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": _utc_iso(), "alerts": existing}, fh, indent=2)
        return added

    def list_alerts(self, limit=20, severity=None):
        if not os.path.isfile(self.alerts_path):
            return []
        try:
            with open(self.alerts_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            items = doc.get("alerts") or []
        except Exception:
            return []
        if severity:
            sev_u = str(severity).upper()
            items = [a for a in items if str(a.get("severity", "")).upper() == sev_u]
        return list(reversed(items[-max(1, int(limit)):]))
