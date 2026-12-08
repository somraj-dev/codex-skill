#!/usr/bin/env python3
"""CLI runner for the Marcus Phase 2 agent-agnostic task bus.

Invokable by Codex CLI, Windows Task Scheduler, or a future Hermes runtime.
"""

import argparse
import json
import os
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402


def cmd_enqueue(args):
    arg_list = shlex.split(args.args) if args.args else []
    task, created = bus.enqueue_task(
        queue_path=args.queue,
        task_type=args.task_type,
        args=arg_list,
        requester=args.requester,
        idempotency_key=args.idempotency_key,
        permissions_path=args.permissions,
    )
    if args.json:
        print(json.dumps({"created": created, "task": task}, indent=2))
    else:
        print("{0}: {1} ({2}) [{3}]".format(
            "Enqueued" if created else "Duplicate skipped",
            task["task_id"], task["task_type"], task["status"]
        ))
    return 0


def cmd_run_next(args):
    res = bus.run_next_task(
        queue_path=args.queue,
        worker_id=args.worker,
        permissions_path=args.permissions,
        timeout=args.timeout,
    )
    if res is None:
        if args.json:
            print(json.dumps({"status": "idle", "task": None}, indent=2))
        else:
            print("Queue is empty (no pending tasks).")
        return 0
    if args.json:
        print(json.dumps(res, indent=2))
    else:
        print("Task {0} ({1}) -> {2} (exit={3})".format(
            res["task_id"], res["task_type"], res["status"], res["exit_code"]
        ))
    return 0 if res["status"] == "succeeded" else 1


def cmd_status(args):
    with bus.FileLock(args.queue):
        doc = bus._read_queue(args.queue)
    tasks = doc["tasks"]
    if args.status:
        tasks = [t for t in tasks if t.get("status") == args.status]
    if args.json:
        print(json.dumps({"count": len(tasks), "tasks": tasks}, indent=2))
    else:
        print("MARCUS TASK QUEUE ({0} tasks)".format(len(tasks)))
        for t in tasks[-20:]:
            print("  {0} | {1:<20} | {2:<10} | exit={3}".format(
                t["task_id"], t["task_type"], t["status"], t["exit_code"]
            ))
    return 0


def cmd_validate_policy(args):
    perms = bus.load_permissions(args.permissions)
    ok = (not perms["live_trading"]) and (not perms["autonomous_order_execution"]) and (not perms["modify_risk_limits"])
    if args.json:
        print(json.dumps({"safe": ok, "permissions": perms}, indent=2))
    else:
        print("Policy safe={0} | live_trading={1} | autonomous_order_execution={2}".format(
            ok, perms["live_trading"], perms["autonomous_order_execution"]
        ))
    return 0 if ok else 1


def build_parser():
    p = argparse.ArgumentParser(description="Marcus Phase 2 Agent-Agnostic Task Bus Runner")
    sub = p.add_subparsers(dest="command", required=True)

    eq = sub.add_parser("enqueue")
    eq.add_argument("task_type", help="Allowlisted task type (e.g. data.overview, quant.pairs)")
    eq.add_argument("--args", default="", help="Quoted CLI arguments for the task")
    eq.add_argument("--requester", default="codex")
    eq.add_argument("--idempotency-key", default=None)
    eq.add_argument("--queue", default="trader/state/tasks.json")
    eq.add_argument("--permissions", default="agents/hermes/permissions.yaml")
    eq.add_argument("--json", action="store_true")
    eq.set_defaults(func=cmd_enqueue)

    rn = sub.add_parser("run-next")
    rn.add_argument("--worker", default="codex")
    rn.add_argument("--queue", default="trader/state/tasks.json")
    rn.add_argument("--permissions", default="agents/hermes/permissions.yaml")
    rn.add_argument("--timeout", type=int, default=60)
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(func=cmd_run_next)

    st = sub.add_parser("status")
    st.add_argument("--status", default=None)
    st.add_argument("--queue", default="trader/state/tasks.json")
    st.add_argument("--json", action="store_true")
    st.set_defaults(func=cmd_status)

    vp = sub.add_parser("validate-policy")
    vp.add_argument("--permissions", default="agents/hermes/permissions.yaml")
    vp.add_argument("--json", action="store_true")
    vp.set_defaults(func=cmd_validate_policy)
    return p


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except Exception as exc:
        print("Error: {0}".format(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
