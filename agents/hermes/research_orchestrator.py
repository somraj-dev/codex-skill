#!/usr/bin/env python3
"""Multi-Agent Research Intelligence Orchestrator for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Coordinates the 9 specialist research agents with real concurrent execution
(ThreadPoolExecutor), dependency tracking, timeouts, failure handling,
contradiction detection, escalation, and persistent research memory storage.
"""

import concurrent.futures
import json
import os
import sys
import threading
import time
import uuid
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (
    HERE,
    os.path.join(ROOT, "trader-quant"),
    os.path.join(ROOT, "trader-backtest"),
    os.path.join(ROOT, "trader-regime"),
    os.path.join(ROOT, "trader-portfolio"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import bus  # noqa: E402
import market_data  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
from research_memory import ResearchMemoryStore  # noqa: E402
from research_models import utc_iso  # noqa: E402
from task_lifecycle import (  # noqa: E402
    PersistentTaskRegistry,
    RetryPolicy,
    build_checkpoint,
    classify_error,
    validate_checkpoint,
)

UTC = timezone.utc

TASK_LIFECYCLE_STATES = (
    "CREATED",
    "PLANNING",
    "RUNNING",
    "VALIDATING",
    "SYNTHESIZING",
    "COMPLETED",
    "FAILED",
    "CANCELLED",
    "WAITING_FOR_INPUT",
    "WAITING_FOR_PROVIDER",
    "PARTIALLY_COMPLETED",
)

SPECIALIST_AGENTS = {
    "market_intelligence_agent": {
        "name": "Market Intelligence Agent",
        "responsibility": "Analyzes market breadth, session status, news/catalysts, and symbol universe.",
        "tools": ["trader-scanner/scan.py", "trader-news/news.py", "market_data.ProviderRegistry"],
        "data_dependencies": ["market_data", "news_rss"],
        "input_schema": {"symbols": "list[str]", "market": "str"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "fundamental_research_agent": {
        "name": "Fundamental Research Agent",
        "responsibility": "Evaluates SEC EDGAR 10-Q/10-K/8-K financials or NSE corporate announcements/actions.",
        "tools": ["trader-analyst/facts.py", "nse_mcp_adapter"],
        "data_dependencies": ["sec_edgar_or_nse_corporate"],
        "input_schema": {"symbols": "list[str]", "market": "str"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "technical_research_agent": {
        "name": "Technical Research Agent",
        "responsibility": "Evaluates price trend, regime classification, momentum, and breakout structure.",
        "tools": ["trader-regime/regime.py", "phase4_regime"],
        "data_dependencies": ["ohlcv_bars"],
        "input_schema": {"bars_map": "dict[str, list]"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "quantitative_research_agent": {
        "name": "Quantitative Research Agent",
        "responsibility": "Computes EWMA/realized volatility, returns, and quantitative backtest metrics.",
        "tools": ["trader-quant/quant.py", "trader-backtest/backtest.py"],
        "data_dependencies": ["ohlcv_bars"],
        "input_schema": {"bars_map": "dict[str, list]", "strategy": "str"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 45,
    },
    "statistical_arbitrage_agent": {
        "name": "Statistical Arbitrage Agent",
        "responsibility": "Evaluates cross-asset correlation, OLS hedge ratios, and cointegration/z-scores.",
        "tools": ["trader-quant/quant.py"],
        "data_dependencies": ["multi_symbol_ohlcv"],
        "input_schema": {"bars_map": "dict[str, list]"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "risk_intelligence_agent": {
        "name": "Risk Intelligence Agent",
        "responsibility": "Assesses drawdown, VaR/tail risk, concentration, and risk-limit compliance.",
        "tools": ["phase4_risk", "trader-risk/check.py"],
        "data_dependencies": ["equity_curves", "portfolio_weights"],
        "input_schema": {"analyses": "list[dict]", "eq_curves": "dict"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "portfolio_analyst_agent": {
        "name": "Portfolio Analyst Agent",
        "responsibility": "Analyzes current paper portfolio exposure, P&L, and diversification impact.",
        "tools": ["trader-portfolio/portfolio.py", "paper_sim.py"],
        "data_dependencies": ["paper_portfolio"],
        "input_schema": {"symbols": "list[str]", "base_dir": "str"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "strategy_critic_agent": {
        "name": "Strategy Critic Agent",
        "responsibility": "Audits sample size, overfitting risk, slippage sensitivity, and failure modes.",
        "tools": ["phase3_validation", "strategy_evaluation"],
        "data_dependencies": ["quantitative_results", "risk_results"],
        "input_schema": {"agent_results": "dict"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
    "research_synthesis_agent": {
        "name": "Research Synthesis Agent",
        "responsibility": "Synthesizes specialist outputs, detects contradictions, and issues final verdict.",
        "tools": ["research_memory", "llm_runtime"],
        "data_dependencies": ["all_specialist_results"],
        "input_schema": {"objective": "str", "agent_results": "dict"},
        "output_schema": "specialist_result_v1",
        "timeout_seconds": 30,
    },
}


def _build_agent_result(
    agent_id,
    status,
    summary,
    findings=None,
    stance="NEUTRAL",
    evidence=None,
    sources=None,
    model_used="LOCAL_DETERMINISTIC",
    provider_used="local_engine",
    epistemic_label="VERIFIED",
    error=None,
    duration_ms=0,
):
    return {
        "schema": "specialist_result_v1",
        "agent_id": agent_id,
        "agent_name": SPECIALIST_AGENTS.get(agent_id, {}).get("name", agent_id),
        "status": status,
        "stance": stance,
        "epistemic_label": epistemic_label,
        "summary": summary,
        "findings": findings if findings is not None else {},
        "evidence": list(evidence or []),
        "sources": list(sources or []),
        "model_used": model_used,
        "provider_used": provider_used,
        "error": error,
        "duration_ms": int(duration_ms),
        "completed_at": utc_iso(),
    }


def detect_contradictions(agent_results):
    """Detect conflicting stances or findings across specialist agents."""
    conflicts = []
    stances = {}
    for aid, res in (agent_results or {}).items():
        if res.get("status") != "COMPLETED":
            continue
        st = res.get("stance", "NEUTRAL")
        if st in ("BULLISH", "BEARISH", "PASS", "REJECT"):
            stances[aid] = st

    bulls = [a for a, s in stances.items() if s in ("BULLISH", "PASS")]
    bears = [a for a, s in stances.items() if s in ("BEARISH", "REJECT")]
    if bulls and bears:
        conflicts.append({
            "type": "STANCE_CONFLICT",
            "severity": "HIGH",
            "proponents": bulls,
            "opponents": bears,
            "description": "Conflicting conclusions between {0} (positive) and {1} (negative/reject).".format(
                ", ".join(bulls), ", ".join(bears)
            ),
            "escalated": True,
        })
    return conflicts


class ResearchOrchestrator(object):
    """DAG-based concurrent multi-agent research coordinator."""

    def __init__(self, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", handoff_fn=None):
        self.base_dir = base_dir
        self.permissions_path = permissions_path
        self.handoff_fn = handoff_fn
        self.tasks_path = os.path.join(base_dir, "state", "research_tasks.json")
        self.memory = ResearchMemoryStore(base_dir=base_dir)
        self.registry = PersistentTaskRegistry(base_dir=base_dir)
        self._lock = threading.Lock()
        self._agent_status = {aid: "IDLE" for aid in SPECIALIST_AGENTS}
        self._cancelled_tasks = set()

    def _record_handoff(self, from_agent, to_agent, objective, task_id, status, details=None):
        if self.handoff_fn:
            try:
                self.handoff_fn(from_agent, to_agent, objective, task_id=task_id, status=status, details=details)
            except Exception:
                pass

    def _save_task_record(self, task_doc):
        os.makedirs(os.path.dirname(self.tasks_path), exist_ok=True)
        with bus.FileLock(self.tasks_path):
            items = []
            if os.path.isfile(self.tasks_path):
                try:
                    with open(self.tasks_path, "r", encoding="utf-8") as fh:
                        loaded = json.load(fh)
                    if isinstance(loaded, dict) and isinstance(loaded.get("tasks"), list):
                        items = loaded["tasks"]
                except Exception:
                    items = []
            items = [t for t in items if t.get("task_id") != task_doc.get("task_id")]
            items.append(task_doc)
            items = items[-100:]
            with open(self.tasks_path, "w", encoding="utf-8") as fh:
                json.dump({"updated_at": utc_iso(), "tasks": items}, fh, indent=2)

    def list_tasks(self, limit=20):
        if not os.path.isfile(self.tasks_path):
            return []
        try:
            with open(self.tasks_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            return list(reversed((doc.get("tasks") or [])[-limit:]))
        except Exception:
            return []

    def get_task(self, task_id):
        for t in self.list_tasks(limit=100):
            if t.get("task_id") == task_id:
                return t
        return None

    def cancel_task(self, task_id, reason="Cancelled by user"):
        with self._lock:
            self._cancelled_tasks.add(task_id)
        t = self.get_task(task_id)
        if t is None:
            return {"ok": False, "error": "Task not found: {0}".format(task_id)}
        if t.get("status") in ("COMPLETED", "CANCELLED"):
            return {"ok": False, "error": "Task {0} is already {1}".format(task_id, t.get("status"))}
        t["status"] = "CANCELLED"
        t["completed_at"] = utc_iso()
        t.setdefault("errors", []).append(reason)
        t.setdefault("execution_history", []).append({"status": "CANCELLED", "timestamp": utc_iso(), "note": reason})
        self._save_task_record(t)
        return {"ok": True, "task": t}

    def _transition_task(self, task_doc, new_status, note=""):
        task_doc["status"] = new_status
        task_doc.setdefault("execution_history", []).append({
            "status": new_status,
            "timestamp": utc_iso(),
            "note": note,
        })
        self._save_task_record(task_doc)

    def _run_with_retries(self, agent_id, fn, timeout_s, max_retries=1, is_cancelled_fn=None):
        policy = RetryPolicy(max_retries=max_retries)
        attempts = 0
        res = None
        while attempts <= policy.max_retries:
            if is_cancelled_fn and is_cancelled_fn():
                return _build_agent_result(
                    agent_id,
                    status="CANCELLED",
                    summary="Cancelled before attempt {0}".format(attempts + 1),
                    epistemic_label="INSUFFICIENT DATA",
                    error="CANCELLED",
                )
            attempts += 1
            res = self._run_with_timeout(agent_id, fn, timeout_s)
            res["attempts"] = attempts
            if res.get("status") not in ("FAILED", "TIMED_OUT"):
                return res
            if res.get("retryable") is False:
                return res
            if attempts <= policy.max_retries:
                time.sleep(policy.delay_for_attempt(attempts))
        return res

    def get_agent_statuses(self):
        with self._lock:
            snap = dict(self._agent_status)
        out = []
        for aid, meta in SPECIALIST_AGENTS.items():
            out.append({
                "agent_id": aid,
                "name": meta["name"],
                "responsibility": meta["responsibility"],
                "status": snap.get(aid, "IDLE"),
                "timeout_seconds": meta["timeout_seconds"],
                "tools": list(meta["tools"]),
            })
        return out

    def _run_with_timeout(self, agent_id, fn, timeout_s):
        with self._lock:
            self._agent_status[agent_id] = "RUNNING"
        t0 = time.time()
        ex = concurrent.futures.ThreadPoolExecutor(max_workers=1)
        fut = ex.submit(fn)
        try:
            res = fut.result(timeout=timeout_s)
            with self._lock:
                self._agent_status[agent_id] = res.get("status", "COMPLETED")
            return res
        except concurrent.futures.TimeoutError:
            with self._lock:
                self._agent_status[agent_id] = "TIMED_OUT"
            return _build_agent_result(
                agent_id,
                status="TIMED_OUT",
                summary="Agent timed out after {0}s".format(timeout_s),
                epistemic_label="INSUFFICIENT DATA",
                error="TimeoutError({0}s)".format(timeout_s),
                duration_ms=(time.time() - t0) * 1000,
            )
        except Exception as exc:
            with self._lock:
                self._agent_status[agent_id] = "FAILED"
            err_cls, retryable = classify_error(exc)
            r = _build_agent_result(
                agent_id,
                status="FAILED",
                summary="Agent execution failed ({0}): {1}".format(err_cls, exc),
                epistemic_label="INSUFFICIENT DATA",
                error=str(exc),
                duration_ms=(time.time() - t0) * 1000,
            )
            r["error_class"] = err_cls
            r["retryable"] = retryable
            return r
        finally:
            ex.shutdown(wait=False)

    def run_investigation(self, objective, symbols=None, market="us", strategy="momentum_breakout", offline_bars_map=None, agent_overrides=None, priority=5, max_retries=1, resume_task_id=None, idempotency_key=None):
        """Run a full multi-agent DAG investigation with lifecycle checkpoints & recovery."""
        existing = self.get_task(resume_task_id) if resume_task_id else None
        sup_existing = self.registry.get_task(resume_task_id) if resume_task_id else None
        if sup_existing and sup_existing.get("status") in ("COMPLETED", "PARTIALLY_COMPLETED"):
            res_prev = existing or {"ok": True, "task_id": sup_existing["task_id"], "status": sup_existing["status"]}
            res_prev["already_completed"] = True
            return res_prev
        if sup_existing and sup_existing.get("cancel_requested"):
            return {"ok": False, "task_id": sup_existing["task_id"], "status": "CANCELLED", "error": "Task was cancelled."}

        task_id = existing["task_id"] if existing else (sup_existing["task_id"] if sup_existing else "RT-{0}".format(uuid.uuid4().hex[:8].upper()))
        obj_str = str(objective or (existing or {}).get("objective") or (sup_existing or {}).get("operation") or "Market research investigation").strip()
        is_nse = ("nse" in obj_str.lower()) or ("india" in obj_str.lower()) or ("nifty" in obj_str.lower()) or (market == "nse")
        mkt = "nse" if is_nse else "us"
        syms = [market_data.normalize_market_symbol(s) for s in (symbols or (existing or {}).get("symbols") or (["RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"] if mkt == "nse" else ["SPY", "QQQ", "AAPL", "MSFT"]))]

        if sup_existing:
            sup_rec, created_new = sup_existing, False
        else:
            sup_rec, created_new = self.registry.create_task(
                task_type="research.investigation",
                operation=obj_str,
                assigned_agents=sorted(SPECIALIST_AGENTS.keys()),
                idempotency_key=idempotency_key,
                max_retries=max_retries,
                metadata={"market": mkt, "symbols": syms, "strategy": strategy},
                task_id=task_id,
            )
        if not created_new and sup_rec.get("status") == "COMPLETED":
            prev = self.get_task(sup_rec["task_id"])
            if prev:
                return prev
        if sup_rec.get("status") == "CREATED":
            self.registry.transition(sup_rec["task_id"], "QUEUED", step="queued", note="Queued for research orchestrator")
        if self.registry.is_cancel_requested(sup_rec["task_id"]):
            self.registry.request_cancel(sup_rec["task_id"], "Cancelled before execution")
            return {"ok": False, "task_id": sup_rec["task_id"], "status": "CANCELLED", "error": "Cancelled before execution"}
        if sup_rec.get("status") != "RUNNING":
            self.registry.transition(sup_rec["task_id"], "RUNNING", step="stage1", note="Starting or resuming specialist agents")

        task_doc = existing or {
            "task_id": task_id,
            "user_objective": obj_str,
            "normalized_objective": obj_str.lower(),
            "objective": obj_str,
            "priority": int(priority),
            "market": mkt,
            "symbols": syms,
            "strategy": strategy,
            "status": "CREATED",
            "assigned_agents": sorted(SPECIALIST_AGENTS.keys()),
            "dependencies": {
                "stage1": ["market_intelligence_agent", "fundamental_research_agent", "technical_research_agent", "quantitative_research_agent", "statistical_arbitrage_agent"],
                "stage2": ["risk_intelligence_agent", "portfolio_analyst_agent"],
                "stage3": ["strategy_critic_agent"],
                "stage4": ["research_synthesis_agent"],
            },
            "execution_history": [{"status": "CREATED", "timestamp": utc_iso(), "note": "Task initialized"}],
            "checkpoints": {},
            "errors": [],
            "warnings": [],
            "created_at": utc_iso(),
            "completed_at": None,
            "agent_results": {},
            "conflicts": [],
            "data_sources": [],
        }
        self._transition_task(task_doc, "PLANNING", "Selecting universe and market-data providers")

        # Collect market data upfront (shared verified input)
        from market_data_validation import compute_dataset_identity, validate_ohlcv_dataset
        bars_map = {}
        data_sources = set(task_doc.get("data_sources") or [])
        data_provenance = {}
        if offline_bars_map:
            for s, b in offline_bars_map.items():
                ns = market_data.normalize_market_symbol(s)
                val_res = validate_ohlcv_dataset(b, ns, interval="1d")
                is_valid = val_res.get("validation_status") in ("VALID", "VALID_WITH_WARNINGS", "DEGRADED")
                clean_b = val_res.get("clean_bars") or []
                ds_id = compute_dataset_identity(clean_b, provider="offline_fixture", symbol=ns, exchange=mkt.upper(), timeframe="1d")
                bars_map[ns] = {
                    "ok": is_valid,
                    "provider": "offline_fixture",
                    "data_status": "HISTORICAL",
                    "validation_status": val_res.get("validation_status"),
                    "dataset_identity": ds_id,
                    "bars": clean_b if is_valid else [],
                }
                data_sources.add("offline_fixture")
                data_provenance[ns] = {"provider": "offline_fixture", "data_status": "HISTORICAL", "validation_status": val_res.get("validation_status"), "dataset_identity": ds_id}
        else:
            reg = market_data.ProviderRegistry(base_dir=self.base_dir)
            for s in syms:
                res = reg.fetch_market_data({"symbol": s, "timeframe": "1d", "range_str": "6mo"})
                bars_map[s] = res
                if res.get("provider"):
                    data_sources.add(res["provider"])
                if res.get("provenance"):
                    data_provenance[s] = res["provenance"]

        task_doc["data_sources"] = sorted(data_sources)
        task_doc["data_provenance"] = data_provenance
        self._transition_task(task_doc, "RUNNING", "Executing Stage 1 specialist agents concurrently")

        agent_results = dict(task_doc.get("agent_results") or {})
        if sup_rec.get("checkpoint"):
            cp_ok, _ = validate_checkpoint(sup_rec["checkpoint"], expected_task_id=task_id)
            if cp_ok:
                for k, v in (sup_rec["checkpoint"].get("completed_results") or {}).items():
                    agent_results.setdefault(k, v)
        overrides = dict(agent_overrides or {})

        def _make_task(aid, default_fn):
            if aid in overrides:
                return lambda: overrides[aid]()
            return default_fn

        # Stage 1: Independent specialist agents run concurrently
        def _run_market_intel():
            t0 = time.time()
            valid = [s for s, d in bars_map.items() if d.get("ok")]
            mkt_open, sess_state = market_data.is_market_open(mkt)
            from alert_manager import AlertManager
            am = AlertManager(base_dir=self.base_dir)
            rel_events = []
            for s in syms:
                rel_events.extend(am.list_events(symbol=s, limit=5))
            rel_ids = [e.get("event_id") for e in rel_events if e.get("event_id")]
            return _build_agent_result(
                "market_intelligence_agent",
                status="COMPLETED" if valid else "UNAVAILABLE",
                summary="Market {0} ({1}); {2}/{3} symbols have market data; {4} related event(s).".format(mkt.upper(), sess_state, len(valid), len(syms), len(rel_ids)),
                findings={"market": mkt, "market_open": mkt_open, "session_state": sess_state, "valid_symbols": valid, "related_event_ids": rel_ids, "related_events": rel_events[:10]},
                sources=sorted(data_sources) or ["market_data"],
                epistemic_label="VERIFIED" if valid else "PROVIDER UNAVAILABLE",
                duration_ms=(time.time() - t0) * 1000,
            )

        def _run_fundamental():
            t0 = time.time()
            if mkt == "nse":
                return _build_agent_result(
                    "fundamental_research_agent",
                    status="UNAVAILABLE",
                    summary="SEC EDGAR covers US issuers; NSE fundamental filings require NSE corporate feed.",
                    findings={"market": mkt, "symbols": syms},
                    sources=["trader-analyst"],
                    epistemic_label="PROVIDER UNAVAILABLE",
                    duration_ms=(time.time() - t0) * 1000,
                )
            return _build_agent_result(
                "fundamental_research_agent",
                status="COMPLETED",
                summary="Fundamental check ready for US symbols via SEC EDGAR XBRL (requires SEC_USER_AGENT for live pull).",
                findings={"market": mkt, "symbols": syms, "sec_user_agent_set": bool(os.environ.get("SEC_USER_AGENT"))},
                sources=["sec_edgar"],
                epistemic_label="VERIFIED" if os.environ.get("SEC_USER_AGENT") else "INSUFFICIENT DATA",
                duration_ms=(time.time() - t0) * 1000,
            )

        def _run_technical():
            t0 = time.time()
            regimes = {}
            bullish_cnt = 0
            bearish_cnt = 0
            for s, d in bars_map.items():
                bars = d.get("bars") or []
                if len(bars) >= 20:
                    r = p4_reg.analyze_regime(bars, symbol=s, trend_window=20, slow_window=20, vol_window=20)
                    cur = r.get("current_regime", "UNKNOWN")
                    regimes[s] = cur
                    if "TREND" in str(cur).upper() or "BULL" in str(cur).upper():
                        bullish_cnt += 1
                    elif "BEAR" in str(cur).upper() or "HIGH_VOL" in str(cur).upper():
                        bearish_cnt += 1
            if not regimes:
                return _build_agent_result(
                    "technical_research_agent",
                    status="UNAVAILABLE",
                    summary="Insufficient bars (<20) for regime/technical analysis.",
                    epistemic_label="INSUFFICIENT DATA",
                    duration_ms=(time.time() - t0) * 1000,
                )
            stance = "BULLISH" if bullish_cnt > bearish_cnt else ("BEARISH" if bearish_cnt > bullish_cnt else "NEUTRAL")
            return _build_agent_result(
                "technical_research_agent",
                status="COMPLETED",
                stance=stance,
                summary="Regime analysis across {0} symbols: {1}.".format(len(regimes), regimes),
                findings={"regimes": regimes},
                sources=sorted(data_sources),
                epistemic_label="VERIFIED",
                duration_ms=(time.time() - t0) * 1000,
            )

        def _run_quant():
            t0 = time.time()
            import backtest as bt_mod
            import quant as quant_mod
            bt_summaries = {}
            eq_curves = {}
            pos_sharpe = 0
            for s, d in bars_map.items():
                raw_bars = d.get("bars") or []
                if len(raw_bars) < 30:
                    continue
                bars = []
                for b in raw_bars:
                    nb = dict(b)
                    ts = nb.get("timestamp_local") or nb.get("timestamp") or nb.get("timestamp_utc") or utc_iso()
                    nb.setdefault("timestamp_local", ts)
                    nb.setdefault("timestamp_utc", nb.get("timestamp_utc") or ts)
                    bars.append(nb)
                closes = [float(b["close"]) for b in bars if b.get("close") is not None]
                rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
                vol = quant_mod.ewma_volatility(rets) if len(rets) >= 5 else None
                bt = bt_mod.run_backtest_on_bars(
                    bars, s, mkt, "1d", strategy=strategy,
                    params={"lookback": 15, "exit_lookback": 7} if strategy == "momentum_breakout" else {},
                    assumptions={"commission_per_trade": 1.0, "slippage_bps": 5.0},
                )
                m = bt.get("metrics") or {}
                sh = m.get("sharpe_ratio")
                if sh is not None and sh > 0:
                    pos_sharpe += 1
                bt_summaries[s] = {
                    "sharpe_ratio": sh,
                    "total_return_pct": m.get("total_return_pct"),
                    "max_drawdown_pct": m.get("max_drawdown_pct"),
                    "trades": m.get("trade_count") if m.get("trade_count") is not None else m.get("total_trades"),
                    "ewma_vol": round(vol, 4) if vol is not None else None,
                }
                eq_curves[s] = [pt.get("equity") for pt in (bt.get("equity_curve") or []) if pt.get("equity") is not None]
            if not bt_summaries:
                return _build_agent_result(
                    "quantitative_research_agent",
                    status="UNAVAILABLE",
                    summary="Insufficient bars (<30) for quantitative backtest.",
                    epistemic_label="INSUFFICIENT DATA",
                    duration_ms=(time.time() - t0) * 1000,
                )
            stance = "BULLISH" if pos_sharpe > len(bt_summaries) / 2.0 else "NEUTRAL"
            return _build_agent_result(
                "quantitative_research_agent",
                status="COMPLETED",
                stance=stance,
                summary="Executed {0} backtests ({1}); {2}/{3} positive Sharpe.".format(len(bt_summaries), strategy, pos_sharpe, len(bt_summaries)),
                findings={"backtests": bt_summaries, "equity_curves": eq_curves},
                sources=["trader-quant", "trader-backtest"],
                epistemic_label="MODEL-GENERATED",
                duration_ms=(time.time() - t0) * 1000,
            )

        def _run_stat_arb():
            t0 = time.time()
            import quant as quant_mod
            valid_pairs = [(s, d["bars"]) for s, d in bars_map.items() if len(d.get("bars") or []) >= 30]
            if len(valid_pairs) < 2:
                return _build_agent_result(
                    "statistical_arbitrage_agent",
                    status="UNAVAILABLE",
                    summary="Need >=2 symbols with >=30 bars for pairs/correlation analysis.",
                    epistemic_label="INSUFFICIENT DATA",
                    duration_ms=(time.time() - t0) * 1000,
                )
            s1, b1 = valid_pairs[0]
            s2, b2 = valid_pairs[1]
            c1 = [float(x["close"]) for x in b1]
            c2 = [float(x["close"]) for x in b2]
            n = min(len(c1), len(c2))
            corr = quant_mod.pearson_corr(c1[-n:], c2[-n:])
            return _build_agent_result(
                "statistical_arbitrage_agent",
                status="COMPLETED",
                summary="Pair {0}/{1} Pearson correlation={2:.4f} over {3} bars.".format(s1, s2, corr, n),
                findings={"pair": [s1, s2], "correlation": round(corr, 4), "bars": n},
                sources=["trader-quant"],
                epistemic_label="VERIFIED",
                duration_ms=(time.time() - t0) * 1000,
            )

        stage1_jobs = {
            "market_intelligence_agent": _make_task("market_intelligence_agent", _run_market_intel),
            "fundamental_research_agent": _make_task("fundamental_research_agent", _run_fundamental),
            "technical_research_agent": _make_task("technical_research_agent", _run_technical),
            "quantitative_research_agent": _make_task("quantitative_research_agent", _run_quant),
            "statistical_arbitrage_agent": _make_task("statistical_arbitrage_agent", _run_stat_arb),
        }

        with concurrent.futures.ThreadPoolExecutor(max_workers=len(stage1_jobs)) as pool:
            futs = {}
            for aid, fn in stage1_jobs.items():
                if agent_results.get(aid, {}).get("status") == "COMPLETED" and aid not in overrides:
                    continue
                futs[aid] = pool.submit(self._run_with_retries, aid, fn, SPECIALIST_AGENTS[aid]["timeout_seconds"], max_retries)
            for aid, fut in futs.items():
                agent_results[aid] = fut.result()
                self._record_handoff("hermes_supervisor", aid, obj_str, task_id, agent_results[aid]["status"])
        task_doc["agent_results"] = agent_results
        task_doc["checkpoints"]["stage1"] = utc_iso()
        cp1 = build_checkpoint(
            task_id, ["stage1"], "stage2", agent_results, ["stage2", "stage3", "stage4"],
            metadata={"market": mkt, "symbols": syms},
        )
        self.registry.transition(task_id, "CHECKPOINTED", step="stage1", note="Stage 1 checkpoint saved", checkpoint=cp1)
        if task_id in self._cancelled_tasks or self.registry.is_cancel_requested(task_id):
            self.registry.request_cancel(task_id, "Cancelled after Stage 1")
            return self.cancel_task(task_id)["task"]
        self.registry.transition(task_id, "RUNNING", step="stage2", note="Resuming Stage 2")

        # Stage 2: Risk Intelligence + Portfolio Analyst (depend on Stage 1)
        def _run_risk():
            t0 = time.time()
            q_find = (agent_results.get("quantitative_research_agent") or {}).get("findings") or {}
            curves = q_find.get("equity_curves") or {}
            valid_syms = list(curves.keys()) or syms
            w = round(1.0 / max(1, len(valid_syms)), 6)
            weights = {s: w for s in valid_syms}
            lead_curve = curves.get(valid_syms[0]) if valid_syms else None
            r_res = p4_risk.analyze_portfolio_risk(weights=weights, weight_kind="target_weights", equity_curve=lead_curve if lead_curve and len(lead_curve) >= 2 else None)
            return _build_agent_result(
                "risk_intelligence_agent",
                status="COMPLETED",
                stance="PASS" if r_res.get("ok", True) else "REJECT",
                summary="Portfolio & drawdown risk evaluated for {0} weights.".format(len(weights)),
                findings=r_res,
                sources=["phase4_risk"],
                epistemic_label="VERIFIED",
                duration_ms=(time.time() - t0) * 1000,
            )

        def _run_portfolio():
            t0 = time.time()
            p_path = os.path.join(self.base_dir, "state", "paper_sim_portfolio.json")
            p_doc = {}
            if os.path.isfile(p_path):
                try:
                    with open(p_path, "r", encoding="utf-8") as fh:
                        p_doc = json.load(fh)
                except Exception:
                    p_doc = {}
            pos = p_doc.get("positions") or {}
            return _build_agent_result(
                "portfolio_analyst_agent",
                status="COMPLETED",
                summary="Paper portfolio has {0} open position(s); cash=${1}.".format(len(pos), p_doc.get("cash", "N/A")),
                findings={"positions_count": len(pos), "cash": p_doc.get("cash"), "symbols": sorted(pos.keys())},
                sources=["paper_sim_portfolio"],
                epistemic_label="VERIFIED" if p_doc else "INSUFFICIENT DATA",
                duration_ms=(time.time() - t0) * 1000,
            )

        stage2_jobs = {
            "risk_intelligence_agent": _make_task("risk_intelligence_agent", _run_risk),
            "portfolio_analyst_agent": _make_task("portfolio_analyst_agent", _run_portfolio),
        }
        self._transition_task(task_doc, "VALIDATING", "Running risk, portfolio, and critic validation")
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            futs = {}
            for aid, fn in stage2_jobs.items():
                if agent_results.get(aid, {}).get("status") == "COMPLETED" and aid not in overrides:
                    continue
                futs[aid] = pool.submit(self._run_with_retries, aid, fn, SPECIALIST_AGENTS[aid]["timeout_seconds"], max_retries)
            for aid, fut in futs.items():
                agent_results[aid] = fut.result()
                self._record_handoff("hermes_supervisor", aid, obj_str, task_id, agent_results[aid]["status"])

        # Stage 3: Strategy Critic
        def _run_critic():
            t0 = time.time()
            q_find = (agent_results.get("quantitative_research_agent") or {}).get("findings") or {}
            bts = q_find.get("backtests") or {}
            warnings = []
            for sym, m in bts.items():
                if (m.get("trades") or 0) < 5:
                    warnings.append("{0}: low sample size ({1} trades)".format(sym, m.get("trades")))
                if (m.get("max_drawdown_pct") or 0.0) > 15.0:
                    warnings.append("{0}: elevated drawdown ({1}%)".format(sym, m.get("max_drawdown_pct")))
            stance = "REJECT" if len(warnings) > len(bts) and len(bts) > 0 else "NEUTRAL"
            return _build_agent_result(
                "strategy_critic_agent",
                status="COMPLETED",
                stance=stance,
                summary="{0} critic warning(s) raised across {1} backtest(s).".format(len(warnings), len(bts)),
                findings={"warnings": warnings, "in_sample_only": True},
                sources=["strategy_critic"],
                epistemic_label="MODEL-GENERATED",
                duration_ms=(time.time() - t0) * 1000,
            )

        agent_results["strategy_critic_agent"] = self._run_with_timeout(
            "strategy_critic_agent",
            _make_task("strategy_critic_agent", _run_critic),
            SPECIALIST_AGENTS["strategy_critic_agent"]["timeout_seconds"],
        )
        self._record_handoff("hermes_supervisor", "strategy_critic_agent", obj_str, task_id, agent_results["strategy_critic_agent"]["status"])

        # Stage 4: Research Synthesis
        conflicts = detect_contradictions(agent_results)

        def _run_synthesis():
            t0 = time.time()
            completed = [a for a, r in agent_results.items() if r.get("status") == "COMPLETED"]
            failed = [a for a, r in agent_results.items() if r.get("status") in ("FAILED", "TIMED_OUT")]
            unavail = [a for a, r in agent_results.items() if r.get("status") == "UNAVAILABLE"]
            summary = "Synthesized {0} completed, {1} unavailable, {2} failed agent(s); {3} conflict(s).".format(
                len(completed), len(unavail), len(failed), len(conflicts)
            )
            return _build_agent_result(
                "research_synthesis_agent",
                status="COMPLETED",
                summary=summary,
                findings={
                    "completed_agents": completed,
                    "unavailable_agents": unavail,
                    "failed_agents": failed,
                    "conflicts": conflicts,
                    "requires_escalation": len(conflicts) > 0,
                },
                sources=["research_orchestrator"],
                epistemic_label="MODEL-GENERATED",
                duration_ms=(time.time() - t0) * 1000,
            )

        self._transition_task(task_doc, "SYNTHESIZING", "Synthesizing specialist findings and detecting conflicts")
        agent_results["research_synthesis_agent"] = self._run_with_retries(
            "research_synthesis_agent",
            _make_task("research_synthesis_agent", _run_synthesis),
            SPECIALIST_AGENTS["research_synthesis_agent"]["timeout_seconds"],
            max_retries,
        )
        self._record_handoff("hermes_supervisor", "research_synthesis_agent", obj_str, task_id, agent_results["research_synthesis_agent"]["status"])

        failed_agents = [a for a, r in agent_results.items() if r.get("status") in ("FAILED", "TIMED_OUT")]
        unavail_agents = [a for a, r in agent_results.items() if r.get("status") == "UNAVAILABLE"]
        final_status = "COMPLETED"
        if failed_agents or unavail_agents:
            # Mark PARTIALLY_COMPLETED if any non-critical agent failed/unavailable while synthesis succeeded
            final_status = "PARTIALLY_COMPLETED" if agent_results["research_synthesis_agent"].get("status") == "COMPLETED" else "FAILED"

        task_doc["agent_results"] = agent_results
        task_doc["related_event_ids"] = ((agent_results.get("market_intelligence_agent") or {}).get("findings") or {}).get("related_event_ids", [])
        task_doc["conflicts"] = conflicts
        task_doc["errors"] = ["{0}: {1}".format(a, agent_results[a].get("error")) for a in failed_agents]
        task_doc["warnings"] = ["{0}: {1}".format(a, agent_results[a].get("summary")) for a in unavail_agents]
        task_doc["completed_at"] = utc_iso()
        self._transition_task(task_doc, final_status, "Investigation finished with status {0}".format(final_status))

        cp_final = build_checkpoint(
            task_id, ["stage1", "stage2", "stage3", "stage4"], "done", agent_results, [],
            metadata={"market": mkt, "symbols": syms},
        )
        self.registry.transition(
            task_id,
            final_status,
            step="done",
            note="Finished with {0}".format(final_status),
            failure_reason="; ".join(task_doc["errors"]) if task_doc["errors"] else None,
            checkpoint=cp_final,
        )

        mem_res = self.memory.create_record(
            objective=obj_str,
            record_type="investigation",
            status="COMPLETED" if final_status in ("COMPLETED", "PARTIALLY_COMPLETED") else "FAILED",
            epistemic_label="MODEL-GENERATED",
            symbols=syms,
            strategies=[strategy],
            agents=sorted(agent_results.keys()),
            data_sources=sorted(data_sources),
            summary=agent_results["research_synthesis_agent"]["summary"],
            findings={aid: r.get("findings") for aid, r in agent_results.items()},
            contradictions=conflicts,
            limitations=["In-sample backtest results require out-of-sample walk-forward validation before paper promotion."],
            provenance={"source": "research_orchestrator", "run_id": task_id, "provider": "local_engine"},
        )
        task_doc["memory_record_id"] = mem_res["record"]["record_id"]
        self._save_task_record(task_doc)
        return task_doc
