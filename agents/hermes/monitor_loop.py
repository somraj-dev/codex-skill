#!/usr/bin/env python3
"""Continuous monitoring, scheduling & structured telemetry for Marcus Phase 5.

Python 3.8+ standard-library only. Validates every scheduled task against
agents/hermes/permissions.yaml, runs cycles through bus.py (with FileLock),
and emits structured JSONL telemetry to trader/state/marcus_telemetry.jsonl.
"""

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import hermes_bridge  # noqa: E402
import orchestrator  # noqa: E402
import paper_sim  # noqa: E402


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def load_schedule(schedule_path, permissions_path="agents/hermes/permissions.yaml"):
    """Load and policy-validate every task in a Marcus schedule JSON."""
    with open(schedule_path, "r", encoding="utf-8") as fh:
        doc = json.load(fh)
    perms = bus.load_permissions(permissions_path)
    tasks = doc.get("tasks") or []
    for t in tasks:
        if t.get("enabled", True):
            bus.validate_task_policy(t.get("task_type"), perms)
    return doc


def _append_telemetry(telemetry_path, event):
    parent = os.path.dirname(telemetry_path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with bus.FileLock(telemetry_path):
        with open(telemetry_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(event, separators=(",", ":")) + "\n")


def run_cycle(
    schedule_path="agents/hermes/schedules/default_paper_schedule.json",
    queue_path="trader/state/tasks.json",
    permissions_path="agents/hermes/permissions.yaml",
    telemetry_path="trader/state/marcus_telemetry.jsonl",
    portfolio_path="trader/state/paper_sim_portfolio.json",
    last_run_map=None,
    now_mono=None,
):
    """Execute one monitoring cycle for all due scheduled tasks."""
    t_start = time.perf_counter()
    now_m = now_mono if now_mono is not None else time.monotonic()
    last_runs = last_run_map if last_run_map is not None else {}

    sched = load_schedule(schedule_path, permissions_path=permissions_path)
    due = []
    for item in sched.get("tasks") or []:
        if not item.get("enabled", True):
            continue
        name = item.get("name") or item["task_type"]
        every = float(item.get("every_seconds", 300))
        prev = last_runs.get(name)
        if prev is None or (now_m - prev) >= every:
            due.append((name, item))

    ran = []
    succeeded = 0
    failed = 0
    for name, item in due:
        task, _ = bus.enqueue_task(
            queue_path=queue_path,
            task_type=item["task_type"],
            args=item.get("args") or [],
            requester="marcus_monitor",
            permissions_path=permissions_path,
        )
        res = bus.run_next_task(queue_path=queue_path, worker_id="marcus_monitor", permissions_path=permissions_path)
        last_runs[name] = now_m
        if res and res.get("status") == "succeeded":
            succeeded += 1
        else:
            failed += 1
        ran.append({
            "name": name,
            "task_type": item["task_type"],
            "status": (res or {}).get("status", "unknown"),
            "exit_code": (res or {}).get("exit_code"),
        })

    pf = paper_sim._init_portfolio(portfolio_path)
    hermes_exe = hermes_bridge.find_hermes_binary()
    q_rec = bus.reconcile_queue(queue_path)
    elapsed_ms = round((time.perf_counter() - t_start) * 1000.0, 2)
    event = {
        "timestamp": _utc_iso(),
        "mode": "PAPER_AND_RESEARCH_ONLY",
        "tasks_executed": len(ran),
        "succeeded": succeeded,
        "failed": failed,
        "latency_ms": elapsed_ms,
        "paper_cash": pf["cash"],
        "paper_open_positions": len(pf["positions"]),
        "hermes_installed": bool(hermes_exe),
        "queue_totals": q_rec["by_status"],
        "details": ran,
    }
    _append_telemetry(telemetry_path, event)
    return event


def summarize_telemetry(telemetry_path="trader/state/marcus_telemetry.jsonl", limit=20):
    if not os.path.isfile(telemetry_path):
        return {"cycles": 0, "total_tasks": 0, "succeeded": 0, "failed": 0, "recent": []}
    events = []
    with open(telemetry_path, "r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                events.append(json.loads(line))
    recent = events[-limit:]
    return {
        "cycles": len(events),
        "total_tasks": sum(e.get("tasks_executed", 0) for e in events),
        "succeeded": sum(e.get("succeeded", 0) for e in events),
        "failed": sum(e.get("failed", 0) for e in events),
        "recent": recent,
    }


def cmd_run(args):
    last_runs = {}
    cycles = 0
    last_event = None
    while True:
        last_event = run_cycle(
            schedule_path=args.schedule,
            queue_path=args.queue,
            permissions_path=args.permissions,
            telemetry_path=args.telemetry,
            portfolio_path=args.portfolio,
            last_run_map=last_runs,
        )
        cycles += 1
        if args.json:
            print(json.dumps(last_event, indent=2))
        else:
            print("MARCUS CYCLE #{0}: tasks={1} ok={2} fail={3} ({4} ms) | paper_cash={5:.2f}".format(
                cycles, last_event["tasks_executed"], last_event["succeeded"],
                last_event["failed"], last_event["latency_ms"], last_event["paper_cash"]
            ))
        if args.once or (args.max_cycles and cycles >= args.max_cycles):
            break
        time.sleep(args.interval)
    return 0 if (last_event and last_event["failed"] == 0) else 1


def cmd_summary(args):
    s = summarize_telemetry(args.telemetry, limit=args.limit)
    if args.json:
        print(json.dumps(s, indent=2))
    else:
        print("MARCUS TELEMETRY SUMMARY: cycles={0} tasks={1} ok={2} fail={3}".format(
            s["cycles"], s["total_tasks"], s["succeeded"], s["failed"]
        ))
    return 0


def cmd_daily_summary(args):
    rep = orchestrator.shadow_trial_report(telemetry_path=args.telemetry)
    if args.json:
        print(json.dumps(rep, indent=2))
    else:
        print("MARCUS DAILY SUMMARY: uptime_cycles={0} tasks={1} fills={2} equity={3:.2f}".format(
            rep["system_uptime_cycles"], rep["research_tasks_generated"],
            rep["paper_orders_simulated"], rep["portfolio_performance"]["equity"]
        ))
    return 0


def build_parser():
    p = argparse.ArgumentParser(description="Marcus Phase 5 Monitoring & Telemetry")
    sub = p.add_subparsers(dest="command", required=True)

    rn = sub.add_parser("run")
    rn.add_argument("--schedule", default="agents/hermes/schedules/default_paper_schedule.json")
    rn.add_argument("--queue", default="trader/state/tasks.json")
    rn.add_argument("--permissions", default="agents/hermes/permissions.yaml")
    rn.add_argument("--telemetry", default="trader/state/marcus_telemetry.jsonl")
    rn.add_argument("--portfolio", default="trader/state/paper_sim_portfolio.json")
    rn.add_argument("--once", action="store_true")
    rn.add_argument("--max-cycles", type=int, default=1)
    rn.add_argument("--interval", type=int, default=60)
    rn.add_argument("--json", action="store_true")
    rn.set_defaults(func=cmd_run)

    sm = sub.add_parser("summary")
    sm.add_argument("--telemetry", default="trader/state/marcus_telemetry.jsonl")
    sm.add_argument("--limit", type=int, default=20)
    sm.add_argument("--json", action="store_true")
    sm.set_defaults(func=cmd_summary)

    ds = sub.add_parser("daily-summary")
    ds.add_argument("--telemetry", default="trader/state/marcus_telemetry.jsonl")
    ds.add_argument("--json", action="store_true")
    ds.set_defaults(func=cmd_daily_summary)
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
