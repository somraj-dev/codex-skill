#!/usr/bin/env python3
"""MARCUS Phase 10 Stage 1 — Unified Task Lifecycle, Persistence, Retries & Checkpoints.

Python 3.8+ standard-library only.
Provides:
- Unified task model with explicit lifecycle transitions:
  CREATED -> QUEUED -> RUNNING <-> CHECKPOINTED -> COMPLETED / PARTIALLY_COMPLETED / FAILED / CANCELLED
- Atomic, FileLock-protected persistent task registry with idempotency & corruption recovery
- Bounded exponential-backoff retry policy distinguishing transient vs permanent errors
- Cooperative cancellation surviving restarts
- SHA-256 integrity-checked checkpoints & safe interruption recovery
"""

import hashlib
import json
import os
import tempfile
import time
import uuid
from datetime import datetime, timezone

import bus
import memory as p2_memory

UTC = timezone.utc
CHECKPOINT_SCHEMA_VERSION = "10.1.0"
TASK_SCHEMA_VERSION = "10.1.0"

TASK_STATES = (
    "CREATED",
    "QUEUED",
    "RUNNING",
    "CHECKPOINTED",
    "COMPLETED",
    "PARTIALLY_COMPLETED",
    "FAILED",
    "CANCELLED",
)

TERMINAL_STATES = ("COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED")

VALID_TRANSITIONS = {
    "CREATED": ("QUEUED", "RUNNING", "CANCELLED", "FAILED"),
    "QUEUED": ("RUNNING", "CANCELLED", "FAILED"),
    "RUNNING": ("CHECKPOINTED", "COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"),
    "CHECKPOINTED": ("RUNNING", "COMPLETED", "PARTIALLY_COMPLETED", "FAILED", "CANCELLED"),
    "COMPLETED": (),
    "PARTIALLY_COMPLETED": ("RUNNING", "COMPLETED", "CANCELLED"),
    "FAILED": ("QUEUED", "RUNNING"),
    "CANCELLED": (),
}

PERMANENT_ERROR_CLASSES = (
    "VALIDATION_ERROR",
    "PERMISSION_DENIED",
    "INVALID_ARGUMENT",
    "UNSUPPORTED",
    "CORRUPT_CHECKPOINT",
)


def utc_iso(dt=None):
    return (dt or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _compute_hash(payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".p10_tmp_", suffix=".json", dir=parent)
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


def validate_task_id(task_id):
    s = str(task_id or "").strip()
    if not s or len(s) > 64 or any(c in s for c in ("/", "\\", "..", "\n", "\r")):
        raise ValueError("Invalid task_id: {0!r}".format(task_id))
    return s


def classify_error(exc):
    """Classify an exception or error string as transient (retryable) or permanent."""
    if isinstance(exc, (ValueError, TypeError, PermissionError, KeyError)):
        return "VALIDATION_ERROR", False
    msg = str(exc or "").lower()
    if any(k in msg for k in ("permission denied", "invalid", "unsupported", "missing required", "safety invariant")):
        return "VALIDATION_ERROR", False
    if "timeout" in msg or isinstance(exc, TimeoutError):
        return "TRANSIENT_TIMEOUT", True
    return "TRANSIENT_ERROR", True


class RetryPolicy(object):
    """Bounded exponential-backoff retry policy."""

    def __init__(self, max_retries=1, base_delay_s=0.05, max_delay_s=2.0):
        self.max_retries = max(0, min(5, int(max_retries)))
        self.base_delay_s = max(0.0, float(base_delay_s))
        self.max_delay_s = max(self.base_delay_s, float(max_delay_s))

    def delay_for_attempt(self, attempt_idx):
        # attempt_idx: 1 for first retry
        raw = self.base_delay_s * (2 ** max(0, int(attempt_idx) - 1))
        return min(self.max_delay_s, raw)

    def execute(self, fn, is_cancelled_fn=None, sleep_fn=time.sleep):
        """Execute fn with bounded retries; return (result, retry_history)."""
        history = []
        attempt = 0
        while True:
            attempt += 1
            if is_cancelled_fn and is_cancelled_fn():
                return None, history + [{"attempt": attempt, "status": "CANCELLED", "timestamp": utc_iso()}]
            try:
                res = fn()
                history.append({"attempt": attempt, "status": "SUCCEEDED", "timestamp": utc_iso()})
                return res, history
            except Exception as exc:
                err_cls, retryable = classify_error(exc)
                history.append({
                    "attempt": attempt,
                    "status": "FAILED",
                    "error_class": err_cls,
                    "retryable": retryable,
                    "error": p2_memory.redact_secrets(str(exc)) if hasattr(p2_memory, "redact_secrets") else str(exc),
                    "timestamp": utc_iso(),
                })
                if (not retryable) or (attempt > self.max_retries):
                    return None, history
                delay = self.delay_for_attempt(attempt)
                if delay > 0:
                    sleep_fn(delay)


def build_checkpoint(task_id, completed_steps, current_stage, completed_results, pending_work, metadata=None):
    """Create a schema-versioned, integrity-hashed checkpoint."""
    core = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "task_id": task_id,
        "completed_steps": list(completed_steps or []),
        "current_stage": str(current_stage),
        "completed_results": dict(completed_results or {}),
        "pending_work": list(pending_work or []),
        "metadata": dict(metadata or {}),
        "checkpoint_at": utc_iso(),
    }
    clean = p2_memory.sanitize_no_secrets(core)
    clean["integrity_hash"] = _compute_hash({
        "schema_version": clean["schema_version"],
        "task_id": clean["task_id"],
        "completed_steps": clean["completed_steps"],
        "current_stage": clean["current_stage"],
        "completed_results": clean["completed_results"],
        "pending_work": clean["pending_work"],
    })
    return clean


def validate_checkpoint(cp, expected_task_id=None):
    """Verify checkpoint schema, required fields, and SHA-256 integrity hash."""
    if not isinstance(cp, dict):
        return False, "Checkpoint is not a dict"
    if cp.get("schema_version") != CHECKPOINT_SCHEMA_VERSION:
        return False, "Unsupported checkpoint schema_version: {0}".format(cp.get("schema_version"))
    tid = cp.get("task_id")
    if not tid or (expected_task_id and tid != expected_task_id):
        return False, "Checkpoint task_id mismatch"
    for req in ("completed_steps", "current_stage", "completed_results", "pending_work", "integrity_hash"):
        if req not in cp:
            return False, "Checkpoint missing field: {0}".format(req)
    expected_hash = _compute_hash({
        "schema_version": cp["schema_version"],
        "task_id": cp["task_id"],
        "completed_steps": cp["completed_steps"],
        "current_stage": cp["current_stage"],
        "completed_results": cp["completed_results"],
        "pending_work": cp["pending_work"],
    })
    if cp.get("integrity_hash") != expected_hash:
        return False, "Checkpoint integrity_hash mismatch (corrupted or tampered)"
    return True, None


def build_task_record(
    task_type,
    operation,
    assigned_agents=None,
    parent_task_id=None,
    idempotency_key=None,
    max_retries=1,
    timeout_seconds=120,
    metadata=None,
    task_id=None,
):
    """Construct a unified Phase 10 task record."""
    now = utc_iso()
    tid = validate_task_id(task_id or "TSK-{0}".format(uuid.uuid4().hex[:10].upper()))
    trace_id = "TRC-{0}".format(uuid.uuid4().hex[:10].upper())
    rec = {
        "schema_version": TASK_SCHEMA_VERSION,
        "task_id": tid,
        "trace_id": trace_id,
        "task_type": str(task_type),
        "operation": str(operation),
        "status": "CREATED",
        "created_at": now,
        "started_at": None,
        "updated_at": now,
        "completed_at": None,
        "parent_task_id": parent_task_id,
        "child_task_ids": [],
        "assigned_agents": list(assigned_agents or []),
        "current_step": "init",
        "retry_count": 0,
        "max_retries": int(max_retries),
        "retry_history": [],
        "timeout_seconds": int(timeout_seconds),
        "cancel_requested": False,
        "checkpoint": None,
        "error_class": None,
        "failure_reason": None,
        "result_ref": None,
        "idempotency_key": idempotency_key,
        "metadata": p2_memory.sanitize_no_secrets(dict(metadata or {})),
        "history": [{"status": "CREATED", "step": "init", "timestamp": now, "note": "Task created"}],
    }
    return rec


class PersistentTaskRegistry(object):
    """Durable, FileLock-protected task registry with atomic writes & recovery."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self.path = os.path.join(base_dir, "state", "supervisor_tasks_v10.json")

    def _empty_doc(self):
        return {"schema_version": TASK_SCHEMA_VERSION, "updated_at": utc_iso(), "tasks": [], "corrupt_skipped": 0}

    def _load_unlocked(self):
        if not os.path.isfile(self.path):
            return self._empty_doc()
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if not isinstance(doc, dict) or not isinstance(doc.get("tasks"), list):
                raise ValueError("Invalid registry structure")
            valid_tasks = []
            skipped = 0
            for t in doc["tasks"]:
                if isinstance(t, dict) and t.get("task_id") and t.get("status") in TASK_STATES:
                    valid_tasks.append(t)
                else:
                    skipped += 1
            doc["tasks"] = valid_tasks
            doc["corrupt_skipped"] = skipped
            return doc
        except Exception:
            # Quarantine corrupt file instead of crashing supervisor
            corrupt = "{0}.corrupt.{1}".format(self.path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
            try:
                os.replace(self.path, corrupt)
            except OSError:
                pass
            return self._empty_doc()

    def _save_unlocked(self, doc):
        doc["updated_at"] = utc_iso()
        doc["tasks"] = doc["tasks"][-200:]
        _atomic_write_json(self.path, doc)

    def create_task(self, task_type, operation, assigned_agents=None, parent_task_id=None, idempotency_key=None, max_retries=1, timeout_seconds=120, metadata=None, task_id=None):
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            if idempotency_key:
                for existing in doc["tasks"]:
                    if existing.get("idempotency_key") == idempotency_key:
                        return existing, False
            if task_id:
                tid_check = validate_task_id(task_id)
                for existing in doc["tasks"]:
                    if existing.get("task_id") == tid_check:
                        return existing, False
            rec = build_task_record(
                task_type=task_type,
                operation=operation,
                assigned_agents=assigned_agents,
                parent_task_id=parent_task_id,
                idempotency_key=idempotency_key,
                max_retries=max_retries,
                timeout_seconds=timeout_seconds,
                metadata=metadata,
                task_id=task_id,
            )
            if parent_task_id:
                for p in doc["tasks"]:
                    if p.get("task_id") == parent_task_id:
                        p.setdefault("child_task_ids", []).append(rec["task_id"])
            doc["tasks"].append(rec)
            self._save_unlocked(doc)
            return rec, True

    def get_task(self, task_id):
        tid = validate_task_id(task_id)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        for t in doc["tasks"]:
            if t.get("task_id") == tid:
                return t
        return None

    def list_tasks(self, status=None, task_type=None, since=None, until=None, limit=50):
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        items = list(doc["tasks"])
        if status:
            st_u = str(status).upper()
            items = [t for t in items if t.get("status") == st_u]
        if task_type:
            items = [t for t in items if t.get("task_type") == task_type]
        if since:
            items = [t for t in items if str(t.get("created_at") or "") >= str(since)]
        if until:
            items = [t for t in items if str(t.get("created_at") or "") <= str(until)]
        return list(reversed(items[-max(1, int(limit)):]))

    def transition(self, task_id, new_status, step=None, note="", error_class=None, failure_reason=None, result_ref=None, checkpoint=None):
        tid = validate_task_id(task_id)
        new_st = str(new_status).upper()
        if new_st not in TASK_STATES:
            raise ValueError("Invalid task state: {0}".format(new_status))
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            target = None
            for t in doc["tasks"]:
                if t.get("task_id") == tid:
                    target = t
                    break
            if target is None:
                raise KeyError("Task not found: {0}".format(tid))
            cur = target.get("status")
            if new_st != cur and new_st not in VALID_TRANSITIONS.get(cur, ()):
                raise ValueError("Invalid transition {0} -> {1} for {2}".format(cur, new_st, tid))
            now = utc_iso()
            target["status"] = new_st
            target["updated_at"] = now
            if step is not None:
                target["current_step"] = str(step)
            if new_st == "RUNNING" and not target.get("started_at"):
                target["started_at"] = now
            if new_st in TERMINAL_STATES:
                target["completed_at"] = now
            if error_class is not None:
                target["error_class"] = str(error_class)
            if failure_reason is not None:
                target["failure_reason"] = str(failure_reason)
            if result_ref is not None:
                target["result_ref"] = result_ref
            if checkpoint is not None:
                target["checkpoint"] = checkpoint
            target.setdefault("history", []).append({
                "status": new_st,
                "step": target.get("current_step"),
                "timestamp": now,
                "note": str(note or ""),
            })
            self._save_unlocked(doc)
            return target

    def request_cancel(self, task_id, reason="Cancelled by user"):
        tid = validate_task_id(task_id)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            target = None
            for t in doc["tasks"]:
                if t.get("task_id") == tid:
                    target = t
                    break
            if target is None:
                return {"ok": False, "error": "Task not found: {0}".format(tid)}
            cur = target.get("status")
            if cur in ("COMPLETED", "CANCELLED"):
                return {"ok": False, "error": "Task {0} is already {1}".format(tid, cur)}
            target["cancel_requested"] = True
            target["updated_at"] = utc_iso()
            if cur in ("CREATED", "QUEUED", "CHECKPOINTED", "PARTIALLY_COMPLETED"):
                target["status"] = "CANCELLED"
                target["completed_at"] = utc_iso()
                target["failure_reason"] = reason
            target.setdefault("history", []).append({
                "status": target["status"],
                "step": target.get("current_step"),
                "timestamp": utc_iso(),
                "note": "Cancel requested: {0}".format(reason),
            })
            self._save_unlocked(doc)
            return {"ok": True, "task": target}

    def is_cancel_requested(self, task_id):
        t = self.get_task(task_id)
        return bool(t and (t.get("cancel_requested") or t.get("status") == "CANCELLED"))

    def record_retry(self, task_id, retry_entry):
        tid = validate_task_id(task_id)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            for t in doc["tasks"]:
                if t.get("task_id") == tid:
                    t["retry_count"] = int(t.get("retry_count", 0)) + 1
                    t.setdefault("retry_history", []).append(p2_memory.sanitize_no_secrets(retry_entry))
                    t["updated_at"] = utc_iso()
                    self._save_unlocked(doc)
                    return t
        return None

    def discover_interrupted_tasks(self):
        """Find tasks left in QUEUED, RUNNING, or CHECKPOINTED after a restart."""
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        interrupted = []
        for t in doc["tasks"]:
            if t.get("status") in ("QUEUED", "RUNNING", "CHECKPOINTED"):
                cp = t.get("checkpoint")
                cp_ok, cp_err = validate_checkpoint(cp, expected_task_id=t.get("task_id")) if cp else (False, "No checkpoint")
                interrupted.append({
                    "task": t,
                    "recoverable": bool(cp_ok and not t.get("cancel_requested")),
                    "reason": "Valid checkpoint" if cp_ok else cp_err,
                })
        return interrupted
