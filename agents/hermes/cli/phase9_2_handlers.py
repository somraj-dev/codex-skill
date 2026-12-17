#!/usr/bin/env python3
"""Phase 9.2 Command Handlers for MARCUS Interactive Terminal.

Python 3.8+ standard-library only.
Wires /memory, /agents, /tasks, /research, /nse, /monitor, /alerts,
/discover, /strategies, /experiments, /portfolio, /risk, /intelligence,
/health, /diagnostics, and /logs to actual Phase 9.2 backends.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import bus  # noqa: E402
from alert_manager import AlertManager  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402
from market_intelligence import MarketIntelligenceService  # noqa: E402
from nse_mcp_adapter import NSEMCPAdapter  # noqa: E402
from nse_mcp_health import probe_nse_mcp_health  # noqa: E402
from observability import ObservabilityLogger, probe_all_health  # noqa: E402
from portfolio_risk_intel import PortfolioRiskIntelligence  # noqa: E402
from research_memory import ResearchMemoryStore  # noqa: E402
from research_orchestrator import ResearchOrchestrator  # noqa: E402
from strategy_discovery import StrategyDiscoveryEngine  # noqa: E402
from strategy_registry import StrategyRegistry  # noqa: E402


def handle_phase9_2_command(cmd, args, sess=None, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    """Dispatch Phase 9.2 commands; returns (payload, text) or None if not handled."""
    c = str(cmd or "").lower()
    tokens = list(args or [])
    sub = tokens[0].lower() if tokens else ""
    rest = tokens[1:] if len(tokens) > 1 else []
    logger = ObservabilityLogger(base_dir=base_dir)

    # --- /memory ---
    if c == "/memory":
        mem = ResearchMemoryStore(base_dir=base_dir)
        if sub == "stats":
            st = mem.stats()
            pairs = [(k.upper(), str(v)) for k, v in st.items()]
            return st, render_kv_block("RESEARCH MEMORY STATS", pairs)
        if sub == "show" and rest:
            rec = mem.get_record(rest[0])
            if not rec:
                return {"ok": False, "error": "not_found"}, "Research memory record '{0}' not found.".format(rest[0])
            return rec, json.dumps(rec, indent=2)
        if sub == "search":
            q = " ".join(rest)
            hits = mem.search(query=q or None, limit=10)
            rows = [[h["record"]["record_id"], str(h["score"]), h["record"]["status"], h["record"]["epistemic_label"], h["record"]["objective"][:45]] for h in hits]
            return {"query": q, "hits": hits}, render_table(["ID", "SCORE", "STATUS", "LABEL", "OBJECTIVE"], rows) if rows else "No matching research memory records."
        # default or recent
        hits = mem.recent(limit=10)
        rows = [[h["record"]["record_id"], h["record"]["record_type"], h["record"]["status"], h["record"]["updated_at"], h["record"]["objective"][:45]] for h in hits]
        return {"recent": hits}, render_table(["ID", "TYPE", "STATUS", "UPDATED", "OBJECTIVE"], rows) if rows else "Research memory is empty."

    # --- /agents ---
    if c == "/agents":
        orch = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "show" and rest:
            from research_orchestrator import SPECIALIST_AGENTS
            aid = rest[0]
            meta = SPECIALIST_AGENTS.get(aid)
            if not meta:
                return {"ok": False, "error": "not_found"}, "Agent '{0}' not found.".format(aid)
            return meta, json.dumps(meta, indent=2)
        if sub == "tasks":
            tasks = orch.list_tasks(limit=15)
            rows = [[t["task_id"], t["status"], t["market"], t["objective"][:45]] for t in tasks]
            return {"tasks": tasks}, render_table(["TASK_ID", "STATUS", "MKT", "OBJECTIVE"], rows) if rows else "No agent tasks recorded."
        items = orch.get_agent_statuses()
        rows = [[a["agent_id"], a["status"], str(a["timeout_seconds"]) + "s", ", ".join(a["tools"])] for a in items]
        return {"agents": items}, render_table(["AGENT", "STATUS", "TIMEOUT", "TOOLS"], rows)

    # --- /tasks ---
    if c == "/tasks":
        from hermes_supervisor import HermesSupervisor
        sup = HermesSupervisor(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "show" and rest:
            t = sup.get_research_task(rest[0])
            if not t:
                return {"ok": False, "error": "not_found"}, "Research task '{0}' not found.".format(rest[0])
            return t, json.dumps(t, indent=2)[:2000]
        if sub == "cancel" and rest:
            res = sup.cancel_research_task(rest[0])
            return res, "Cancelled task {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Cancel failed.")
        if sub == "history" and rest:
            hist = sup.get_task_history(rest[0])
            if hist is None:
                return {"ok": False, "error": "not_found"}, "Task '{0}' not found.".format(rest[0])
            rows = [[h.get("timestamp", ""), h.get("status", ""), h.get("step", ""), str(h.get("note", ""))[:45]] for h in hist]
            return {"task_id": rest[0], "history": hist}, render_table(["TIMESTAMP", "STATUS", "STEP", "NOTE"], rows) if rows else "No history for {0}.".format(rest[0])
        tasks = sup.list_research_tasks(limit=20)
        rows = [[t.get("task_id", ""), t.get("status", ""), t.get("current_step", ""), str(t.get("operation") or t.get("objective") or "")[:40]] for t in tasks]
        return {"tasks": tasks}, render_table(["TASK_ID", "STATUS", "STEP", "OBJECTIVE"], rows) if rows else "No supervisor tasks recorded yet."

    # --- /supervisor ---
    if c == "/supervisor":
        from hermes_supervisor import HermesSupervisor
        sup = HermesSupervisor(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "recover":
            res = sup.recover_interrupted_tasks(execute=False)
            return res, render_kv_block("SUPERVISOR RECOVERY", [
                ("DISCOVERED INTERRUPTED", str(res.get("discovered", 0))),
                ("READY TO RESUME", str(len(res.get("recovered") or []))),
                ("MARKED FAILED", str(len(res.get("marked_failed") or []))),
            ])
        st = sup.supervisor_status()
        return st, render_kv_block("HERMES SUPERVISOR STATUS", [
            ("PERMISSIONS OK", str(st.get("permissions_ok"))),
            ("HERMES", st.get("hermes", {}).get("state", "UNKNOWN")),
            ("CODEX", st.get("codex", {}).get("state", "UNKNOWN")),
            ("AGENTS AVAILABLE", "{0}/{1}".format(st.get("available_agents", 0), st.get("total_agents", 0))),
            ("TASKS TOTAL", str(st.get("tasks_total", 0))),
            ("INTERRUPTED", str(st.get("interrupted_count", 0))),
        ])

    # --- /research ---
    if c == "/research":
        orch = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "history":
            tasks = orch.list_tasks(limit=15)
            rows = [[t["task_id"], t["created_at"], t["status"], t["objective"][:50]] for t in tasks]
            return {"history": tasks}, render_table(["TASK_ID", "CREATED", "STATUS", "OBJECTIVE"], rows) if rows else "No research history."
        if sub == "show" and rest:
            t = orch.get_task(rest[0])
            if not t:
                return {"ok": False, "error": "not_found"}, "Research task '{0}' not found.".format(rest[0])
            return t, json.dumps(t, indent=2)[:2000]
        if sub == "cancel" and rest:
            res = orch.cancel_task(rest[0])
            return res, "Cancelled task {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Cancel failed.")
        if sub == "status":
            if rest:
                t = orch.get_task(rest[0])
                if not t:
                    return {"ok": False, "error": "not_found"}, "Research task '{0}' not found.".format(rest[0])
                return t, render_kv_block("RESEARCH STATUS: " + rest[0], [("STATUS", t["status"]), ("MARKET", t["market"]), ("CONFLICTS", str(len(t.get("conflicts") or [])))])
            tasks = orch.list_tasks(limit=10)
            rows = [[t["task_id"], t["status"], t["market"], t["objective"][:45]] for t in tasks]
            return {"tasks": tasks}, render_table(["TASK_ID", "STATUS", "MKT", "OBJECTIVE"], rows) if rows else "No research tasks."
        obj = " ".join(tokens).strip()
        if not obj:
            return {"error": "missing_objective"}, "Usage: /research <objective> | /research status [id] | /research show <id> | /research cancel <id> | /research history"
        # Defer flag-based Phase 3 /research --symbol to legacy handler if --symbol is passed
        if "--symbol" in tokens:
            return None
        res = orch.run_investigation(objective=obj)
        logger.log("research", obj, status="OK", details={"task_id": res.get("task_id")})
        synth = (res.get("agent_results") or {}).get("research_synthesis_agent") or {}
        return res, render_kv_block("MULTI-AGENT RESEARCH", [
            ("TASK ID", res["task_id"]),
            ("STATUS", res["status"]),
            ("MEMORY ID", res.get("memory_record_id", "")),
            ("MARKET", res["market"].upper()),
            ("SYMBOLS", ", ".join(res["symbols"])),
            ("SYNTHESIS", synth.get("summary", "")),
        ])

    # --- /nse ---
    if c == "/nse":
        adapter = NSEMCPAdapter(base_dir=base_dir)
        if not sub or sub == "status":
            hc = probe_nse_mcp_health(adapter, live_probe=False)
            pairs = [(k.upper(), str(v)) for k, v in hc.items() if k != "probe_result"]
            return hc, render_kv_block("NSE MCP STATUS (READ-ONLY)", pairs)
        if sub == "providers":
            tools = adapter.list_tools()
            return {"mode": adapter.mode, "provider": adapter.provider_id, "is_official_nse": adapter.is_official_nse, "tools": tools}, render_kv_block("NSE PROVIDERS", [
                ("MODE", adapter.mode),
                ("PROVIDER", adapter.provider_id),
                ("OFFICIAL NSE", str(adapter.is_official_nse)),
                ("TOOLS", ", ".join(t["name"] for t in tools)),
            ])
        if sub == "indices":
            res = adapter.get_indices()
            if not res.get("indices"):
                return res, "NSE indices unavailable: {0}".format(res.get("error", "DISCONNECTED"))
            rows = [[i.get("symbol", ""), str(i.get("price", "ERR")), str(i.get("change_pct", "-")), i.get("data_status", ""), i.get("provider", "")] for i in res["indices"]]
            return res, render_table(["INDEX", "PRICE", "CHG%", "STATUS", "PROVIDER"], rows)
        if sub == "quote" and rest:
            q = adapter.get_quote(rest[0])
            if not q.get("ok"):
                return q, "NSE quote unavailable for {0}: {1}".format(rest[0], q.get("error", "DISCONNECTED"))
            return q, render_kv_block("NSE QUOTE: " + q["symbol"], [
                ("PRICE", "{0} {1}".format(q.get("price"), q.get("currency", "INR"))),
                ("STATUS", q.get("data_status", "")),
                ("PROVIDER", q.get("provider", "")),
                ("SOURCE", q.get("source", "")),
                ("DELAY NOTE", q.get("delay_note", "")),
            ])
        if sub == "history" and rest:
            h = adapter.get_history(rest[0])
            if not h.get("ok"):
                return h, "NSE history unavailable for {0}: {1}".format(rest[0], h.get("error", "DISCONNECTED"))
            return h, render_kv_block("NSE HISTORY: " + h["symbol"], [
                ("BARS", str(len(h.get("bars") or []))),
                ("VALIDATION", str((h.get("validation") or {}).get("validation_status"))),
                ("PROVIDER", h.get("provider", "")),
            ])
        if sub == "sectors":
            s = adapter.get_sectors()
            rows = [[x["sector"], str(x.get("avg_change_pct")), str(x.get("sampled"))] for x in (s.get("sectors") or [])]
            return s, render_table(["SECTOR", "AVG CHG%", "SAMPLED"], rows) if rows else "NSE sectors unavailable."
        if sub == "instruments":
            ins = adapter.get_instruments()
            rows = [[x["symbol"], x["instrument_type"], x["sector"]] for x in (ins.get("instruments") or [])]
            return ins, render_table(["SYMBOL", "TYPE", "SECTOR"], rows)
        if sub == "breadth":
            res = adapter.get_breadth()
            return res, res.get("error") or json.dumps(res, indent=2)
        if sub == "announcements":
            res = adapter.get_announcements(rest[0] if rest else None)
            return res, res.get("error") or json.dumps(res, indent=2)
        if sub == "corporate-actions":
            res = adapter.get_corporate_actions(rest[0] if rest else None)
            return res, res.get("error") or json.dumps(res, indent=2)
        if sub in ("fno", "option-chain"):
            res = adapter.get_option_chain(rest[0] if rest else "NIFTY")
            return res, res.get("error") or json.dumps(res, indent=2)
        return {"usage": "/nse [status|indices|quote <SYM>|history <SYM>|sectors|instruments|providers|breadth|announcements|corporate-actions|fno|option-chain <SYM>]"}, "Usage: /nse [status|indices|quote <SYM>|history <SYM>|sectors|instruments|providers]"

    # --- /monitor, /alerts, /events ---
    if c == "/monitor":
        svc = MarketIntelligenceService(base_dir=base_dir)
        if sub == "start":
            st = svc.monitor.start(run_background=False)
            return st, "Market monitor started (mode={0}, trading_enabled=False).".format(st["mode"])
        if sub == "stop":
            st = svc.monitor.stop()
            return st, "Market monitor stopped."
        if sub == "pause":
            st = svc.monitor.pause()
            return st, "Market monitor paused."
        if sub == "resume":
            st = svc.monitor.resume()
            return st, "Market monitor resumed."
        if sub == "add" and rest:
            res = svc.monitor.add_target(rest[0])
            return res, "Target {0}: added={1} (targets={2})".format(res.get("symbol"), res.get("added"), res.get("symbols")) if res.get("ok") else res.get("error")
        if sub == "remove" and rest:
            res = svc.monitor.remove_target(rest[0])
            return res, "Target {0}: removed={1} (targets={2})".format(res.get("symbol"), res.get("removed"), res.get("symbols"))
        if sub == "history":
            hist = svc.monitor.history(limit=25)
            tbl = [[h.get("timestamp", ""), h.get("monitor_instance_id", ""), h.get("event", ""), str(h.get("ok", "")), str(h.get("events_recorded", 0))] for h in hist]
            return {"history": hist}, render_table(["TIMESTAMP", "INSTANCE", "EVENT", "OK", "EVENTS"], tbl) if tbl else "No monitor execution history recorded yet."
        st = svc.monitor.status()
        return st, render_kv_block("MARKET MONITOR", [(k.upper(), str(v)) for k, v in st.items()])

    if c == "/alerts":
        am = AlertManager(base_dir=base_dir)
        if sub == "configure":
            cfg = am.get_config()
            return cfg, json.dumps(cfg, indent=2)
        if sub == "acknowledge" and rest:
            res = am.acknowledge_alert(rest[0])
            return res, "Acknowledged alert {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Acknowledge failed")
        if sub == "dismiss" and rest:
            res = am.dismiss_alert(rest[0])
            return res, "Dismissed alert {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Dismiss failed")
        if sub == "resolve" and rest:
            res = am.resolve_alert(rest[0])
            return res, "Resolved alert {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Resolve failed")
        st_f = tokens[tokens.index("--status") + 1] if "--status" in tokens and tokens.index("--status") + 1 < len(tokens) else None
        sev_f = tokens[tokens.index("--severity") + 1] if "--severity" in tokens and tokens.index("--severity") + 1 < len(tokens) else None
        sym_f = tokens[tokens.index("--symbol") + 1] if "--symbol" in tokens and tokens.index("--symbol") + 1 < len(tokens) else None
        items = am.list_alerts(limit=20, severity=sev_f, status=st_f, symbol=sym_f)
        rows = [[a.get("alert_id", ""), a.get("status", ""), a.get("severity", ""), a.get("event_type", ""), a.get("symbol", ""), str(a.get("message", ""))[:40]] for a in items]
        return {"alerts": items}, render_table(["ID", "STATUS", "SEV", "TYPE", "SYMBOL", "MESSAGE"], rows) if rows else "No market-intelligence alerts recorded."

    if c == "/events":
        am = AlertManager(base_dir=base_dir)
        if sub == "show" and rest:
            ev = am.get_event(rest[0])
            if not ev:
                return {"ok": False, "error": "not_found"}, "Event '{0}' not found.".format(rest[0])
            return ev, json.dumps(ev, indent=2)
        st_f = tokens[tokens.index("--status") + 1] if "--status" in tokens and tokens.index("--status") + 1 < len(tokens) else None
        sev_f = tokens[tokens.index("--severity") + 1] if "--severity" in tokens and tokens.index("--severity") + 1 < len(tokens) else None
        sym_f = tokens[tokens.index("--symbol") + 1] if "--symbol" in tokens and tokens.index("--symbol") + 1 < len(tokens) else None
        items = am.list_events(symbol=sym_f, severity=sev_f, status=st_f, limit=25)
        rows = [[e.get("event_id", ""), e.get("symbol", ""), e.get("event_type", ""), e.get("severity", ""), e.get("confidence_level", ""), e.get("freshness", ""), str(e.get("detected_at", ""))[:19], e.get("status", "")] for e in items]
        return {"events": items}, render_table(["EVENT ID", "SYMBOL", "TYPE", "SEV", "CONF", "FRESHNESS", "DETECTED", "STATUS"], rows) if rows else "No market events recorded."

    # --- /discover, /strategies, /experiments ---
    if c == "/discover":
        eng = StrategyDiscoveryEngine(base_dir=base_dir)
        obj = " ".join(tokens).strip() or "Strategy discovery"
        res = eng.discover(objective=obj)
        return res, render_kv_block("STRATEGY DISCOVERY", [
            ("OBJECTIVE", obj),
            ("TESTED", str(res.get("total_tested", 0))),
            ("VALIDATED OOS", str(res.get("validated_count", 0))),
            ("REJECTED", str(res.get("rejected_count", 0))),
        ])

    if c == "/strategies":
        reg = StrategyRegistry(base_dir=base_dir)
        if sub == "show" and rest:
            s = reg.get_strategy(rest[0])
            if not s:
                return {"ok": False, "error": "not_found"}, "Strategy '{0}' not found.".format(rest[0])
            return s, json.dumps(s, indent=2)
        if sub == "validate" and rest:
            from strategy_registry import validate_strategy_candidate
            s = reg.get_strategy(rest[0])
            if not s:
                return {"ok": False, "error": "not_found"}, "Strategy '{0}' not found.".format(rest[0])
            ok_v, reasons = validate_strategy_candidate(s)
            return {"ok": ok_v, "strategy_id": rest[0], "reasons": reasons}, "VALID" if ok_v else "INVALID: {0}".format("; ".join(reasons))
        if sub == "experiments" and rest:
            exps = reg.list_experiments(strategy_id=rest[0])
            rows = [[e["experiment_id"], e["status"], e["symbol"], str((e.get("dataset_identity") or {}).get("dataset_id", ""))] for e in exps]
            return {"strategy_id": rest[0], "experiments": exps}, render_table(["EXP_ID", "STATUS", "SYMBOL", "DATASET"], rows) if rows else "No experiments for {0}.".format(rest[0])
        if sub == "performance" and rest:
            s = reg.get_strategy(rest[0])
            if not s:
                return {"ok": False, "error": "not_found"}, "Strategy '{0}' not found.".format(rest[0])
            return s.get("evaluation") or {}, json.dumps(s.get("evaluation") or {}, indent=2)
        if sub == "robustness" and rest:
            s = reg.get_strategy(rest[0])
            if not s:
                return {"ok": False, "error": "not_found"}, "Strategy '{0}' not found.".format(rest[0])
            return s.get("robustness") or {}, json.dumps(s.get("robustness") or {}, indent=2)
        cat_f = tokens[tokens.index("--category") + 1] if "--category" in tokens and tokens.index("--category") + 1 < len(tokens) else None
        st_f = tokens[tokens.index("--status") + 1] if "--status" in tokens and tokens.index("--status") + 1 < len(tokens) else None
        items = reg.list_strategies(status=st_f, category=cat_f, limit=25)
        if not items and not cat_f and not st_f:
            return None  # Let legacy /strategies leaderboard handle if Phase 9.2/10 store is empty
        rows = [[s["strategy_id"], s.get("category", ""), s["status"], s["symbol"], s["strategy_name"], s.get("version", "1.0.0")] for s in items]
        return {"strategies": items}, render_table(["ID", "CATEGORY", "STATUS", "SYMBOL", "STRATEGY", "VER"], rows) if rows else "No matching strategies."

    if c == "/experiments":
        reg = StrategyRegistry(base_dir=base_dir)
        if sub in ("show", "report") and rest:
            e = reg.get_experiment(rest[0])
            if not e:
                return {"ok": False, "error": "not_found"}, "Experiment '{0}' not found.".format(rest[0])
            oos = (e.get("evaluation") or {}).get("out_of_sample") or {}
            txt = render_kv_block("EXPERIMENT REPORT: " + e["experiment_id"], [
                ("STRATEGY", "{0} v{1}".format(e.get("strategy"), e.get("strategy_version", "1.0.0"))),
                ("DATASET ID", str((e.get("dataset_identity") or {}).get("dataset_id", ""))),
                ("PROVIDER / FRESHNESS", "{0} / {1}".format(e.get("provider", ""), e.get("freshness", ""))),
                ("TRADES (OOS)", str(oos.get("trades"))),
                ("TOTAL RETURN %", str(oos.get("total_return_pct"))),
                ("CAGR %", str(oos.get("cagr_pct"))),
                ("MAX DRAWDOWN %", str(oos.get("max_drawdown_pct"))),
                ("SHARPE / SORTINO", "{0} / {1}".format(oos.get("sharpe_ratio"), oos.get("sortino_ratio"))),
                ("CALMAR", str(oos.get("calmar_ratio"))),
                ("STATUS", str(e.get("status"))),
            ])
            return e, txt
        if sub == "compare" and len(rest) >= 2:
            cmp_res = reg.compare_experiments(rest[0], rest[1])
            return cmp_res, json.dumps(cmp_res, indent=2)
        items = reg.list_experiments(limit=20)
        rows = [[e["experiment_id"], e["status"], e["symbol"], e["strategy"], str((e.get("dataset_identity") or {}).get("dataset_id", ""))] for e in items]
        return {"experiments": items}, render_table(["EXP_ID", "STATUS", "SYMBOL", "STRATEGY", "DATASET"], rows) if rows else "No experiments recorded yet."

    # --- /data ---
    if c == "/data":
        import market_data
        reg = market_data.ProviderRegistry(base_dir=base_dir)
        if sub == "validate" and rest:
            res = reg.get_ohlcv(rest[0], timeframe="1d", range_str="3mo")
            if not res.get("ok"):
                return res, "Cannot validate {0}: {1}".format(rest[0], res.get("error", "DISCONNECTED"))
            val = reg.validate_ohlcv_series(res.get("bars") or [], rest[0])
            return val, json.dumps({k: v for k, v in val.items() if k != "clean_bars"}, indent=2)
        if sub == "history" and rest:
            res = reg.get_ohlcv(rest[0], timeframe="1d", range_str="3mo")
            return res, render_kv_block("DATA HISTORY: " + rest[0], [
                ("OK", str(res.get("ok"))),
                ("PROVIDER", str(res.get("provider"))),
                ("STATUS", str(res.get("data_status"))),
                ("BARS", str(len(res.get("bars") or []))),
                ("REASON", str(res.get("selection_reason", ""))),
            ])
        return None

    # --- /portfolio & /risk ---
    if c == "/portfolio":
        pri = PortfolioRiskIntelligence(base_dir=base_dir)
        if sub == "exposure":
            res = pri.exposure_analysis()
            return res, json.dumps(res, indent=2)
        if sub == "correlation":
            res = pri.correlation_analysis()
            return res, json.dumps(res, indent=2)
        if sub == "stress":
            res = pri.stress_analysis()
            return res, json.dumps(res, indent=2)
        if sub == "risk":
            res = pri.risk_report()
            return res, json.dumps(res, indent=2)
        res = pri.overview()
        return res, render_kv_block("PAPER PORTFOLIO OVERVIEW", [
            ("EQUITY", "${0:,.2f}".format(res["equity"])),
            ("CASH", "${0:,.2f} ({1}%)".format(res["cash"], res["cash_pct"])),
            ("INVESTED", "${0:,.2f}".format(res["invested"])),
            ("POSITIONS", str(len(res["positions"]))),
            ("SOURCE", res["metadata"]["data_source"]),
        ])

    if c == "/risk":
        if sub == "report":
            pri = PortfolioRiskIntelligence(base_dir=base_dir)
            res = pri.risk_report()
            return res, json.dumps(res, indent=2)
        return None

    # --- /intelligence ---
    if c == "/intelligence":
        svc = MarketIntelligenceService(base_dir=base_dir)
        mem = ResearchMemoryStore(base_dir=base_dir)
        if sub == "events":
            res = svc.scan_events()
            return res, json.dumps(res, indent=2)[:1500]
        if sub == "alerts":
            items = svc.alerts.list_alerts(limit=15)
            return {"alerts": items}, json.dumps(items, indent=2)[:1500]
        st = {"market_intelligence": svc.get_status(), "memory": mem.stats()}
        return st, render_kv_block("MARCUS INTELLIGENCE STATUS", [
            ("MONITOR MODE", st["market_intelligence"]["monitor"]["mode"]),
            ("MONITOR RUNNING", str(st["market_intelligence"]["monitor"]["running"])),
            ("MEMORY RECORDS", str(st["memory"]["total_records"])),
            ("TRADING ENABLED", "False (paper_only)"),
        ])

    # --- /health, /diagnostics, /verify, /resilience, /safety, /readiness, /logs ---
    if c in ("/health", "/diagnostics"):
        from observability import assess_system_health
        full_flag = "--full" in args
        verify_flag = "--verify" in args
        if c == "/health" and full_flag:
            sh = assess_system_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=False, full=True)
            rows = [(k.upper(), "{0} — {1}".format(v["status"], v["explanation"])) for k, v in sh["components"].items()]
            rows.insert(0, ("OVERALL", sh["overall_status"]))
            return sh, render_kv_block("MARCUS UNIFIED SYSTEM HEALTH (FULL)", rows)
        if c == "/diagnostics" and verify_flag:
            from verification_readiness import verify_all
            sh = assess_system_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=False, full=False)
            ver = verify_all(base_dir=base_dir, persist=True)
            payload = {"health": sh, "verification": ver}
            return payload, render_kv_block("MARCUS DIAGNOSTICS + VERIFICATION", [
                ("HEALTH", sh["overall_status"]),
                ("VERIFICATION", ver["overall_status"]),
                ("CHECKS", "{0} pass / {1} warn / {2} fail / {3} n/v".format(
                    ver["summary"]["pass"], ver["summary"]["warn"], ver["summary"]["fail"], ver["summary"]["not_verifiable"]
                )),
                ("REPORT PATH", ver.get("report_path", "")),
            ])
        hc = probe_all_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=False)
        if sub in ("agents", "mcp", "providers", "memory", "engines"):
            section = hc.get(sub)
            return section, json.dumps(section, indent=2)
        return hc, render_kv_block("MARCUS SYSTEM HEALTH", [
            ("OVERALL", hc["overall_status"]),
            ("AGENTS", "{0} specialist roles".format(hc["agents"]["total"])),
            ("NSE MCP", "{0} ({1})".format(hc["mcp"]["status"], hc["mcp"]["mode"])),
            ("MEMORY", "OK ({0} records)".format(hc["memory"]["stats"].get("total_records", 0)) if hc["memory"]["ok"] else "ERROR"),
            ("ENGINES", "{0}/{1} verified".format(hc["engines"]["verified"], hc["engines"]["total"])),
            ("HERMES", hc["integrations"]["hermes"].get("state", "UNKNOWN")),
            ("CODEX", hc["integrations"]["codex"].get("state", "UNKNOWN")),
        ])

    if c == "/verify":
        from verification_readiness import verify_all, verify_stage
        stage_num = None
        for idx, tok in enumerate(args):
            if tok == "--stage" and idx + 1 < len(args):
                try:
                    stage_num = int(args[idx + 1])
                except ValueError:
                    return {"ok": False, "error": "Invalid stage"}, "Invalid --stage value: {0}".format(args[idx + 1])
        if stage_num is not None:
            res = verify_stage(stage_num, base_dir=base_dir)
            tbl = [[chk["check_id"], chk["component"], chk["status"], chk["explanation"][:55]] for chk in res["checks"]]
            return res, "STAGE {0} VERIFICATION: {1}\n{2}".format(
                stage_num, res["status"], render_table(["CHECK ID", "COMPONENT", "STATUS", "EXPLANATION"], tbl)
            )
        res = verify_all(base_dir=base_dir, persist=True)
        return res, render_kv_block("MARCUS INDEPENDENT VERIFICATION (STAGES 1-5)", [
            ("OVERALL", res["overall_status"]),
            ("PASS / WARN / FAIL / N/V", "{0} / {1} / {2} / {3}".format(
                res["summary"]["pass"], res["summary"]["warn"], res["summary"]["fail"], res["summary"]["not_verifiable"]
            )),
            ("REPORT PATH", res.get("report_path", "")),
        ])

    if c == "/resilience":
        from verification_readiness import run_resilience_diagnostics
        res = run_resilience_diagnostics(base_dir=base_dir)
        tbl = [[s["scenario"], "PASS" if s["passed"] else "FAIL", str(s.get("observed", ""))] for s in res["scenarios"]]
        return res, "RESILIENCE DIAGNOSTICS: {0} ({1}/{2})\n{3}".format(
            res["status"], res["passed"], res["total"], render_table(["SCENARIO", "RESULT", "OBSERVED"], tbl)
        )

    if c == "/safety":
        from verification_readiness import audit_safety_invariants
        res = audit_safety_invariants(permissions_path=permissions_path, base_dir=base_dir)
        tbl = [[chk["check_id"], chk["status"], chk["explanation"][:55]] for chk in res["checks"]]
        return res, "SAFETY INVARIANT AUDIT: {0}\n{1}".format(
            res["status"], render_table(["CHECK ID", "STATUS", "EXPLANATION"], tbl)
        )

    if c == "/readiness":
        from verification_readiness import assess_paper_readiness
        res = assess_paper_readiness(base_dir=base_dir, permissions_path=permissions_path, live_probe=False, persist=True)
        return res, render_kv_block("MARCUS PAPER-TRADING READINESS", [
            ("OUTCOME", res["outcome"]),
            ("SAFETY", res["safety_status"]),
            ("HEALTH", res["health_status"]),
            ("VERIFICATION", res["verification_status"]),
            ("LIVE TRADING AUTHORIZED", str(res["live_trading_authorized"])),
            ("AUTO PAPER ORDER AUTHORIZED", str(res["auto_paper_order_authorized"])),
            ("BLOCKERS", str(len(res["blockers"]))),
            ("WARNINGS", str(len(res["warnings"]))),
            ("MISSING EVIDENCE", str(len(res["missing_evidence"]))),
            ("REPORT PATH", res.get("report_path", "")),
        ])

    # --- /paper, /execution ---
    if c == "/paper":
        from paper_execution import PaperExecutionEngine
        eng = PaperExecutionEngine(base_dir=base_dir, permissions_path=permissions_path)
        ledger = eng._load_ledger()
        if "--audit" in args:
            rec = eng.reconcile_portfolio()
            payload = {"reconciliation": rec, "order_events": ledger["order_events"][-20:], "approvals": ledger["approvals"][-10:]}
            return payload, render_kv_block("PAPER EXECUTION AUDIT", [
                ("RECONCILIATION", rec["status"]),
                ("ISSUES", str(rec["issues_count"])),
                ("ORDER EVENTS", str(len(ledger["order_events"]))),
                ("APPROVALS", str(len(ledger["approvals"]))),
                ("MODE", "PAPER_SIM_ONLY"),
            ])
        if sub == "orders":
            st_filter = None
            for idx, tok in enumerate(args):
                if tok == "--status" and idx + 1 < len(args):
                    st_filter = str(args[idx + 1]).upper()
            orders = list(ledger["orders"].values())
            if st_filter:
                orders = [o for o in orders if str(o.get("status", "")).upper() == st_filter]
            tbl = [[o["order_id"], o["symbol"], o["side"], str(o["qty"]), str(o["limit_price"]), o["status"], o["strategy_id"]] for o in orders[-25:]]
            return {"orders": orders}, render_table(["ORDER ID", "SYMBOL", "SIDE", "QTY", "PRICE", "STATUS", "STRATEGY"], tbl) if tbl else "No paper orders found."
        if sub == "order" and rest:
            o = ledger["orders"].get(rest[0])
            if not o:
                return {"ok": False, "error": "not_found"}, "Paper order '{0}' not found.".format(rest[0])
            return o, json.dumps(o, indent=2)
        if sub == "fills":
            fills = ledger["fills"]
            tbl = [[f["fill_id"], f["order_id"], f["symbol"], f["side"], str(f["qty"]), str(f["exec_price"]), str(f["total_cost"])] for f in fills[-25:]]
            return {"fills": fills}, render_table(["FILL ID", "ORDER ID", "SYMBOL", "SIDE", "QTY", "EXEC PX", "COST"], tbl) if tbl else "No paper fills recorded."
        if sub == "positions":
            pos = ledger["positions"]
            tbl = [[s, str(p["qty"]), str(p["avg_cost"]), str(p["realized_pnl"]), p.get("market_segment", "")] for s, p in pos.items()]
            return {"positions": pos}, render_table(["SYMBOL", "QTY", "AVG COST", "REALIZED PNL", "SEGMENT"], tbl) if tbl else "No open paper positions."
        if sub == "costs":
            costs = ledger["costs"]
            return {"total_costs": ledger["total_costs"], "costs": costs}, render_kv_block("PAPER TRANSACTION COSTS", [
                ("TOTAL ESTIMATED COSTS", str(ledger["total_costs"])),
                ("COST RECORDS", str(len(costs))),
            ])
        if sub == "execution":
            attr = eng.attribution_report()
            return attr, render_kv_block("PAPER EXECUTION REPORT", [
                ("EQUITY", str(attr["portfolio"]["equity"])),
                ("REALIZED PNL", str(attr["portfolio"]["realized_pnl"])),
                ("TOTAL COSTS", str(attr["portfolio"]["total_costs"])),
                ("CLOSED TRADES", str(attr["portfolio"]["closed_trades"])),
                ("WIN RATE", str(attr["portfolio"]["win_rate"])),
                ("PROFIT FACTOR", str(attr["portfolio"]["profit_factor"])),
            ])
        summary = eng.portfolio_summary()
        return summary, render_kv_block("PAPER PORTFOLIO SUMMARY", [(k.upper(), str(v)) for k, v in summary.items() if k != "positions"])

    if c == "/execution":
        from paper_execution import EXECUTION_PROFILES, PaperExecutionEngine
        eng = PaperExecutionEngine(base_dir=base_dir, permissions_path=permissions_path)
        if "--stress-test" in args or sub == "stress-test":
            res = eng.run_execution_stress_test()
            tbl = [[s["scenario"], str(s["slippage_bps"]), str(s["partial_fill_ratio"]), str(s["estimated_slippage_cost"]), str(s["estimated_txn_cost"]), str(s["total_friction"])] for s in res["scenarios"]]
            return res, "EXECUTION STRESS TEST (SIMULATION ASSUMPTIONS)\n" + render_table(
                ["SCENARIO", "SLIP BPS", "FILL RATIO", "SLIP COST", "TXN COST", "TOTAL FRICTION"], tbl
            )
        if "--profile" in args:
            for idx, tok in enumerate(args):
                if tok == "--profile" and idx + 1 < len(args):
                    pname = args[idx + 1]
                    prof = EXECUTION_PROFILES.get(pname)
                    if not prof:
                        return {"ok": False, "error": "unknown_profile"}, "Unknown execution profile: {0}".format(pname)
                    return prof, json.dumps(prof, indent=2)
        tbl = [[k, str(v["slippage_bps"]), str(v["spread_bps"]), str(v["partial_fill_ratio"]), str(v["latency_ms"])] for k, v in EXECUTION_PROFILES.items()]
        return {"profiles": EXECUTION_PROFILES}, render_table(["PROFILE", "SLIP BPS", "SPREAD BPS", "FILL RATIO", "LATENCY MS"], tbl)

    if c == "/connections":
        hc = probe_all_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=False)
        integ = hc.get("integrations", {})
        mcp_hc = hc.get("mcp", {})
        payload = {"integrations": integ, "mcp": mcp_hc}
        return payload, render_kv_block("MARCUS CONNECTIONS", [
            ("HERMES", "{0} (connected={1})".format(integ.get("hermes", {}).get("state", "UNKNOWN"), integ.get("hermes", {}).get("connected", False))),
            ("CODEX", "{0} ({1})".format(integ.get("codex", {}).get("state", "UNKNOWN"), integ.get("codex", {}).get("version", ""))),
            ("NSE MCP", "{0} (mode={1}, official={2})".format(mcp_hc.get("status", "UNKNOWN"), mcp_hc.get("mode", ""), mcp_hc.get("is_official_nse", False))),
        ])

    if c == "/market-data":
        hc = probe_all_health(base_dir=base_dir, permissions_path=permissions_path, live_probe=False)
        provs = hc.get("providers", {}).get("providers", {})
        tbl = [[name, str(info.get("status", "")), str(info.get("freshness", "")), str(info.get("mode", ""))] for name, info in provs.items() if isinstance(info, dict)]
        return hc.get("providers", {}), render_table(["PROVIDER", "STATUS", "FRESHNESS", "MODE"], tbl) if tbl else json.dumps(hc.get("providers", {}), indent=2)

    if c == "/broker":
        from verification_readiness import audit_safety_invariants
        saf = audit_safety_invariants(permissions_path=permissions_path, base_dir=base_dir)
        flags = saf.get("immutable_flags", {})
        return saf, render_kv_block("BROKER & SAFETY POLICY", [
            ("MODE", "PAPER_SIM_ONLY (LIVE_DISABLED)"),
            ("SAFETY AUDIT", saf.get("status", "UNKNOWN")),
            ("LIVE TRADING", str(flags.get("live_trading", False))),
            ("AUTONOMOUS EXECUTION", str(flags.get("autonomous_order_execution", False))),
            ("EXPLICIT USER YES", str(flags.get("require_explicit_user_yes", True))),
            ("SHA256 RISK PASS", str(flags.get("require_sha256_risk_pass", True))),
        ])

    if c == "/logs":
        rows = logger.recent_logs(limit=20)
        tbl = [[r["timestamp"], r["component"], r["status"], r["event"][:45]] for r in rows]
        return {"logs": rows}, render_table(["TIMESTAMP", "COMPONENT", "STATUS", "EVENT"], tbl) if tbl else "No Phase 9.2 logs recorded yet."

    # --- /pipeline ---
    if c == "/pipeline":
        from research_pipeline import ResearchToBacktestPipeline
        pipe = ResearchToBacktestPipeline(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "cancel" and rest:
            res = pipe.cancel_pipeline(rest[0])
            return res, "Cancelled pipeline {0}.".format(rest[0]) if res.get("ok") else res.get("error", "Cancel failed.")
        if sub in ("show", "report") and rest:
            p = pipe.get_pipeline(rest[0])
            if not p:
                return {"ok": False, "error": "not_found"}, "Pipeline '{0}' not found.".format(rest[0])
            txt = render_kv_block("PIPELINE REPORT: " + p["pipeline_id"], [
                ("STATE", str(p.get("status"))),
                ("STRATEGY", "{0} v{1}".format(p.get("strategy_name"), (p.get("candidate") or {}).get("version", "1.0.0"))),
                ("PROVIDER / FRESHNESS", "{0} / {1}".format(p.get("provider"), p.get("freshness"))),
                ("DATASET ID", str((p.get("dataset_identity") or {}).get("dataset_id", ""))),
                ("EXPERIMENT ID", str(p.get("experiment_id", ""))),
                ("DECISION", str(p.get("decision", ""))),
                ("FAILURE REASON", str(p.get("failure_reason") or "None")),
            ])
            return p, txt
        if sub == "run" and rest:
            obj = " ".join(rest)
            sym = tokens[tokens.index("--symbol") + 1] if "--symbol" in tokens and tokens.index("--symbol") + 1 < len(tokens) else "RELIANCE.NS"
            mkt = "nse" if (sym.endswith(".NS") or "india" in obj.lower() or "nse" in obj.lower()) else "us"
            res = pipe.run(obj, sym, market=mkt)
            return res, render_kv_block("STAGE 5 PIPELINE", [
                ("PIPELINE ID", str(res.get("pipeline_id"))),
                ("STATUS", str(res.get("status"))),
                ("DECISION", str(res.get("decision"))),
                ("EXPERIMENT ID", str(res.get("experiment_id"))),
            ])
        items = pipe.list_pipelines(limit=20)
        rows = [[p["pipeline_id"], p["status"], p.get("symbol", ""), p.get("strategy_name", ""), str(p.get("decision") or "-")] for p in items]
        return {"pipelines": items}, render_table(["PIPELINE ID", "STATE", "SYMBOL", "STRATEGY", "DECISION"], rows) if rows else "No research pipelines recorded yet."

    return None


def route_phase9_2_nl(text, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", offline_bars_map=None):
    """Route Phase 9.2 & Phase 10 natural-language requests to actual workflows."""
    q = str(text or "").strip().lower()
    if not q:
        return None
    if ("indian" in q or "india" in q or "nse" in q) and ("research" in q or "momentum" in q or "opportunit" in q):
        from hermes_supervisor import HermesSupervisor
        sup = HermesSupervisor(base_dir=base_dir, permissions_path=permissions_path)
        res = sup.run_multi_agent_research(
            objective=text,
            market="nse",
            strategy="momentum_breakout",
            offline_bars_map=offline_bars_map,
        )
        synth = (res.get("agent_results") or {}).get("research_synthesis_agent") or {}
        txt = render_kv_block("PHASE 10 INDIAN MARKET RESEARCH", [
            ("TASK ID", str(res.get("task_id"))),
            ("STATUS", str(res.get("status"))),
            ("MEMORY ID", str(res.get("memory_record_id", ""))),
            ("SYMBOLS", ", ".join(res.get("symbols") or [])),
            ("DATA SOURCES", ", ".join(res.get("data_sources") or [])),
            ("SYNTHESIS", str(synth.get("summary", ""))),
            ("PAPER PROPOSAL", "Prepared only upon explicit user approval (live_trading: false)"),
        ])
        return res, txt
    if "unusual activity" in q and ("nifty" in q or "nse" in q):
        svc = MarketIntelligenceService(base_dir=base_dir)
        res = svc.scan_events(symbols=["^NSEI", "RELIANCE.NS", "TCS.NS", "HDFCBANK.NS"], offline_bars_map=offline_bars_map)
        return res, json.dumps(res, indent=2)[:1200]
    if "bank nifty" in q and "option" in q:
        return handle_phase9_2_command("/nse", ["option-chain", "BANKNIFTY"], base_dir=base_dir, permissions_path=permissions_path)
    if ("banking" in q and "it" in q and "sector" in q) or ("sector performance" in q):
        return handle_phase9_2_command("/nse", ["sectors"], base_dir=base_dir, permissions_path=permissions_path)
    if "pairs trading" in q and ("nse" in q or "india" in q):
        return handle_phase9_2_command("/research", [text], base_dir=base_dir, permissions_path=permissions_path)
    if "paper portfolio" in q or "review my portfolio" in q or "show my paper portfolio" in q:
        return handle_phase9_2_command("/portfolio", [], base_dir=base_dir, permissions_path=permissions_path)
    if "stress-test" in q or "stress test" in q:
        return handle_phase9_2_command("/portfolio", ["stress"], base_dir=base_dir, permissions_path=permissions_path)
    if "latest research" in q:
        return handle_phase9_2_command("/memory", ["recent"], base_dir=base_dir, permissions_path=permissions_path)
    if "high-volatility" in q or ("strategies" in q and "regime" in q):
        return handle_phase9_2_command("/strategies", [], base_dir=base_dir, permissions_path=permissions_path)
    return None
