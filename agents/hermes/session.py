#!/usr/bin/env python3
"""Persistent session state, command history, recovery & health checks for Marcus CLI.

Python 3.8+ standard-library only. Stores session files under trader/state/sessions/
using FileLock and atomic write-then-replace. Never modifies trading engines or
permissions.yaml.
"""

import json
import os
import shutil
import sys
import tempfile
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import integrations  # noqa: E402

UTC = timezone.utc
VALID_MODES = ("RESEARCH", "PAPER")
VALID_TASK_STATES = ("completed", "failed", "interrupted", "unknown", "running", "pending", "cancelled")


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def sessions_dir(base_dir="trader"):
    return os.path.join(base_dir, "state", "sessions")


def _latest_pointer_path(base_dir="trader"):
    return os.path.join(sessions_dir(base_dir), "latest.json")


def _session_file_path(session_id, base_dir="trader"):
    safe_id = "".join(c for c in str(session_id) if c.isalnum() or c in ("-", "_"))
    return os.path.join(sessions_dir(base_dir), "{0}.json".format(safe_id))


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".marcus_tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _safe_read_json(path):
    """Read JSON safely, quarantining corrupted files instead of crashing."""
    if not path or not os.path.isfile(path):
        return None, None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict):
            raise ValueError("Expected JSON object")
        return data, None
    except Exception as exc:
        corrupt_path = "{0}.corrupt.{1}".format(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try:
            os.replace(path, corrupt_path)
        except OSError:
            pass
        return None, "Recovered from corrupted session file ({0}): {1}".format(os.path.basename(path), exc)


def generate_session_id():
    return "MS-{0}".format(uuid.uuid4().hex[:8].upper())


def new_session(base_dir="trader", mode="RESEARCH"):
    mode_up = str(mode or "RESEARCH").upper()
    if mode_up not in VALID_MODES:
        mode_up = "RESEARCH"
    now = _utc_iso()
    sid = generate_session_id()
    doc = {
        "session_id": sid,
        "created_at": now,
        "last_active_at": now,
        "status": "active",
        "mode": mode_up,
        "history": [],
        "objectives": [],
        "tasks": [],
        "recovery_note": None,
    }
    save_session(doc, base_dir=base_dir)
    return doc


def save_session(doc, base_dir="trader"):
    doc["last_active_at"] = _utc_iso()
    s_path = _session_file_path(doc["session_id"], base_dir=base_dir)
    l_path = _latest_pointer_path(base_dir=base_dir)
    os.makedirs(sessions_dir(base_dir), exist_ok=True)
    with bus.FileLock(s_path):
        _atomic_write_json(s_path, doc)
    with bus.FileLock(l_path):
        _atomic_write_json(l_path, {"session_id": doc["session_id"], "updated_at": doc["last_active_at"]})
    return doc


def load_or_create_session(base_dir="trader", resume=False, force_new=False, session_id=None, default_mode="RESEARCH"):
    """Load an existing session (with interrupted-operation recovery) or create a fresh one."""
    if force_new:
        return new_session(base_dir=base_dir, mode=default_mode), []

    warnings = []
    target_id = session_id
    if not target_id and resume:
        ptr, err = _safe_read_json(_latest_pointer_path(base_dir=base_dir))
        if err:
            warnings.append(err)
        elif ptr and ptr.get("session_id"):
            target_id = ptr["session_id"]

    if target_id:
        s_path = _session_file_path(target_id, base_dir=base_dir)
        doc, err = _safe_read_json(s_path)
        if err:
            warnings.append(err)
        elif doc:
            was_active = doc.get("status") == "active"
            interrupted_count = 0
            for t in doc.get("tasks") or []:
                if t.get("status") in ("running", "pending"):
                    t["status"] = "interrupted"
                    t["updated_at"] = _utc_iso()
                    interrupted_count += 1
            if was_active or interrupted_count > 0:
                doc["recovery_note"] = (
                    "Restored previously active session (marked {0} in-flight task(s) as interrupted).".format(
                        interrupted_count
                    )
                )
                warnings.append(doc["recovery_note"])
            else:
                doc["recovery_note"] = None
            doc["status"] = "active"
            save_session(doc, base_dir=base_dir)
            return doc, warnings

    if resume and session_id:
        warnings.append("Session {0} not found; started a new session.".format(session_id))
    return new_session(base_dir=base_dir, mode=default_mode), warnings


def record_history(doc, raw_input, route_type="command", status="ok", base_dir="trader"):
    doc.setdefault("history", []).append({
        "timestamp": _utc_iso(),
        "input": str(raw_input),
        "route_type": str(route_type),
        "status": str(status),
    })
    if len(doc["history"]) > 500:
        doc["history"] = doc["history"][-500:]
    return save_session(doc, base_dir=base_dir)


def record_objective(doc, objective, intent, status="completed", base_dir="trader"):
    doc.setdefault("objectives", []).append({
        "timestamp": _utc_iso(),
        "objective": str(objective),
        "intent": str(intent),
        "status": str(status),
    })
    if len(doc["objectives"]) > 200:
        doc["objectives"] = doc["objectives"][-200:]
    return save_session(doc, base_dir=base_dir)


def record_task(doc, task_id, label, status="completed", base_dir="trader"):
    norm_status = str(status).lower()
    if norm_status not in VALID_TASK_STATES:
        norm_status = "unknown"
    now = _utc_iso()
    for t in doc.setdefault("tasks", []):
        if t.get("task_id") == task_id:
            t["status"] = norm_status
            t["updated_at"] = now
            return save_session(doc, base_dir=base_dir)
    doc["tasks"].append({
        "task_id": str(task_id),
        "label": str(label),
        "status": norm_status,
        "created_at": now,
        "updated_at": now,
    })
    return save_session(doc, base_dir=base_dir)


def set_mode(doc, mode, base_dir="trader"):
    m = str(mode or "").strip().upper()
    if m not in VALID_MODES:
        raise ValueError("Unsupported mode '{0}'. Allowed modes: RESEARCH, PAPER (LIVE is locked).".format(mode))
    doc["mode"] = m
    return save_session(doc, base_dir=base_dir)


def close_session(doc, status="closed", base_dir="trader"):
    doc["status"] = "interrupted" if status == "interrupted" else "closed"
    return save_session(doc, base_dir=base_dir)


def probe_system_health(base_dir="trader", permissions_path="agents/hermes/permissions.yaml"):
    """Verify actual subsystem availability without fabricating statuses."""
    h_probe = integrations.probe_hermes_status(repo_root=ROOT, timeout=5)
    hermes_bin = h_probe.get("executable")
    hermes_status = h_probe.get("state", "UNAVAILABLE")

    c_probe = integrations.probe_codex_status(repo_root=ROOT, timeout=5)
    codex_bin = c_probe.get("executable")
    codex_status = c_probe.get("state", "UNAVAILABLE")

    risk_script = os.path.isfile(os.path.join(ROOT, "trader-risk", "check.py"))
    policy_ok = False
    policy_state = "missing"
    perms = {}
    try:
        if permissions_path and os.path.isfile(permissions_path):
            with open(permissions_path, "r", encoding="utf-8") as fh:
                raw_text = fh.read()
            has_keys = all(
                k in raw_text
                for k in (
                    "live_trading:",
                    "autonomous_order_execution:",
                    "modify_risk_limits:",
                    "require_explicit_user_yes:",
                    "require_sha256_risk_pass:",
                )
            )
            if not has_keys:
                policy_state = "malformed"
            else:
                perms = bus.load_permissions(permissions_path)
                policy_ok = bool(
                    not perms.get("live_trading")
                    and not perms.get("autonomous_order_execution")
                    and not perms.get("modify_risk_limits")
                    and perms.get("require_explicit_user_yes")
                    and perms.get("require_sha256_risk_pass")
                )
                policy_state = "safe" if policy_ok else "unsafe"
    except Exception:
        policy_ok = False
        policy_state = "malformed"

    if not risk_script:
        risk_status = "UNAVAILABLE"
    elif policy_state == "safe":
        risk_status = "ACTIVE (SAFE)"
    elif policy_state == "unsafe":
        risk_status = "POLICY WARNING (UNSAFE PERMISSIONS)"
    elif policy_state == "missing":
        risk_status = "ACTIVE (POLICY MISSING - FAIL CLOSED)"
    else:
        risk_status = "ACTIVE (POLICY MALFORMED - FAIL CLOSED)"

    live_flag = bool(perms.get("live_trading", False))
    auto_exec = bool(perms.get("autonomous_order_execution", False))
    if policy_state == "safe":
        exec_status = "PAPER ONLY (LIVE LOCKED)"
    elif policy_state == "unsafe":
        exec_status = "BLOCKED (UNSAFE POLICY - FAIL CLOSED)"
    else:
        exec_status = "LOCKED (POLICY {0} - FAIL CLOSED)".format(policy_state.upper())

    return {
        "hermes": hermes_status,
        "hermes_binary": hermes_bin,
        "codex": codex_status,
        "codex_binary": codex_bin,
        "risk_engine": risk_status,
        "execution": exec_status,
        "policy_safe": policy_ok,
        "live_trading": live_flag,
        "autonomous_order_execution": auto_exec,
        "base_dir": base_dir,
    }
