#!/usr/bin/env python3
"""MARCUS Phase 9 Hermes Agent Supervisor & Persistent Multi-Agent Runtime.

Python 3.8+ standard-library only.
Connects MARCUS CLI / Runtime -> Hermes Agent Supervisor -> 7 Specialized Agents
-> MARCUS Task Bus (`bus.py`) -> Existing Trading Engines & Skills.

Provides:
- Persistent Hermes session & research memory
- Real task submission, async worker execution, status tracking, timeouts, recovery
- Auditable agent handoffs (including Hermes -> Codex Engineering Agent handoff)
- Strict permissions.yaml enforcement (fail-closed)
"""

import json
import os
import sys
import threading
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import integrations  # noqa: E402
import llm_runtime  # noqa: E402
import registry as agent_registry  # noqa: E402

UTC = timezone.utc

SUPERVISOR_AGENTS = {
    "codex_engineering_agent": {
        "role": "Codex Engineering Agent",
        "registry_id": "supervisor_agent",
        "backend": "codex_cli",
        "permissions": ["read_market_data"],
        "timeout_seconds": 60,
    },
    "quantitative_research_agent": {
        "role": "Quantitative Research Agent",
        "registry_id": "research_agent",
        "backend": "trader-quant/quant.py",
        "permissions": ["read_market_data", "run_quant_research"],
        "timeout_seconds": 60,
    },
    "market_intelligence_agent": {
        "role": "Market Intelligence Agent",
        "registry_id": "research_agent",
        "backend": "trader-scanner/scan.py",
        "permissions": ["read_market_data"],
        "timeout_seconds": 60,
    },
    "strategy_development_agent": {
        "role": "Strategy Development Agent",
        "registry_id": "strategy_agent",
        "backend": "trader-backtest/backtest.py",
        "permissions": ["read_market_data", "run_backtests", "run_quant_research"],
        "timeout_seconds": 90,
    },
    "risk_analysis_agent": {
        "role": "Risk Analysis Agent",
        "registry_id": "risk_agent",
        "backend": "trader-risk/check.py",
        "permissions": ["read_market_data"],
        "timeout_seconds": 45,
    },
    "portfolio_analysis_agent": {
        "role": "Portfolio Analysis Agent",
        "registry_id": "performance_audit_agent",
        "backend": "trader-portfolio/portfolio.py",
        "permissions": ["read_market_data", "write_journal_and_logs"],
        "timeout_seconds": 45,
    },
    "data_validation_agent": {
        "role": "Data Validation Agent",
        "registry_id": "validation_agent",
        "backend": "trader-data/data.py",
        "permissions": ["read_market_data"],
        "timeout_seconds": 45,
    },
}


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _append_jsonl(path, record):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2, ensure_ascii=False)


class HermesSupervisor(object):
    """Persistent Hermes Agent Supervisor managing MARCUS agents, bus tasks, and memory."""

    def __init__(self, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", repo_root=ROOT):
        self.base_dir = base_dir
        self.permissions_path = permissions_path
        self.repo_root = repo_root
        self.queue_path = os.path.join(base_dir, "state", "tasks.json")
        self.audit_path = os.path.join(base_dir, "state", "audit.jsonl")
        self.handoffs_path = os.path.join(base_dir, "state", "handoffs.jsonl")
        self.memory_path = os.path.join(base_dir, "state", "research_memory.json")
        self._async_threads = {}
        self._async_results = {}
        self._lock = threading.Lock()
        self._research_memory = None
        self._orchestrator = None
        self._task_registry = None

    def get_task_registry(self):
        if self._task_registry is None:
            from task_lifecycle import PersistentTaskRegistry
            self._task_registry = PersistentTaskRegistry(base_dir=self.base_dir)
        return self._task_registry

    def get_research_memory(self):
        if self._research_memory is None:
            from research_memory import ResearchMemoryStore
            self._research_memory = ResearchMemoryStore(base_dir=self.base_dir)
        return self._research_memory

    def get_orchestrator(self):
        if self._orchestrator is None:
            from research_orchestrator import ResearchOrchestrator
            self._orchestrator = ResearchOrchestrator(
                base_dir=self.base_dir,
                permissions_path=self.permissions_path,
                handoff_fn=self.record_handoff,
            )
        return self._orchestrator

    def run_multi_agent_research(self, objective, symbols=None, market="us", strategy="momentum_breakout", offline_bars_map=None, agent_overrides=None, priority=5, max_retries=1, resume_task_id=None, idempotency_key=None):
        ok, err = self.check_permissions(["read_market_data", "run_quant_research", "run_backtests"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        orch = self.get_orchestrator()
        res = orch.run_investigation(
            objective=objective,
            symbols=symbols,
            market=market,
            strategy=strategy,
            offline_bars_map=offline_bars_map,
            agent_overrides=agent_overrides,
            priority=priority,
            max_retries=max_retries,
            resume_task_id=resume_task_id,
            idempotency_key=idempotency_key,
        )
        res["ok"] = res.get("status") not in ("FAILED", "CANCELLED", "BLOCKED")
        return res

    def submit_research_task(self, objective, symbols=None, market="us", strategy="momentum_breakout", idempotency_key=None, max_retries=1, execute=True, offline_bars_map=None):
        ok, err = self.check_permissions(["read_market_data", "run_quant_research", "run_backtests"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        if not execute:
            rec, created = self.get_task_registry().create_task(
                task_type="research.investigation",
                operation=str(objective or ""),
                idempotency_key=idempotency_key,
                max_retries=max_retries,
                metadata={"symbols": list(symbols or []), "market": market, "strategy": strategy},
            )
            if created and rec.get("status") == "CREATED":
                rec = self.get_task_registry().transition(rec["task_id"], "QUEUED", step="queued", note="Queued without immediate execution")
            return {"ok": True, "task": rec, "created": created, "executed": False}
        return self.run_multi_agent_research(
            objective=objective, symbols=symbols, market=market, strategy=strategy,
            offline_bars_map=offline_bars_map, max_retries=max_retries, idempotency_key=idempotency_key,
        )

    def cancel_research_task(self, task_id, reason="Cancelled by user"):
        r1 = self.get_task_registry().request_cancel(task_id, reason=reason)
        r2 = self.get_orchestrator().cancel_task(task_id, reason=reason)
        return r1 if r1.get("ok") else r2

    def get_research_task(self, task_id):
        return self.get_task_registry().get_task(task_id) or self.get_orchestrator().get_task(task_id)

    def get_task_history(self, task_id):
        t = self.get_research_task(task_id)
        if not t:
            return None
        return t.get("history") or t.get("execution_history") or []

    def list_research_tasks(self, status=None, task_type=None, since=None, until=None, limit=20):
        reg_tasks = self.get_task_registry().list_tasks(status=status, task_type=task_type, since=since, until=until, limit=limit)
        if reg_tasks:
            return reg_tasks
        return self.get_orchestrator().list_tasks(limit=limit)

    def supervisor_status(self, runner_fn=None):
        hc = self.health_check(runner_fn=runner_fn)
        tasks = self.list_research_tasks(limit=100)
        interrupted = self.get_task_registry().discover_interrupted_tasks()
        by_status = {}
        for t in tasks:
            st = t.get("status", "UNKNOWN")
            by_status[st] = by_status.get(st, 0) + 1
        hc["tasks_total"] = len(tasks)
        hc["tasks_by_status"] = by_status
        hc["interrupted_count"] = len(interrupted)
        return hc

    def recover_interrupted_tasks(self, execute=False, offline_bars_map=None):
        ok, err = self.check_permissions(["read_market_data"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        reg = self.get_task_registry()
        interrupted = reg.discover_interrupted_tasks()
        recovered = []
        marked_failed = []
        for item in interrupted:
            t = item["task"]
            tid = t["task_id"]
            if not item["recoverable"]:
                reg.transition(
                    tid, "FAILED", step="recovery",
                    note="Unrecoverable: {0}".format(item["reason"]),
                    error_class="CORRUPT_CHECKPOINT" if "corrupt" in item["reason"].lower() else "INTERRUPTED",
                    failure_reason=item["reason"],
                )
                marked_failed.append({"task_id": tid, "reason": item["reason"]})
            else:
                if execute:
                    meta = t.get("metadata") or {}
                    res = self.run_multi_agent_research(
                        objective=t.get("operation"),
                        symbols=meta.get("symbols"),
                        market=meta.get("market", "us"),
                        strategy=meta.get("strategy", "momentum_breakout"),
                        offline_bars_map=offline_bars_map,
                        resume_task_id=tid,
                    )
                    recovered.append({"task_id": tid, "status": res.get("status"), "resumed": True})
                else:
                    recovered.append({"task_id": tid, "status": t.get("status"), "resumed": False, "ready_to_resume": True})
        return {"ok": True, "discovered": len(interrupted), "recovered": recovered, "marked_failed": marked_failed}

    def check_permissions(self, required_perms=None):
        """Fail-closed permissions check against permissions.yaml."""
        if not self.permissions_path or not os.path.isfile(self.permissions_path):
            return False, "Missing permissions.yaml"
        try:
            perms = bus.load_permissions(self.permissions_path)
        except Exception as exc:
            return False, "Malformed permissions.yaml: {0}".format(exc)
        if perms.get("live_trading") or perms.get("autonomous_order_execution") or perms.get("modify_risk_limits"):
            return False, "Safety invariant violated in permissions.yaml"
        for p in (required_perms or []):
            if not perms.get(p, False):
                return False, "Permission denied: {0}".format(p)
        return True, None

    def record_handoff(self, from_agent, to_agent, objective, task_id=None, status="DISPATCHED", details=None):
        entry = {
            "handoff_id": "HO-{0}".format(uuid.uuid4().hex[:10].upper()),
            "timestamp": _utc_iso(),
            "from_agent": from_agent,
            "to_agent": to_agent,
            "objective": objective,
            "task_id": task_id,
            "status": status,
            "details": details or {},
        }
        _append_jsonl(self.handoffs_path, entry)
        return entry

    def save_research_memory(self, key, value, source_agent="hermes_supervisor"):
        mem = _read_json(self.memory_path, {"entries": {}, "updated_at": None})
        if not isinstance(mem, dict):
            mem = {"entries": {}}
        mem.setdefault("entries", {})[str(key)] = {
            "value": value,
            "source_agent": source_agent,
            "updated_at": _utc_iso(),
        }
        mem["updated_at"] = _utc_iso()
        _write_json(self.memory_path, mem)
        return mem["entries"][str(key)]

    def load_research_memory(self, key=None):
        mem = _read_json(self.memory_path, {"entries": {}, "updated_at": None})
        if key is None:
            return mem
        return (mem.get("entries") or {}).get(str(key))

    def health_check(self, runner_fn=None):
        """Return truthful supervisor, Hermes, Codex, LLM, and agent health."""
        hermes_st = integrations.probe_hermes_status(repo_root=self.repo_root, runner_fn=runner_fn)
        codex_st = integrations.probe_codex_status(repo_root=self.repo_root, runner_fn=runner_fn)
        llm_st = llm_runtime.probe_llm_providers(repo_root=self.repo_root, runner_fn=runner_fn)
        reg_agents = agent_registry.list_agents(permissions_path=self.permissions_path)
        perms_ok, perms_err = self.check_permissions([])

        agent_map = {}
        for aid, meta in SUPERVISOR_AGENTS.items():
            reg_id = meta["registry_id"]
            reg_match = next((a for a in reg_agents if a["agent_id"] == reg_id), None)
            if meta["backend"] == "codex_cli":
                avail = "AVAILABLE" if codex_st.get("installed") else "UNAVAILABLE"
            else:
                avail = reg_match.get("availability", "UNAVAILABLE") if reg_match else "UNAVAILABLE"
            agent_map[aid] = {
                "agent_id": aid,
                "role": meta["role"],
                "registry_id": reg_id,
                "backend": meta["backend"],
                "availability": avail,
                "timeout_seconds": meta["timeout_seconds"],
            }

        return {
            "supervisor": "hermes_supervisor",
            "checked_at": _utc_iso(),
            "permissions_ok": perms_ok,
            "permissions_error": perms_err,
            "hermes": hermes_st,
            "codex": codex_st,
            "llm": llm_st,
            "agents": agent_map,
            "available_agents": sum(1 for a in agent_map.values() if a["availability"] == "AVAILABLE"),
            "total_agents": len(agent_map),
        }

    def submit_bus_task(self, task_type, args=None, requester="hermes", session_id=None, priority=5, execute=True):
        """Submit a task to the MARCUS Task Bus and optionally execute it immediately."""
        ok, err = self.check_permissions(["read_market_data"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        task, _created = bus.enqueue_task(
            queue_path=self.queue_path,
            task_type=task_type,
            args=list(args or []),
            requester=requester,
            permissions_path=self.permissions_path,
            priority=priority,
            assigned_to=bus.default_assignee(task_type),
            session_id=session_id,
        )
        self.record_handoff("hermes_supervisor", task.get("assigned_to") or "task_bus", task_type, task_id=task["task_id"], status="ENQUEUED")
        if not execute:
            return {"ok": True, "task": task, "executed": False}
        res = bus.execute_task(
            task,
            permissions_path=self.permissions_path,
            repo_root=self.repo_root,
        )
        self.record_handoff(
            "hermes_supervisor",
            task.get("assigned_to") or "task_bus",
            task_type,
            task_id=task["task_id"],
            status="COMPLETED" if res.get("status") in ("succeeded", "completed") else "FAILED",
            details={"returncode": res.get("returncode")},
        )
        return {"ok": res.get("status") in ("succeeded", "completed"), "task": res, "executed": True}

    def submit_async_task(self, task_type, args=None, requester="hermes", session_id=None):
        """Submit a task and execute it asynchronously in a background thread."""
        enq = self.submit_bus_task(task_type, args=args, requester=requester, session_id=session_id, execute=False)
        if not enq.get("ok"):
            return enq
        task = enq["task"]
        tid = task["task_id"]

        def _worker():
            res = bus.execute_task(
                task,
                permissions_path=self.permissions_path,
                repo_root=self.repo_root,
            )
            with self._lock:
                self._async_results[tid] = res

        t = threading.Thread(target=_worker, daemon=True)
        with self._lock:
            self._async_threads[tid] = t
        t.start()
        return {"ok": True, "task_id": tid, "status": "RUNNING_ASYNC"}

    def wait_task(self, task_id, timeout=30.0):
        with self._lock:
            t = self._async_threads.get(task_id)
        if t is not None:
            t.join(timeout=timeout)
        with self._lock:
            if task_id in self._async_results:
                return self._async_results[task_id]
        q = bus._read_queue(self.queue_path)
        for item in q.get("tasks", []):
            if item.get("task_id") == task_id:
                return item
        return None

    def delegate_to_codex(self, prompt, timeout=60, stream_callback=None):
        """Execute a bounded read-only engineering/research handoff to Codex CLI."""
        ok, err = self.check_permissions(["read_market_data"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}
        ho = self.record_handoff("hermes_supervisor", "codex_engineering_agent", prompt[:160], status="DISPATCHED")
        res = llm_runtime._infer_via_codex(
            prompt,
            system_prompt=(
                "You are the Codex Engineering Agent inside MARCUS. "
                "Operate strictly read-only. Never modify risk limits or execute live trades."
            ),
            stream_callback=stream_callback,
            timeout=timeout,
            repo_root=self.repo_root,
        )
        self.record_handoff(
            "hermes_supervisor",
            "codex_engineering_agent",
            prompt[:160],
            task_id=ho["handoff_id"],
            status="COMPLETED" if res.get("ok") else "FAILED",
            details={"model": res.get("model"), "error": res.get("error")},
        )
        return res

    def run_research_workflow(self, objective, symbols=None, strategy="momentum_breakout", offline_bars_map=None):
        """Execute full multi-agent quantitative research workflow using real engines and data."""
        ok, err = self.check_permissions(["read_market_data", "run_quant_research", "run_backtests"])
        if not ok:
            return {"ok": False, "status": "BLOCKED", "error": err}

        import market_data
        import phase4_regime as p4_reg
        import phase4_risk as p4_risk
        bt_dir = os.path.join(self.repo_root, "trader-backtest")
        qt_dir = os.path.join(self.repo_root, "trader-quant")
        for p in (bt_dir, qt_dir):
            if p not in sys.path:
                sys.path.insert(0, p)
        import backtest as bt_mod
        import quant as quant_mod

        obj_str = str(objective or "NSE momentum research").strip()
        is_nse = ("nse" in obj_str.lower()) or ("india" in obj_str.lower()) or ("nifty" in obj_str.lower())
        universe = list(symbols or (["RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"] if is_nse else ["SPY", "QQQ", "AAPL", "MSFT"]))
        market_name = "nse" if is_nse else "us"
        run_id = "RES-{0}".format(uuid.uuid4().hex[:8].upper())

        self.record_handoff("hermes_supervisor", "market_intelligence_agent", "Universe selection: {0}".format(", ".join(universe)), task_id=run_id, status="COMPLETED")

        reg = market_data.ProviderRegistry(base_dir=self.base_dir)
        data_results = {}
        for raw_sym in universe:
            sym = market_data.normalize_market_symbol(raw_sym)
            if offline_bars_map and sym in offline_bars_map:
                data_results[sym] = {
                    "ok": True,
                    "provider": "offline_fixture",
                    "data_status": "HISTORICAL",
                    "timestamp": _utc_iso(),
                    "bars": offline_bars_map[sym],
                    "quality": {"status": "VALID", "bar_count": len(offline_bars_map[sym])},
                }
            else:
                data_results[sym] = reg.get_ohlcv(sym, timeframe="1d", range_str="6mo")

        self.record_handoff("hermes_supervisor", "data_validation_agent", "Validate OHLCV series", task_id=run_id, status="COMPLETED")

        valid_syms = [s for s, d in data_results.items() if d.get("ok") and len(d.get("bars") or []) >= 30]
        if not valid_syms:
            return {
                "ok": False,
                "run_id": run_id,
                "objective": obj_str,
                "status": "NO_VALID_DATA",
                "error": "No symbols had >=30 validated bars.",
            }

        analyses = []
        eq_curves = {}
        for sym in valid_syms:
            d = data_results[sym]
            bars = d["bars"]
            regime_res = p4_reg.analyze_regime(bars, symbol=sym, trend_window=20, slow_window=20, vol_window=20)
            closes = [float(b["close"]) for b in bars if b.get("close") is not None]
            rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
            ewma_vol = quant_mod.ewma_volatility(rets) if len(rets) >= 5 else None
            bt_res = bt_mod.run_backtest_on_bars(
                bars, sym, market_name, "1d",
                strategy=strategy,
                params={"lookback": 15, "exit_lookback": 7} if strategy == "momentum_breakout" else {},
                assumptions={"commission_per_trade": 1.0, "slippage_bps": 5.0},
            )
            metrics = bt_res.get("metrics") or {}
            eq_curves[sym] = [pt.get("equity") for pt in (bt_res.get("equity_curve") or []) if pt.get("equity") is not None]
            analyses.append({
                "symbol": sym,
                "provider": d.get("provider"),
                "data_status": d.get("data_status"),
                "bars_count": len(bars),
                "regime": regime_res.get("current_regime"),
                "ewma_vol": round(ewma_vol, 4) if ewma_vol is not None else None,
                "total_return_pct": metrics.get("total_return_pct"),
                "sharpe_ratio": metrics.get("sharpe_ratio"),
                "max_drawdown_pct": metrics.get("max_drawdown_pct"),
                "trades": metrics.get("trade_count") if metrics.get("trade_count") is not None else metrics.get("total_trades"),
            })

        self.record_handoff("hermes_supervisor", "strategy_development_agent", "Executed {0} backtests".format(len(analyses)), task_id=run_id, status="COMPLETED")

        w = round(1.0 / len(valid_syms), 6)
        weights = {s: w for s in valid_syms}
        lead_curve = eq_curves.get(valid_syms[0]) or []
        risk_res = p4_risk.analyze_portfolio_risk(weights=weights, weight_kind="target_weights", equity_curve=lead_curve if len(lead_curve) >= 2 else None)
        self.record_handoff("hermes_supervisor", "risk_analysis_agent", "Portfolio & drawdown review", task_id=run_id, status="COMPLETED")

        # Critic / validation review
        critic_notes = []
        for a in analyses:
            if (a.get("trades") or 0) < 5:
                critic_notes.append("{0}: low sample size ({1} trades)".format(a["symbol"], a.get("trades")))
            if (a.get("max_drawdown_pct") or 0.0) > 15.0:
                critic_notes.append("{0}: elevated drawdown ({1}%)".format(a["symbol"], a.get("max_drawdown_pct")))
        if not critic_notes:
            critic_notes.append("Sample size and drawdown within baseline bounds (still subject to regime shifts).")

        report = {
            "ok": True,
            "run_id": run_id,
            "objective": obj_str,
            "market": market_name,
            "strategy": strategy,
            "universe": valid_syms,
            "assumptions": {"commission_per_trade": 1.0, "slippage_bps": 5.0},
            "timestamp": _utc_iso(),
            "analyses": analyses,
            "portfolio_risk": risk_res,
            "critic_review": critic_notes,
            "limitations": [
                "Historical daily OHLCV (delayed public Yahoo Finance or offline fixture)",
                "No intraday microstructure or L2 orderbook modeling",
                "Paper/research only (live_trading: false)",
            ],
        }
        self.save_research_memory(run_id, report, source_agent="hermes_supervisor")
        return report
