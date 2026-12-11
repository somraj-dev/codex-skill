#!/usr/bin/env python3
"""Official NousResearch Hermes Agent bridge for Marcus.

Python 3.8+ standard-library only. Discovers the native Windows Hermes CLI
without modifying Codex config or exposing credentials, and bridges Hermes
research into the policy-guarded Marcus task queue (bus.py).
"""

import argparse
import json
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import integrations  # noqa: E402


def find_hermes_binary():
    """Locate the native Hermes CLI executable on Windows."""
    return integrations.find_hermes_binary()


def hermes_status(timeout=15, runner_fn=None):
    """Return truthful Hermes integration state."""
    return integrations.probe_hermes_status(timeout=timeout, runner_fn=runner_fn)


def hermes_health():
    """Run non-destructive Hermes CLI health checks (--version, doctor)."""
    st = hermes_status()
    return {
        "installed": st["installed"],
        "executable": st["executable"],
        "version": st["version"],
        "doctor_exit_code": 0 if st.get("doctor_ok") else 1,
        "doctor_ok": bool(st.get("doctor_ok")),
        "state": st["state"],
        "error": st.get("error"),
    }


def submit_research_task(task_type, args, queue_path="trader/state/tasks.json",
                         permissions_path="agents/hermes/permissions.yaml",
                         priority=5, idempotency_key=None):
    """Submit a research/backtest task from Hermes into Marcus bus."""
    return bus.enqueue_task(
        queue_path=queue_path,
        task_type=task_type,
        args=args,
        requester="hermes",
        idempotency_key=idempotency_key,
        permissions_path=permissions_path,
        priority=priority,
        assigned_to=bus.default_assignee(task_type),
    )


def main(argv=None):
    p = argparse.ArgumentParser(description="Marcus <-> NousResearch Hermes Bridge")
    sub = p.add_subparsers(dest="command", required=True)
    hl = sub.add_parser("health")
    hl.add_argument("--json", action="store_true")

    args = p.parse_args(argv)
    if args.command == "health":
        info = hermes_health()
        if args.json:
            print(json.dumps(info, indent=2))
        else:
            print("Hermes installed={0} | exe={1} | version={2}".format(
                info["installed"], info["executable"], info["version"]
            ))
        return 0 if info["installed"] else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
