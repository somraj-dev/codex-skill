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
import time
from datetime import datetime, timezone

UTC = timezone.utc
SCHEMA_VERSION = "1.0.0"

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
}

BLOCKED_PREFIXES = ("broker.", "live.", "order.execute", "config.modify_risk")


class LockTimeoutError(RuntimeError):
    """Raised when a cross-process file lock cannot be acquired in time."""


class PolicyViolationError(PermissionError):
    """Raised when a task violates agents/hermes/permissions.yaml."""


class FileLock:
    """Atomic cross-process lock using O_CREAT | O_EXCL lockfiles."""

    def __init__(self, target_path, timeout=5.0, poll_interval=0.05):
        self.lock_path = target_path + ".lock"
        self.timeout = float(timeout)
        self.poll_interval = float(poll_interval)
        self._acquired = False

    def acquire(self):
        parent = os.path.dirname(self.lock_path)
        if parent:
            os.makedirs(parent, exist_ok=True)
        deadline = time.monotonic() + self.timeout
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
            except FileExistsError:
                if time.monotonic() >= deadline:
                    raise LockTimeoutError("Timed out waiting for lock: {0}".format(self.lock_path))
                time.sleep(self.poll_interval)

    def release(self):
        if self._acquired:
            try:
                os.unlink(self.lock_path)
            except FileNotFoundError:
                pass
            self._acquired = False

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

    if task_type.startswith(("data.", "scan.", "news.", "regime.", "alerts.")) and not permissions.get("read_market_data"):
        raise PolicyViolationError("Permission denied: read_market_data is false")
    if task_type.startswith("backtest.") and not permissions.get("run_backtests"):
        raise PolicyViolationError("Permission denied: run_backtests is false")
    if task_type.startswith("quant.") and not permissions.get("run_quant_research"):
        raise PolicyViolationError("Permission denied: run_quant_research is false")
    if task_type.startswith(("journal.", "portfolio.", "paper.")) and not permissions.get("write_journal_and_logs"):
        raise PolicyViolationError("Permission denied: write_journal_and_logs is false")
    return True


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


def enqueue_task(
    queue_path,
    task_type,
    args=None,
    requester="hermes",
    idempotency_key=None,
    permissions_path="agents/hermes/permissions.yaml",
):
    """Validate policy and atomically enqueue a task with optional idempotency."""
    perms = load_permissions(permissions_path)
    validate_task_policy(task_type, perms)
    arg_list = [str(a) for a in (args or [])]

    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        if idempotency_key:
            for t in doc["tasks"]:
                if t.get("idempotency_key") == idempotency_key:
                    return t, False
        seed = "{0}|{1}|{2}|{3}".format(_utc_iso(), task_type, json.dumps(arg_list), len(doc["tasks"]))
        tid = "tsk_" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:14]
        task = {
            "task_id": tid,
            "task_type": task_type,
            "args": arg_list,
            "requester": requester,
            "idempotency_key": idempotency_key,
            "status": "pending",
            "created_at": _utc_iso(),
            "claimed_by": None,
            "started_at": None,
            "completed_at": None,
            "exit_code": None,
            "stdout_tail": None,
            "stderr_tail": None,
        }
        doc["tasks"].append(task)
        _write_queue(queue_path, doc)
        return task, True


def claim_next_task(queue_path, worker_id="codex"):
    """Atomically claim the oldest pending task."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("status") == "pending":
                t["status"] = "running"
                t["claimed_by"] = worker_id
                t["started_at"] = _utc_iso()
                _write_queue(queue_path, doc)
                return t
        return None


def complete_task(queue_path, task_id, status, exit_code, stdout_tail="", stderr_tail=""):
    """Atomically mark a claimed task as succeeded or failed."""
    with FileLock(queue_path):
        doc = _read_queue(queue_path)
        for t in doc["tasks"]:
            if t.get("task_id") == task_id:
                t["status"] = status
                t["completed_at"] = _utc_iso()
                t["exit_code"] = int(exit_code)
                t["stdout_tail"] = (stdout_tail or "")[-1000:]
                t["stderr_tail"] = (stderr_tail or "")[-1000:]
                _write_queue(queue_path, doc)
                return t
        raise KeyError("Task not found: {0}".format(task_id))


def execute_task(task, permissions_path="agents/hermes/permissions.yaml", timeout=60, repo_root=ROOT):
    """Execute an allowlisted task in a subprocess under policy verification."""
    perms = load_permissions(permissions_path)
    validate_task_policy(task["task_type"], perms)
    base_cmd = list(TASK_ALLOWLIST[task["task_type"]])
    script_path = os.path.join(repo_root, base_cmd[0])
    cmd = [sys.executable, script_path] + base_cmd[1:] + list(task.get("args") or [])
    proc = subprocess.run(
        cmd,
        cwd=repo_root,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    return proc.returncode, proc.stdout, proc.stderr


def run_next_task(
    queue_path="trader/state/tasks.json",
    worker_id="codex",
    permissions_path="agents/hermes/permissions.yaml",
    timeout=60,
    repo_root=ROOT,
):
    """Claim, policy-check, execute, and record the next pending task."""
    task = claim_next_task(queue_path, worker_id=worker_id)
    if task is None:
        return None
    try:
        rc, out, err = execute_task(task, permissions_path=permissions_path, timeout=timeout, repo_root=repo_root)
        status = "succeeded" if rc == 0 else "failed"
        return complete_task(queue_path, task["task_id"], status, rc, out, err)
    except Exception as exc:
        return complete_task(queue_path, task["task_id"], "failed", 1, "", str(exc))
