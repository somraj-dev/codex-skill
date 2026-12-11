#!/usr/bin/env python3
"""Natural-language intent router & execution planner for Marcus Phase 1.

Python 3.8+ standard-library only. Parses trading objectives into structured
execution plans, verifies repository capabilities, enforces permissions.yaml
and RESEARCH/PAPER mode boundaries, and delegates strictly to existing modules.
Never executes live orders, bypasses risk checks, or invents results.
"""

import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import intelligence  # noqa: E402
import runtime  # noqa: E402


def _subsystem_status():
    return {
        "Data Engine": os.path.isfile(os.path.join(ROOT, "trader-data", "data.py")),
        "Scanner": os.path.isfile(os.path.join(ROOT, "trader-scanner", "scan.py")),
        "NSE Scanner": os.path.isfile(os.path.join(ROOT, "trader-nse-scanner", "nse_orb.py")),
        "Quant Engine": os.path.isfile(os.path.join(ROOT, "trader-quant", "quant.py")),
        "Regime Engine": os.path.isfile(os.path.join(ROOT, "trader-regime", "regime.py")),
        "Backtest Engine": os.path.isfile(os.path.join(ROOT, "trader-backtest", "backtest.py")),
        "Risk Engine": os.path.isfile(os.path.join(ROOT, "trader-risk", "check.py")),
        "Portfolio Engine": os.path.isfile(os.path.join(ROOT, "trader-portfolio", "portfolio.py")),
        "Journal Engine": os.path.isfile(os.path.join(ROOT, "trader-journal", "journal.py")),
        "Task Bus": os.path.isfile(os.path.join(ROOT, "agents", "hermes", "bus.py")),
        "Intelligence Engine": os.path.isfile(os.path.join(ROOT, "agents", "hermes", "intelligence.py")),
    }


def _extract_symbol_hint(text):
    lower = text.lower()
    if "nifty" in lower or "nsei" in lower:
        return "^NSEI", "nse"
    if "banknifty" in lower:
        return "^NSEBANK", "nse"
    m = re.search(r"\b([A-Z]{2,6}(?:\.NS)?)\b", text)
    if m:
        sym = m.group(1)
        mkt = "nse" if sym.endswith(".NS") else "us"
        return sym, mkt
    return "SPY", "us"


def _subsystems_list(names, avail_map):
    return [{"name": n, "available": bool(avail_map.get(n, False))} for n in names]


def analyze_intent(text, mode="RESEARCH", base_dir="trader"):
    """Parse a natural-language request into a structured, capability-checked plan."""
    raw = str(text or "").strip()
    lower = raw.lower()
    avail = _subsystem_status()
    mode_up = str(mode or "RESEARCH").upper()

    # 1. Explicitly blocked / unsupported safety & GUI requests
    if any(k in lower for k in ("live trade", "live order", "real money", "enable live", "place order", "buy ", "sell ")):
        if "paper" not in lower and "show" not in lower and "summary" not in lower:
            return {
                "objective": raw,
                "intent": "unsupported_live_execution",
                "supported": False,
                "execution_mode": mode_up,
                "subsystems": _subsystems_list(["Risk Engine"], avail),
                "plan_steps": [],
                "missing_inputs": [],
                "reason": "Autonomous or live order execution is disabled by permissions.yaml (live_trading: false, autonomous_order_execution: false).",
            }

    if any(k in lower for k in ("modify risk", "change risk limit", "increase max loss", "disable risk", "bypass risk")):
        return {
            "objective": raw,
            "intent": "unsupported_risk_modification",
            "supported": False,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Risk Engine"], avail),
            "plan_steps": [],
            "missing_inputs": [],
            "reason": "Risk limit modification is disabled by permissions.yaml (modify_risk_limits: false).",
        }

    if any(k in lower for k in ("candlestick", "footprint", "volume profile", "dashboard", "web app", "gui", "browser chart")):
        return {
            "objective": raw,
            "intent": "unsupported_gui_chart",
            "supported": False,
            "execution_mode": mode_up,
            "subsystems": [],
            "plan_steps": [],
            "missing_inputs": [],
            "reason": "Marcus is strictly terminal-only; charts, footprints, volume profiles, and GUIs are not supported.",
        }

    # 2. Supported Phase 2 multi-agent end-to-end objective
    if any(k in lower for k in ("validate", "evaluate")) and any(
        k in lower for k in ("paper", "risk", "workflow", "strategy")
    ) and any(k in lower for k in ("research", "find", "opportunity", "opportunities", "momentum", "nifty", "nse")):
        sym, mkt = _extract_symbol_hint(raw)
        req_subs = ["Data Engine", "NSE Scanner" if mkt == "nse" else "Scanner", "Quant Engine", "Backtest Engine", "Risk Engine", "Task Bus"]
        return {
            "objective": raw,
            "intent": "multi_agent_objective",
            "supported": True,
            "symbol": sym,
            "market": mkt,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(req_subs, avail),
            "plan_steps": [
                "Research Agent: gather market evidence & hypothesis for {0} ({1}).".format(sym, mkt.upper()),
                "Strategy Agent: specify strategy version & run backtest.",
                "Validation Agent: audit backtest metrics, sample size & data quality.",
                "Risk Agent + trader-risk: independent review & SHA-256 policy gate.",
                "Supervisor: run paper simulation only if mode=PAPER and all checks pass.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    # 3. Supported Phase 1 intents
    if ("research" in lower or "momentum" in lower or "scan" in lower) and any(
        k in lower for k in ("strategy", "strategies", "momentum", "nifty", "nse", "signal", "setup", "stock")
    ):
        sym, mkt = _extract_symbol_hint(raw)
        req_subs = ["Data Engine", "NSE Scanner" if mkt == "nse" else "Scanner", "Quant Engine", "Backtest Engine", "Task Bus"]
        return {
            "objective": raw,
            "intent": "research_momentum",
            "supported": True,
            "symbol": sym,
            "market": mkt,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(req_subs, avail),
            "plan_steps": [
                "Verify market data & scanner availability for {0} ({1}).".format(sym, mkt.upper()),
                "Check existing strategy & backtest records in runtime state.",
                "Enqueue policy-checked quant research task on Marcus task bus.",
                "Report task reference and existing verified findings without fabricating results.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if any(k in lower for k in ("best-performing", "best performing", "top strategies", "leaderboard", "best strategy")):
        return {
            "objective": raw,
            "intent": "best_strategies",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine", "Backtest Engine"], avail),
            "plan_steps": [
                "Read recorded closed paper trades and backtest records.",
                "Compute strategy leaderboard metrics (trades, win rate, net P&L, profit factor).",
                "Flag insufficient sample sizes and missing backtests.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "risk-adjusted" in lower or ("compare" in lower and "return" in lower):
        return {
            "objective": raw,
            "intent": "risk_adjusted_comparison",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine", "Risk Engine"], avail),
            "plan_steps": [
                "Load strategy performance leaderboard.",
                "Load portfolio drawdown, VaR, and risk metrics.",
                "Present risk-adjusted comparison from recorded paper & backtest state.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "backtest" in lower:
        return {
            "objective": raw,
            "intent": "backtest_strategies",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Backtest Engine", "Intelligence Engine"], avail),
            "plan_steps": [
                "Inspect recorded backtest validation results (in-sample, OOS, walk-forward).",
                "Keep backtest metrics strictly separate from paper-trading P&L.",
                "Report verified backtests or N/A if no backtest records exist yet.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "monte carlo" in lower or "stress test" in lower or "stress-test" in lower:
        return {
            "objective": raw,
            "intent": "monte_carlo_stress",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine", "Risk Engine"], avail),
            "plan_steps": [
                "Load closed paper trades and open portfolio exposure.",
                "Run deterministic seeded Monte Carlo & hypothetical stress scenarios.",
                "Report survival rate, worst simulated drawdown, and explicit disclaimer.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "losing trade" in lower or "losses" in lower or "analyze my losing" in lower:
        return {
            "objective": raw,
            "intent": "analyze_losing_trades",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine", "Journal Engine"], avail),
            "plan_steps": [
                "Load deduplicated closed paper trades from paper_sim_ledger.json.",
                "Filter trades with negative net realized P&L.",
                "Summarize loss count, total realized loss, fees, and strategy/agent attribution.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "paper trade" in lower or ("show" in lower and "trades" in lower):
        return {
            "objective": raw,
            "intent": "paper_trades",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine"], avail),
            "plan_steps": [
                "Read paper_sim_ledger.json and paper_sim_portfolio.json.",
                "Separate closed trades, open positions, and rejected opportunities.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "portfolio risk" in lower or ("check" in lower and "risk" in lower):
        return {
            "objective": raw,
            "intent": "portfolio_risk",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Risk Engine", "Intelligence Engine"], avail),
            "plan_steps": [
                "Compute gross/net exposure, max drawdown, and position concentration.",
                "Read risk-check violations from trader/state/risk.json.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "what the agents are doing" in lower or ("agent" in lower and any(k in lower for k in ("doing", "status", "activity", "show"))):
        return {
            "objective": raw,
            "intent": "agents_activity",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Task Bus", "Intelligence Engine"], avail),
            "plan_steps": [
                "Inspect Marcus task queue (tasks.json), telemetry, and journal.",
                "Summarize Hermes, Codex, and Marcus task activity.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "performance" in lower or "p&l" in lower or "pnl" in lower or "report" in lower:
        return {
            "objective": raw,
            "intent": "performance",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine"], avail),
            "plan_steps": [
                "Compute realized P&L, unrealized P&L, win rate, profit factor, and drawdown.",
                "Break down results by side, strategy, and agent.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "portfolio" in lower:
        return {
            "objective": raw,
            "intent": "portfolio_overview",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Intelligence Engine", "Portfolio Engine"], avail),
            "plan_steps": [
                "Read paper_sim_portfolio.json and current mark prices.",
                "Display equity, cash balance, invested value, and open positions.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    if "journal" in lower:
        return {
            "objective": raw,
            "intent": "journal_view",
            "supported": True,
            "execution_mode": mode_up,
            "subsystems": _subsystems_list(["Journal Engine", "Intelligence Engine"], avail),
            "plan_steps": [
                "Read trader/state/journal.json.",
                "Summarize recorded stages and recent journal entries.",
            ],
            "missing_inputs": [],
            "reason": None,
        }

    return {
        "objective": raw,
        "intent": "unsupported",
        "supported": False,
        "execution_mode": mode_up,
        "subsystems": [],
        "plan_steps": [],
        "missing_inputs": [],
        "reason": "No verified Marcus Phase 1 handler matches this request. Type /help for supported commands.",
    }


def execute_intent(plan, base_dir="trader", permissions_path="agents/hermes/permissions.yaml"):
    """Execute a validated Phase 1 plan using existing read-only/bus interfaces."""
    if not plan.get("supported"):
        return {
            "ok": False,
            "supported": False,
            "intent": plan.get("intent", "unsupported"),
            "message": "[UNSUPPORTED] This operation is not currently implemented.",
            "reason": plan.get("reason") or "Unsupported request.",
            "data": None,
            "task_ref": None,
        }

    # Verify permissions.yaml remains intact before any bus/analytics action
    perms = bus.load_permissions(permissions_path)
    if perms.get("live_trading") or perms.get("autonomous_order_execution"):
        raise PermissionError("Refusing execution: permissions.yaml has unsafe live/autonomous flags.")

    paths = intelligence.default_paths(base_dir)
    intent = plan["intent"]

    if intent == "multi_agent_objective":
        sym = plan.get("symbol", "SPY")
        mkt = plan.get("market", "us")
        mode_up = plan.get("execution_mode", "RESEARCH")
        wf = runtime.execute_objective_workflow(
            plan["objective"],
            symbols=[sym],
            market=mkt,
            mode=mode_up,
            base_dir=base_dir,
            permissions_path=permissions_path,
            allow_paper_execution=(mode_up == "PAPER"),
        )
        tasks = wf.get("tasks") or []
        first_tid = tasks[0]["task_id"] if tasks else wf.get("objective_id", "OBJ")
        return {
            "ok": True,
            "supported": True,
            "intent": intent,
            "message": "Objective {0} finished with status {1}.".format(wf.get("objective_id"), wf.get("status")),
            "data": wf,
            "task_ref": {
                "task_id": first_tid,
                "label": "objective {0}".format(sym),
                "status": "completed" if wf.get("ok") else "failed",
            },
        }

    if intent == "research_momentum":
        sym = plan.get("symbol", "SPY")
        mkt = plan.get("market", "us")
        q_path = paths["tasks"]
        task_type = "quant.signal"
        task_args = ["--symbol", sym, "--market", mkt]
        task, created = bus.enqueue_task(
            queue_path=q_path,
            task_type=task_type,
            args=task_args,
            requester="marcus",
            idempotency_key="nl_research_{0}_{1}".format(mkt, sym.replace("^", "")),
            permissions_path=permissions_path,
            priority=5,
            assigned_to=bus.default_assignee(task_type),
        )
        bt = intelligence.build_backtest_report(paths)
        return {
            "ok": True,
            "supported": True,
            "intent": intent,
            "message": "{0} research task {1} ({2} for {3}).".format(
                "Enqueued" if created else "Reused existing", task["task_id"], task_type, sym
            ),
            "data": {
                "task": task,
                "created": created,
                "existing_backtests": bt,
            },
            "task_ref": {
                "task_id": task["task_id"],
                "label": "{0} {1}".format(task_type, sym),
                "status": task["status"],
            },
        }

    if intent == "best_strategies":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_strategies_performance(paths), "task_ref": None}
    if intent == "backtest_strategies":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_backtest_report(paths), "task_ref": None}
    if intent == "risk_adjusted_comparison":
        return {
            "ok": True,
            "supported": True,
            "intent": intent,
            "data": {
                "strategies": intelligence.build_strategies_performance(paths),
                "risk": intelligence.build_risk_report(paths),
            },
            "task_ref": None,
        }
    if intent == "monte_carlo_stress":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_stress_test_report(paths), "task_ref": None}
    if intent == "performance":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_performance(paths), "task_ref": None}
    if intent == "paper_trades":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_trades_summary(paths), "task_ref": None}
    if intent == "analyze_losing_trades":
        tr = intelligence.build_trades_summary(paths)
        losers = [t for t in tr["closed_trades"] if float(t.get("realized_pnl") or 0) < 0]
        total_loss = round(sum(float(t.get("realized_pnl") or 0) for t in losers), 2)
        return {
            "ok": True,
            "supported": True,
            "intent": intent,
            "data": {
                "account_mode": "PAPER",
                "losing_trades_count": len(losers),
                "total_realized_loss": total_loss,
                "losing_trades": losers,
            },
            "task_ref": None,
        }
    if intent == "portfolio_risk":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_risk_report(paths), "task_ref": None}
    if intent == "agents_activity":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_agents_activity(paths), "task_ref": None}
    if intent == "portfolio_overview":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_portfolio_view(paths), "task_ref": None}
    if intent == "journal_view":
        return {"ok": True, "supported": True, "intent": intent, "data": intelligence.build_journal_view(paths), "task_ref": None}

    return {
        "ok": False,
        "supported": False,
        "intent": intent,
        "message": "[UNSUPPORTED] This operation is not currently implemented.",
        "reason": "No executor available.",
        "data": None,
        "task_ref": None,
    }
