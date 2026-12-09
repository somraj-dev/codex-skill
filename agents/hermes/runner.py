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
        priority=args.priority,
        assigned_to=args.assign,
        max_retries=args.max_retries,
        timeout_seconds=args.timeout,
    )
    if args.json:
        print(json.dumps({"created": created, "task": task}, indent=2))
    else:
        print("{0}: {1} ({2}) [{3}] owner={4} prio={5}".format(
            "Enqueued" if created else "Duplicate skipped",
            task["task_id"], task["task_type"], task["status"],
            task.get("assigned_to"), task.get("priority")
        ))
    return 0


def cmd_assign(args):
    t = bus.assign_task(args.queue, args.task_id, args.assignee)
    print(json.dumps(t, indent=2) if args.json else "Assigned {0} -> {1}".format(t["task_id"], t["assigned_to"]))
    return 0


def cmd_cancel(args):
    t = bus.cancel_task(args.queue, args.task_id, reason=args.reason)
    print(json.dumps(t, indent=2) if args.json else "Cancelled {0}".format(t["task_id"]))
    return 0


def cmd_reject(args):
    t = bus.reject_task(args.queue, args.task_id, reason=args.reason)
    print(json.dumps(t, indent=2) if args.json else "Rejected {0}".format(t["task_id"]))
    return 0


def cmd_reconcile(args):
    rec = bus.reconcile_queue(args.queue)
    if args.json:
        print(json.dumps(rec, indent=2))
    else:
        print("MARCUS RECONCILE: total={0} | status={1}".format(rec["total"], rec["by_status"]))
    return 0


def cmd_run_next(args):
    res = bus.run_next_task(
        queue_path=args.queue,
        worker_id=args.worker,
        permissions_path=args.permissions,
        timeout=args.timeout,
        match_assignee=args.match_assignee,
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
    eq.add_argument("--assign", choices=["codex", "hermes", "marcus"], default=None)
    eq.add_argument("--priority", type=int, default=5)
    eq.add_argument("--max-retries", type=int, default=1)
    eq.add_argument("--timeout", type=int, default=60)
    eq.add_argument("--idempotency-key", default=None)
    eq.add_argument("--queue", default="trader/state/tasks.json")
    eq.add_argument("--permissions", default="agents/hermes/permissions.yaml")
    eq.add_argument("--json", action="store_true")
    eq.set_defaults(func=cmd_enqueue)

    asg = sub.add_parser("assign")
    asg.add_argument("task_id")
    asg.add_argument("assignee", choices=["codex", "hermes", "marcus"])
    asg.add_argument("--queue", default="trader/state/tasks.json")
    asg.add_argument("--json", action="store_true")
    asg.set_defaults(func=cmd_assign)

    cn = sub.add_parser("cancel")
    cn.add_argument("task_id")
    cn.add_argument("--reason", default="cancelled_by_operator")
    cn.add_argument("--queue", default="trader/state/tasks.json")
    cn.add_argument("--json", action="store_true")
    cn.set_defaults(func=cmd_cancel)

    rj = sub.add_parser("reject")
    rj.add_argument("task_id")
    rj.add_argument("--reason", default="rejected_by_policy")
    rj.add_argument("--queue", default="trader/state/tasks.json")
    rj.add_argument("--json", action="store_true")
    rj.set_defaults(func=cmd_reject)

    rc = sub.add_parser("reconcile")
    rc.add_argument("--queue", default="trader/state/tasks.json")
    rc.add_argument("--json", action="store_true")
    rc.set_defaults(func=cmd_reconcile)

    rn = sub.add_parser("run-next")
    rn.add_argument("--worker", default="codex")
    rn.add_argument("--match-assignee", action="store_true")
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
