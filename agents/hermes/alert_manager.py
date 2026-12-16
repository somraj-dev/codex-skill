#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 3 — Persistent Event & Alert Lifecycle Manager.

Python 3.8+ standard-library only.
Manages persistent market events (`market_events.json`) and alerts
(`market_alerts.json`) with FileLock, atomic writes, corrupt-file quarantine,
deterministic deduplication, severity-aware cooldowns, and severity escalation.
"""

import json
import os
import tempfile
import uuid
from datetime import datetime, timezone

import bus
from event_detector import DEFAULT_THRESHOLDS, SEVERITY_RANK

UTC = timezone.utc

DEFAULT_COOLDOWNS = {
    "INFO": 600,
    "LOW": 300,
    "MEDIUM": 300,
    "HIGH": 120,
    "CRITICAL": 30,
}

ALERT_STATES = ("CREATED", "ACTIVE", "ACKNOWLEDGED", "RESOLVED", "SUPPRESSED", "EXPIRED", "DISMISSED")


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".p10_alt_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _safe_load_list_doc(path, list_key):
    if not os.path.isfile(path):
        return {"updated_at": _utc_iso(), list_key: []}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or not isinstance(doc.get(list_key), list):
            raise ValueError("Invalid store structure")
        return doc
    except Exception:
        corrupt = "{0}.corrupt.{1}".format(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try:
            os.replace(path, corrupt)
        except OSError:
            pass
        return {"updated_at": _utc_iso(), list_key: []}


class AlertManager(object):
    """Manages persistent market events, alert lifecycle, cooldowns, and config."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.events_path = os.path.join(base_dir, "state", "market_events.json")
        self.alerts_path = os.path.join(base_dir, "state", "market_alerts.json")
        self.config_path = os.path.join(base_dir, "state", "monitor_config.json")

    def get_config(self):
        defaults = {
            "poll_interval_seconds": 60,
            "symbols": ["^NSEI", "RELIANCE.NS", "TCS.NS", "SPY"],
            "thresholds": dict(DEFAULT_THRESHOLDS),
            "cooldowns": dict(DEFAULT_COOLDOWNS),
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
        if "cooldowns" in updates and isinstance(updates["cooldowns"], dict):
            cfg.setdefault("cooldowns", dict(DEFAULT_COOLDOWNS)).update(updates["cooldowns"])
        with bus.FileLock(self.config_path):
            _atomic_write_json(self.config_path, cfg)
        return cfg

    def _upsert_events_unlocked(self, incoming_events):
        doc = _safe_load_list_doc(self.events_path, "events")
        existing = doc["events"]
        by_dedup = {}
        for ev in existing:
            dk = ev.get("dedup_key")
            if dk and ev.get("status") in ("ACTIVE", "UPDATED", "DETECTED"):
                by_dedup[dk] = ev

        results = []
        now = _utc_iso()
        for ev in incoming_events:
            dk = ev.get("dedup_key") or "{0}:{1}".format(ev.get("event_type"), ev.get("symbol"))
            match = by_dedup.get(dk)
            if match is not None:
                # Material update on existing active event
                old_sev = match.get("severity", "MEDIUM")
                new_sev = ev.get("severity", "MEDIUM")
                match["observation_count"] = int(match.get("observation_count", 1)) + 1
                match["last_updated_at"] = now
                match["status"] = "UPDATED"
                match["evidence"] = ev.get("evidence") or match.get("evidence")
                match["description"] = ev.get("description") or match.get("description")
                match["message"] = match["description"]
                if SEVERITY_RANK.get(new_sev, 0) > SEVERITY_RANK.get(old_sev, 0):
                    match["severity"] = new_sev
                match.setdefault("history", []).append({
                    "status": "UPDATED",
                    "timestamp": now,
                    "note": "Observation #{0} (sev={1})".format(match["observation_count"], match["severity"]),
                })
                results.append((match, False))
            else:
                rec = dict(ev)
                rec.setdefault("event_id", "EVT-{0}".format(uuid.uuid4().hex[:8].upper()))
                rec.setdefault("dedup_key", dk)
                rec.setdefault("status", "ACTIVE")
                rec.setdefault("first_detected_at", now)
                rec.setdefault("last_updated_at", now)
                rec.setdefault("history", [{"status": rec["status"], "timestamp": now, "note": "Initial detection"}])
                existing.append(rec)
                by_dedup[dk] = rec
                results.append((rec, True))

        doc["events"] = existing[-300:]
        doc["updated_at"] = now
        _atomic_write_json(self.events_path, doc)
        return results

    def record_events(self, events, cooldown_seconds=None):
        """Persist deduplicated events and generate/escalate alerts respecting cooldowns."""
        if not events:
            return []
        cfg = self.get_config()
        cooldown_map = cfg.get("cooldowns") or DEFAULT_COOLDOWNS
        now_dt = datetime.now(UTC)
        now_iso = _utc_iso()

        with bus.FileLock(self.events_path):
            upserted = self._upsert_events_unlocked(events)

        added_alerts = []
        with bus.FileLock(self.alerts_path):
            adoc = _safe_load_list_doc(self.alerts_path, "alerts")
            existing = adoc["alerts"]

            # Track most recent alert per (event_type, symbol)
            recent_by_key = {}
            for old in existing[-150:]:
                k = (old.get("event_type"), old.get("symbol"))
                rec_at = old.get("recorded_at") or old.get("created_at")
                if rec_at:
                    try:
                        dt = datetime.fromisoformat(str(rec_at).replace("Z", "+00:00"))
                        recent_by_key[k] = (dt, str(old.get("severity", "INFO")).upper())
                    except Exception:
                        pass

            for ev_rec, _is_new in upserted:
                k = (ev_rec.get("event_type"), ev_rec.get("symbol"))
                sev = str(ev_rec.get("severity", "MEDIUM")).upper()
                cd_sec = float(cooldown_seconds) if cooldown_seconds is not None else float(cooldown_map.get(sev, 300))
                prev_info = recent_by_key.get(k)
                escalated = False
                if prev_info:
                    last_dt, last_sev = prev_info
                    in_cooldown = cd_sec > 0 and (now_dt - last_dt).total_seconds() < cd_sec
                    if in_cooldown:
                        if SEVERITY_RANK.get(sev, 0) > SEVERITY_RANK.get(last_sev, 0):
                            escalated = True
                        else:
                            continue

                alert = {
                    "alert_id": "ALT-{0}".format(uuid.uuid4().hex[:8].upper()),
                    "event_id": ev_rec.get("event_id"),
                    "event_type": ev_rec.get("event_type"),
                    "event_category": ev_rec.get("event_category"),
                    "title": ev_rec.get("title") or "{0}: {1}".format(ev_rec.get("symbol"), ev_rec.get("event_type")),
                    "description": ev_rec.get("description") or ev_rec.get("message"),
                    "message": ev_rec.get("description") or ev_rec.get("message"),
                    "symbol": ev_rec.get("symbol"),
                    "severity": sev,
                    "confidence_level": ev_rec.get("confidence_level", "MEDIUM"),
                    "confidence": ev_rec.get("confidence", 0.65),
                    "status": "ACTIVE",
                    "escalated": escalated,
                    "notification_count": 1,
                    "cooldown_seconds": int(cd_sec),
                    "provider": ev_rec.get("provider"),
                    "freshness": ev_rec.get("freshness") or ev_rec.get("data_status"),
                    "dataset_identity": ev_rec.get("dataset_identity"),
                    "evidence": ev_rec.get("evidence"),
                    "created_at": now_iso,
                    "recorded_at": now_iso,
                    "last_notified_at": now_iso,
                    "acknowledged_at": None,
                    "resolved_at": None,
                    "dismissed_reason": None,
                }
                existing.append(alert)
                added_alerts.append(alert)
                recent_by_key[k] = (now_dt, sev)

            adoc["alerts"] = existing[-300:]
            adoc["updated_at"] = now_iso
            _atomic_write_json(self.alerts_path, adoc)

        return added_alerts

    def list_events(self, symbol=None, severity=None, status=None, since=None, until=None, limit=50):
        with bus.FileLock(self.events_path):
            doc = _safe_load_list_doc(self.events_path, "events")
        items = list(doc.get("events") or [])
        if symbol:
            sym_u = str(symbol).strip().upper()
            items = [e for e in items if str(e.get("symbol", "")).upper() == sym_u]
        if severity:
            sev_u = str(severity).strip().upper()
            items = [e for e in items if str(e.get("severity", "")).upper() == sev_u]
        if status:
            st_u = str(status).strip().upper()
            items = [e for e in items if str(e.get("status", "")).upper() == st_u]
        if since:
            items = [e for e in items if str(e.get("detected_at") or "") >= str(since)]
        if until:
            items = [e for e in items if str(e.get("detected_at") or "") <= str(until)]
        return list(reversed(items[-max(1, int(limit)):]))

    def get_event(self, event_id):
        for ev in self.list_events(limit=300):
            if ev.get("event_id") == event_id:
                return ev
        return None

    def resolve_event(self, event_id, reason="Condition cleared"):
        with bus.FileLock(self.events_path):
            doc = _safe_load_list_doc(self.events_path, "events")
            found = None
            now = _utc_iso()
            for ev in doc["events"]:
                if ev.get("event_id") == event_id:
                    ev["status"] = "RESOLVED"
                    ev["resolved_at"] = now
                    ev["last_updated_at"] = now
                    ev["resolution_reason"] = reason
                    ev.setdefault("history", []).append({"status": "RESOLVED", "timestamp": now, "note": reason})
                    found = ev
                    break
            if not found:
                return {"ok": False, "error": "Event not found: {0}".format(event_id)}
            _atomic_write_json(self.events_path, doc)
            return {"ok": True, "event": found}

    def acknowledge_alert(self, alert_id):
        return self._set_alert_status(alert_id, "ACKNOWLEDGED")

    def resolve_alert(self, alert_id, reason="Resolved"):
        return self._set_alert_status(alert_id, "RESOLVED", reason=reason)

    def dismiss_alert(self, alert_id, reason="Dismissed by user"):
        return self._set_alert_status(alert_id, "DISMISSED", reason=reason)

    def _set_alert_status(self, alert_id, new_status, reason=None):
        with bus.FileLock(self.alerts_path):
            doc = _safe_load_list_doc(self.alerts_path, "alerts")
            found = None
            now = _utc_iso()
            for a in doc["alerts"]:
                if a.get("alert_id") == alert_id:
                    a["status"] = new_status
                    a["updated_at"] = now
                    if new_status == "ACKNOWLEDGED":
                        a["acknowledged_at"] = now
                    elif new_status == "RESOLVED":
                        a["resolved_at"] = now
                    elif new_status == "DISMISSED":
                        a["dismissed_reason"] = reason or "Dismissed"
                    found = a
                    break
            if not found:
                return {"ok": False, "error": "Alert not found: {0}".format(alert_id)}
            _atomic_write_json(self.alerts_path, doc)
            return {"ok": True, "alert": found}

    def list_alerts(self, limit=20, severity=None, status=None, symbol=None, since=None, until=None):
        with bus.FileLock(self.alerts_path):
            doc = _safe_load_list_doc(self.alerts_path, "alerts")
        items = list(doc.get("alerts") or [])
        if severity:
            sev_u = str(severity).strip().upper()
            items = [a for a in items if str(a.get("severity", "")).upper() == sev_u]
        if status:
            st_u = str(status).strip().upper()
            items = [a for a in items if str(a.get("status", "")).upper() == st_u]
        if symbol:
            sym_u = str(symbol).strip().upper()
            items = [a for a in items if str(a.get("symbol", "")).upper() == sym_u]
        if since:
            items = [a for a in items if str(a.get("created_at") or a.get("recorded_at") or "") >= str(since)]
        if until:
            items = [a for a in items if str(a.get("created_at") or a.get("recorded_at") or "") <= str(until)]
        return list(reversed(items[-max(1, int(limit)):]))
