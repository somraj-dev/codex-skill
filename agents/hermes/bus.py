"""Agent-agnostic task bus, cross-process file lock, and policy guard.

Python 3.8+ standard-library only. Designed for Marcus Phase 2 so Codex CLI,
Windows Task Scheduler, or a future Hermes runtime can enqueue, claim, and
complete research/paper tasks safely without concurrent JSON corruption or
policy violations.
"""

import hashlib
import json
import os
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

UTC = timezone.utc
SCHEMA_VERSION = "2.0.0"

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Safe, allowlisted task types mapped to repository scripts and base subcommands
TASK_ALLOWLIST = {
    "data.overview": ["trader-data/data.py", "overview"],
    "data.fetch": ["trader-data/data.py", "fetch"],
    "data.quality": ["trader-data/data.py", "quality"],
    "scan.us": ["trader-scanner/scan.py"],
    "scan.nse": ["trader-nse-scanner/nse_orb.py"],
    "news.check": ["trader-news/news.py"],
    "regime.overview": ["trader-regime/regime.py", "overview"],
    "regime.detect": ["trader-regime/regime.py", "detect"],
    "quant.pairs": ["trader-quant/quant.py", "pairs"],
    "quant.signal": ["trader-quant/quant.py", "signal"],
    "quant.factors": ["trader-quant/quant.py", "factors"],
    "backtest.run": ["trader-backtest/backtest.py", "run"],
    "portfolio.overview": ["trader-portfolio/portfolio.py", "overview"],
    "portfolio.exposure": ["trader-portfolio/portfolio.py", "exposure"],
    "portfolio.stress": ["trader-portfolio/portfolio.py", "stress-test"],
    "journal.sync": ["trader-journal/journal.py", "sync"],
    "journal.performance": ["trader-journal/journal.py", "performance"],
    "alerts.check": ["trader-alerts/alerts.py", "check"],
    "risk.check": ["trader-risk/check.py"],
    "paper.submit": ["agents/hermes/paper_sim.py", "submit"],
    "paper.step": ["agents/hermes/paper_sim.py", "step"],
    "paper.status": ["agents/hermes/paper_sim.py", "status"],
    # Phase 2 internal multi-agent runtime tasks (executed via runtime.py)
    "agent.research": ["agents/hermes/runtime.py", "run-task", "--role", "research_agent"],
    "agent.strategy": ["agents/hermes/runtime.py", "run-task", "--role", "strategy_agent"],
    "agent.backtest": ["agents/hermes/runtime.py", "run-task", "--role", "strategy_agent"],
    "agent.validation": ["agents/hermes/runtime.py", "run-task", "--role", "validation_agent"],
    "agent.risk": ["agents/hermes/runtime.py", "run-task", "--role", "risk_agent"],
    "agent.paper": ["agents/hermes/runtime.py", "run-task", "--role", "supervisor_agent"],
    "agent.monitor": ["agents/hermes/runtime.py", "run-task", "--role", "execution_monitoring_agent"],
    "agent.performance": ["agents/hermes/runtime.py", "run-task", "--role", "performance_audit_agent"],
}

BLOCKED_PREFIXES = ("broker.", "live.", "order.execute", "config.modify_risk")

CANONICAL_LIFECYCLE = {
    "created": "CREATED",
    "pending": "QUEUED",
    "queued": "QUEUED",
    "assigned": "ASSIGNED",
    "running": "RUNNING",
    "succeeded": "COMPLETED",
    "completed": "COMPLETED",
    "failed": "FAILED",
    "retrying": "RETRYING",
    "cancelled": "CANCELLED",
    "rejected": "FAILED",
    "blocked": "BLOCKED",
    "timed_out": "TIMED_OUT",
    "requires_approval": "REQUIRES_APPROVAL",
}

TERMINAL_STATUSES = ("succeeded", "completed", "failed", "cancelled", "rejected", "timed_out")

VALID_TRANSITIONS = {
    "created": ("pending", "queued", "assigned", "cancelled", "rejected", "blocked"),
    "pending": ("assigned", "running", "cancelled", "rejected", "blocked", "requires_approval"),
    "queued": ("assigned", "running", "cancelled", "rejected", "blocked", "requires_approval"),
    "assigned": ("running", "cancelled", "rejected", "blocked", "requires_approval", "pending"),
    "retrying": ("pending", "assigned", "running", "cancelled", "failed", "blocked"),
    "requires_approval": ("assigned", "running", "cancelled", "rejected", "blocked"),
    "running": ("succeeded", "completed", "failed", "pending", "retrying", "cancelled", "rejected", "timed_out", "blocked"),
    "blocked": ("cancelled", "rejected"),
    "succeeded": (),
    "completed": (),
    "failed": (),
    "cancelled": (),
    "rejected": (),
    "timed_out": (),
}


class LockTimeoutError(RuntimeError):
    """Raised when a cross-process file lock cannot be acquired in time."""


class PolicyViolationError(PermissionError):
    """Raised when a task violates agents/hermes/permissions.yaml."""


class FileLock:
    """Atomic cross-process lock using in-process threading.Lock + O_CREAT | O_EXCL."""

    _PROCESS_LOCKS_GUARD = threading.Lock()
    _PROCESS_LOCKS = {}

    def __init__(self, target_path, timeout=5.0, poll_interval=0.05, stale_seconds=30.0):
        self.lock_path = os.path.abspath(target_path + ".lock")
        self.timeout = float(timeout)
        self.poll_interval = float(poll_interval)
        self.stale_seconds = float(stale_seconds)
        self._acquired = False
        self._thread_acquired = False
        self.recovered_stale = False
        with FileLock._PROCESS_LOCKS_GUARD:
            if self.lock_path not in FileLock._PROCESS_LOCKS:
                FileLock._PROCESS_LOCKS[self.lock_path] = threading.Lock()
            self._tlock = FileLock._PROCESS_LOCKS[self.lock_path]

    def _is_pid_alive(self, pid):
        if pid <= 0:
            return False
        if pid == os.getpid():
            return True
        if os.name == "nt":
            try:
                import ctypes
                SYNCHRONIZE = 0x00100000
                PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
                handle = ctypes.windll.kernel32.OpenProcess(SYNCHRONIZE | PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
                if handle:
                    ctypes.windll.kernel32.CloseHandle(handle)
                    return True
                return False
            except Exception:
                return True
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False

    def _try_break_stale_lock(self):
        try:
            with open(self.lock_path, "r", encoding="utf-8") as fh:
                content = fh.read().strip()
            if not content or ":" not in content:
                return False
            parts = content.split(":")
            lock_pid = int(parts[0]) if parts[0].isdigit() else -1
            lock_ts = float(parts[1]) if len(parts) > 1 else 0.0
            if lock_pid <= 0 or lock_ts <= 0:
                return False
            age = time.time() - lock_ts
            pid_dead = not self._is_pid_alive(lock_pid)
            if pid_dead or age >= self.stale_seconds:
                os.unlink(self.lock_path)
                self.recovered_stale = True
                return True
        except FileNotFoundError:
            return True
        except Exception:
            return False
        return False

    def acquire(self):
        parent = os.path.dirname(self.lock_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        if not self._tlock.acquire(timeout=self.timeout):
            raise LockTimeoutError("Timed out waiting for thread lock: {0}".format(self.lock_path))
        self._thread_acquired = True
        deadline = time.monotonic() + self.timeout
        try:
            while True:
                try:
                    fd = os.open(self.lock_path, os.O_CREAT | os.O_EXCL | os.O_RDWR)
                    try:
                        info = "{0}:{1}\n".format(os.getpid(), time.time())
                        os.write(fd, info.encode("utf-8"))
                    finally:
                        os.close(fd)
                    self._acquired = True
                    return
                except (FileExistsError, PermissionError):
                    if self._try_break_stale_lock():
                        continue
                    if time.monotonic() >= deadline:
                        raise LockTimeoutError("Timed out waiting for lock: {0}".format(self.lock_path))
                    time.sleep(self.poll_interval)
        except Exception:
            if self._thread_acquired:
                self._tlock.release()
                self._thread_acquired = False
            raise

    def release(self):
        try:
            if self._acquired:
                for _ in range(5):
                    try:
                        os.unlink(self.lock_path)
                        break
                    except FileNotFoundError:
                        break
                    except PermissionError:
                        time.sleep(0.01)
                self._acquired = False
        finally:
            if self._thread_acquired:
                self._tlock.release()
                self._thread_acquired = False

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        self.release()
        return False


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_permissions(path="agents/hermes/permissions.yaml"):
    """Load permissions.yaml with fail-closed safety defaults."""
    perms = {
        "read_market_data": False,
        "run_backtests": False,
        "run_quant_research": False,
        "write_journal_and_logs": False,
        "modify_risk_limits": False,
        "live_trading": False,
        "autonomous_order_execution": False,
        "require_explicit_user_yes": True,
        "require_sha256_risk_pass": True,
    }
    if not path or not os.path.isfile(path):
        return perms
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or ":" not in line:
                continue
            k, v = line.split(":", 1)
            k = k.strip()
            v = v.strip().lower()
            if k in perms:
                if v == "true":
                    perms[k] = True
                elif v == "false":
                    perms[k] = False
    return perms


def validate_task_policy(task_type, permissions):
    """Verify task_type is allowlisted and permitted by permissions.yaml."""
    if not task_type or not isinstance(task_type, str):
        raise PolicyViolationError("Task type must be a non-empty string")
    for bad in BLOCKED_PREFIXES:
        if task_type.startswith(bad):
            raise PolicyViolationError("Blocked task category: {0}".format(task_type))
    if task_type not in TASK_ALLOWLIST:
        raise PolicyViolationError("Task type not in allowlist: {0}".format(task_type))
    if permissions.get("live_trading") or permissions.get("autonomous_order_execution"):
        raise PolicyViolationError("Unsafe permissions: live_trading and autonomous_order_execution must be false")

    if task_type.startswith(("data.", "scan.", "news.", "regime.", "alerts.", "agent.research", "agent.monitor")) and not permissions.get("read_market_data"):
        raise PolicyViolationError("Permission denied: read_market_data is false")
    if task_type.startswith(("backtest.", "agent.backtest", "agent.validation")) and not permissions.get("run_backtests"):
        raise PolicyViolationError("Permission denied: run_backtests is false")
    if task_type.startswith(("quant.", "agent.strategy")) and not permissions.get("run_quant_research"):
        raise PolicyViolationError("Permission denied: run_quant_research is false")
    if task_type.startswith(("journal.", "portfolio.", "paper.", "agent.paper", "agent.performance")) and not permissions.get("write_journal_and_logs"):
        raise PolicyViolationError("Permission denied: write_journal_and_logs is false")
    return True


def canonical_lifecycle_state(status):
    """Map internal bus status to canonical Phase 2 lifecycle state."""
    return CANONICAL_LIFECYCLE.get(str(status or "").lower(), str(status or "UNKNOWN").upper())


def validate_transition(old_status, new_status):
    """Enforce valid task state transitions; raise ValueError on invalid transitions."""
    old_s = str(old_status or "").lower()
    new_s = str(new_status or "").lower()
    if old_s == new_s:
        return True
    allowed = VALID_TRANSITIONS.get(old_s)
    if allowed is None:
        raise ValueError("Unknown current task status: {0}".format(old_status))
    if new_s not in allowed:
        raise ValueError("Invalid task transition: {0} -> {1}".format(old_status, new_status))
    return True


def _default_audit_path(queue_path):
    parent = os.path.dirname(os.path.abspath(queue_path))
    return os.path.join(parent, "audit.jsonl")


def _redact_secrets(obj):
    secret_keys = ("api_key", "apikey", "secret", "password", "token", "auth", "credential", "private_key")
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(sk in kl for sk in secret_keys):
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact_secrets(v)
        return out
    if isinstance(obj, list):
        return [_redact_secrets(i) for i in obj]
    return obj


def append_audit_event(audit_path, event_type, actor="marcus", task_id=None, session_id=None,
                       objective_id=None, details=None):
    """Append a structured, secret-free audit record to audit.jsonl."""
    if not audit_path:
        return None
    rec = {
        "timestamp": _utc_iso(),
        "event_type": str(event_type),
        "actor": str(actor),
        "task_id": task_id,
        "session_id": session_id,
        "objective_id": objective_id,
        "details": _redact_secrets(details or {}),
    }
    parent = os.path.dirname(os.path.abspath(audit_path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with FileLock(audit_path):
        with open(audit_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, separators=(",", ":")) + "\n")
    return rec


def read_audit_events(audit_path="trader/state/audit.jsonl", limit=50):
    """Read recent audit events safely, skipping malformed lines."""
    if not audit_path or not os.path.isfile(audit_path):
        return []
    events = []
    with open(audit_path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                events.append(json.loads(line))
            except Exception:
                continue
    return events[-int(limit):] if limit else events


def _read_queue(queue_path):
    if not os.path.isfile(queue_path):
        return {"schema_version": SCHEMA_VERSION, "contract": "marcus_task_queue", "tasks": []}
    with open(queue_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    if not isinstance(doc, dict) or not isinstance(doc.get("tasks"), list):
        return {"schema_version": SCHEMA_VERSION, "contract": "marcus_task_queue", "tasks": []}
    return doc


def _write_queue(queue_path, doc):
    parent = os.path.dirname(queue_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = queue_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
    os.replace(tmp, queue_path)


def default_assignee(task_type):
    """Route task ownership per Marcus Phase 5 responsibilities."""
    if task_type.startswith(("backtest.", "quant.", "risk.", "portfolio.")):
        return "codex"
    if task_type.startswith(("data.", "scan.", "news.", "regime.", "alerts.")):
        return "hermes"
    return "marcus"


def _has_dependency_cycle(tasks, new_task_id, dependency_ids):
    """Detect circular dependencies via DFS over existing task graph."""
    if not dependency_ids:
        return False
    if new_task_id in dependency_ids:
        return True
    dep_map = {t.get("task_id"): list(t.get("dependency_ids") or []) for t in tasks if t.get("task_id")}
    dep_map[new_task_id] = list(dependency_ids)

    visiting = set()
    visited = set()

    def dfs(node):
        if node in visiting:
            return True
        if node in visited:
            return False
        visiting.add(node)
        for dep in dep_map.get(node, []):
            if dfs(dep):
                return True
        visiting.remove(node)
        visited.add(node)
        return False

    return dfs(new_task_id)


def dependencies_satisfied(task, all_tasks):
    """Return (ready: bool, blocked_by: list, waiting_on: list)."""
    dep_ids = task.get("dependency_ids") or []
    if not dep_ids:
        return True, [], []
    by_id = {t.get("task_id"): t for t in all_tasks}
    blocked_by = []
    waiting_on = []
    for did in dep_ids:
        dep = by_id.get(did)
        if dep is None:
            waiting_on.append(did)
            continue
        st = str(dep.get("status", "")).lower()
        if st in ("succeeded", "completed"):
            continue
        if st in ("failed", "cancelled", "rejected", "timed_out", "blocked"):
            blocked_by.append(did)
        else:
            waiting_on.append(did)
    return (not blocked_by and not waiting_on), blocked_by, waiting_on


def _propagate_blocked_in_doc(doc, audit_path=None):
    """Mark queued/assigned tasks as blocked if any upstream dependency failed/blocked."""
    changed = []
    by_id = {t.get("task_id"): t for t in doc["tasks"]}
    # Iterate until fixed point for multi-hop chains
    while True:
        progress = False
        for t in doc["tasks"]:
            st = str(t.get("status", "")).lower()
            if st not in ("pending", "queued", "assigned", "created"):
                continue
            _, blocked_by, _ = dependencies_satisfied(t, doc["tasks"])
            if blocked_by:
                t["status"] = "blocked"
                t["completed_at"] = _utc_iso()
                t["error_details"] = "Blocked by failed/unavailable upstream task(s): {0}".format(
                    ", ".join(blocked_by)
                )
                changed.append(t["task_id"])
                progress = True
                if audit_path:
                    append_audit_event(
                        audit_path, "task_blocked", actor="bus",
                        task_id=t.get("task_id"), session_id=t.get("session_id"),
                        objective_id=t.get("objective_id"),
                        details={"blocked_by": blocked_by},
                    )
        if not progress:
            break
    return changed


def propagate_blocked_tasks(queue_path):
    """Lock queue and propagate blocked status to downstream tasks."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        changed = _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
        if changed:
            _write_queue(queue_path, doc)
        return changed


def enqueue_task(
    queue_path,
    task_type,
    args=None,
    requester="hermes",
    idempotency_key=None,
    permissions_path="agents/hermes/permissions.yaml",
    priority=5,
    assigned_to=None,
    max_retries=1,
    timeout_seconds=60,
    parent_task_id=None,
    session_id=None,
    objective_id=None,
    agent_id=None,
    description=None,
    input_references=None,
    dependency_ids=None,
    execution_provenance=None,
):
    """Validate policy and atomically enqueue a task with priority, owner, deps & idempotency."""
    perms = load_permissions(permissions_path)
    validate_task_policy(task_type, perms)
    arg_list = [str(a) for a in (args or [])]
    prio = max(1, min(10, int(priority)))
    owner = assigned_to or default_assignee(task_type)
    status = "assigned" if assigned_to else "pending"
    dep_list = [str(d) for d in (dependency_ids or []) if d]

    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        if idempotency_key:
            for t in doc["tasks"]:
                if t.get("idempotency_key") == idempotency_key:
                    return t, False
        seed = "{0}|{1}|{2}|{3}".format(_utc_iso(), task_type, json.dumps(arg_list), len(doc["tasks"]))
        tid = "tsk_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:14]
        if _has_dependency_cycle(doc["tasks"], tid, dep_list):
            raise ValueError("Circular dependency detected for task {0}".format(tid))
        task = {
            "task_id": tid,
            "parent_task_id": parent_task_id,
            "session_id": session_id,
            "objective_id": objective_id,
            "agent_id": agent_id or owner,
            "task_type": task_type,
            "description": description or task_type,
            "args": arg_list,
            "input_references": list(input_references or []),
            "dependency_ids": dep_list,
            "requester": requester,
            "assigned_to": owner,
            "priority": prio,
            "max_retries": int(max_retries),
            "retry_count": 0,
            "timeout_seconds": int(timeout_seconds),
            "idempotency_key": idempotency_key,
            "status": status,
            "created_at": _utc_iso(),
            "claimed_by": None,
            "started_at": None,
            "completed_at": None,
            "exit_code": None,
            "stdout_tail": None,
            "stderr_tail": None,
            "output_reference": None,
            "error_details": None,
            "execution_provenance": execution_provenance or {},
            "reject_reason": None,
        }
        doc["tasks"].append(task)
        _write_queue(queue_path, doc)
    append_audit_event(
        _default_audit_path(queue_path), "task_enqueued", actor=requester,
        task_id=task["task_id"], session_id=session_id, objective_id=objective_id,
        details={"task_type": task_type, "assigned_to": owner, "dependency_ids": dep_list},
    )
    return task, True


def claim_next_task(queue_path, worker_id="codex", match_assignee=False):
    """Atomically claim the highest-priority pending/assigned task whose dependencies are satisfied."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        blocked_changed = _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
        candidates = []
        for idx, t in enumerate(doc["tasks"]):
            st = t.get("status")
            if st not in ("pending", "queued", "assigned"):
                continue
            if match_assignee and t.get("assigned_to") and t.get("assigned_to") != worker_id:
                continue
            ready, _, _ = dependencies_satisfied(t, doc["tasks"])
            if not ready:
                continue
            candidates.append((int(t.get("priority", 5)), idx, t))
        if not candidates:
            if blocked_changed:
                _write_queue(queue_path, doc)
            return None
        candidates.sort(key=lambda item: (item[0], item[1]))
        chosen = candidates[0][2]
        validate_transition(chosen["status"], "running")
        chosen["status"] = "running"
        chosen["claimed_by"] = worker_id
        chosen["started_at"] = _utc_iso()
        _write_queue(queue_path, doc)
        return chosen


def assign_task(queue_path, task_id, assignee):
    """Assign a pending task to codex, hermes, marcus, or a registered agent."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                if t.get("status") not in ("pending", "queued", "assigned", "created"):
                    raise ValueError("Cannot assign task in status {0}".format(t.get("status")))
                validate_transition(t["status"], "assigned")
                t["assigned_to"] = assignee
                t["agent_id"] = assignee
                t["status"] = "assigned"
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def cancel_task(queue_path, task_id, reason="cancelled_by_operator"):
    """Cancel a pending, assigned, or running task and block dependents."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                validate_transition(t.get("status", "pending"), "cancelled")
                t["status"] = "cancelled"
                t["completed_at"] = _utc_iso()
                t["reject_reason"] = reason
                t["error_details"] = reason
                _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def reject_task(queue_path, task_id, reason="rejected_by_policy"):
    """Mark a task as rejected with an explicit reason and block dependents."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                validate_transition(t.get("status", "pending"), "rejected")
                t["status"] = "rejected"
                t["completed_at"] = _utc_iso()
                t["reject_reason"] = reason
                t["error_details"] = reason
                _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def timeout_task(queue_path, task_id, reason="execution_timed_out"):
    """Mark a running task as timed_out and block downstream dependents."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                validate_transition(t.get("status", "running"), "timed_out")
                t["status"] = "timed_out"
                t["completed_at"] = _utc_iso()
                t["error_details"] = reason
                _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def mark_requires_approval(queue_path, task_id, reason="requires_explicit_user_approval"):
    """Mark a task as waiting on explicit approval."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                validate_transition(t.get("status", "pending"), "requires_approval")
                t["status"] = "requires_approval"
                t["error_details"] = reason
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def complete_task(queue_path, task_id, status, exit_code, stdout_tail="", stderr_tail="",
                  output_reference=None, execution_provenance=None):
    """Atomically mark a claimed task as completed/succeeded or failed."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                validate_transition(t.get("status", "running"), status)
                t["status"] = status
                t["completed_at"] = _utc_iso()
                t["exit_code"] = int(exit_code)
                t["stdout_tail"] = (stdout_tail or "")[-1000:]
                t["stderr_tail"] = (stderr_tail or "")[-1000:]
                if output_reference is not None:
                    t["output_reference"] = output_reference
                if execution_provenance is not None:
                    t["execution_provenance"] = execution_provenance
                if status in ("failed", "rejected", "cancelled", "timed_out"):
                    _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def retry_or_fail_task(queue_path, task_id, exit_code, stdout_tail="", stderr_tail=""):
    """Retry task if retry_count < max_retries, otherwise mark failed and block dependents."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                rc_num = int(t.get("retry_count", 0))
                max_r = int(t.get("max_retries", 0))
                if rc_num < max_r:
                    t["retry_count"] = rc_num + 1
                    t["status"] = "pending"
                    t["exit_code"] = int(exit_code)
                    t["stderr_tail"] = (stderr_tail or "")[-1000:]
                    _write_queue(queue_path, doc)
                    return t
                t["status"] = "failed"
                t["completed_at"] = _utc_iso()
                t["exit_code"] = int(exit_code)
                t["stdout_tail"] = (stdout_tail or "")[-1000:]
                t["stderr_tail"] = (stderr_tail or "")[-1000:]
                t["error_details"] = (stderr_tail or "Task failed with exit code {0}".format(exit_code))[-500:]
                _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def recover_stale_tasks(queue_path, default_stale_seconds=300.0):
    """Recover stale running tasks whose elapsed runtime exceeded timeout/stale threshold."""
    now_dt = datetime.now(UTC)
    recovered = []
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("status") != "running":
                continue
            started = t.get("started_at")
            if not started:
                continue
            try:
                s_str = started[:-1] + "+00:00" if started.endswith("Z") else started
                st_dt = datetime.fromisoformat(s_str)
                if st_dt.tzinfo is None:
                    st_dt = st_dt.replace(tzinfo=UTC)
                elapsed = (now_dt - st_dt).total_seconds()
            except Exception:
                elapsed = default_stale_seconds + 1.0
            limit = max(float(t.get("timeout_seconds", 60) or 60), float(default_stale_seconds))
            if elapsed > limit:
                t["status"] = "timed_out"
                t["completed_at"] = _utc_iso()
                t["error_details"] = "Recovered stale running task after {0:.1f}s".format(elapsed)
                recovered.append(t["task_id"])
        if recovered:
            _propagate_blocked_in_doc(doc, audit_path=_default_audit_path(queue_path))
            _write_queue(queue_path, doc)
    return recovered


def execute_task(task, permissions_path="agents/hermes/permissions.yaml", timeout=None, repo_root=ROOT):
    """Execute an allowlisted task in a subprocess under policy verification."""
    perms = load_permissions(permissions_path)
    validate_task_policy(task["task_type"], perms)
    base_cmd = list(TASK_ALLOWLIST[task["task_type"]])
    script_path = os.path.join(repo_root, base_cmd[0])
    cmd = [sys.executable, script_path] + base_cmd[1:] + list(task.get("args") or [])
    effective_timeout = timeout if timeout is not None else int(task.get("timeout_seconds", 60))
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8:replace")
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=effective_timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def run_next_task(
    queue_path="trader/state/tasks.json",
    worker_id="codex",
    permissions_path="agents/hermes/permissions.yaml",
    timeout=None,
    repo_root=ROOT,
    match_assignee=False,
):
    """Claim, policy-check, execute, and record the next pending/assigned task."""
    task = claim_next_task(queue_path, worker_id=worker_id, match_assignee=match_assignee)
    if task is None:
        return None
    try:
        rc, out, err = execute_task(task, permissions_path=permissions_path, timeout=timeout, repo_root=repo_root)
        if rc == 0:
            return complete_task(queue_path, task["task_id"], "succeeded", rc, out, err)
        return retry_or_fail_task(queue_path, task["task_id"], rc, out, err)
    except subprocess.TimeoutExpired as exc:
        return timeout_task(queue_path, task["task_id"], reason="Timed out: {0}".format(exc))
    except Exception as exc:
        return retry_or_fail_task(queue_path, task["task_id"], 1, "", str(exc))


def reconcile_queue(queue_path="trader/state/tasks.json"):
    """Summarize task outcomes by status and agent without overriding outputs."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
    counts = {}
    by_agent = {}
    for t in doc["tasks"]:
        st = t.get("status", "unknown")
        counts[st] = counts.get(st, 0) + 1
        ag = t.get("assigned_to", "unassigned")
        by_agent.setdefault(ag, {"total": 0, "succeeded": 0, "failed": 0})
        by_agent[ag]["total"] += 1
        if st in ("succeeded", "completed"):
            by_agent[ag]["succeeded"] += 1
        elif st in ("failed", "rejected"):
            by_agent[ag]["failed"] += 1
    return {"total": len(doc["tasks"]), "by_status": counts, "by_agent": by_agent}
