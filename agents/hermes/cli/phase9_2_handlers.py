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
        orch = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
        if sub == "show" and rest:
            t = orch.get_task(rest[0])
            if not t:
                return {"ok": False, "error": "not_found"}, "Research task '{0}' not found.".format(rest[0])
            return t, json.dumps(t, indent=2)[:2000]
        tasks = orch.list_tasks(limit=15)
        rows = [[t["task_id"], t["status"], t["market"], ", ".join(t.get("symbols") or []), t["objective"][:40]] for t in tasks]
        return {"tasks": tasks}, render_table(["TASK_ID", "STATUS", "MKT", "SYMBOLS", "OBJECTIVE"], rows) if rows else "No research tasks recorded yet."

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

    # --- /monitor & /alerts ---
    if c == "/monitor":
        svc = MarketIntelligenceService(base_dir=base_dir)
        if sub == "start":
            st = svc.monitor.start(run_background=False)
            return st, "Market monitor started (mode={0}, trading_enabled=False).".format(st["mode"])
        if sub == "stop":
            st = svc.monitor.stop()
            return st, "Market monitor stopped."
        st = svc.monitor.status()
        return st, render_kv_block("MARKET MONITOR", [(k.upper(), str(v)) for k, v in st.items()])

    if c == "/alerts":
        am = AlertManager(base_dir=base_dir)
        if sub == "configure":
            cfg = am.get_config()
            return cfg, json.dumps(cfg, indent=2)
        items = am.list_alerts(limit=15)
        rows = [[a.get("alert_id", ""), a.get("severity", ""), a.get("event_type", ""), a.get("symbol", ""), a.get("message", "")[:45]] for a in items]
        return {"alerts": items}, render_table(["ID", "SEV", "TYPE", "SYMBOL", "MESSAGE"], rows) if rows else "No market-intelligence alerts recorded."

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
        items = reg.list_strategies(limit=20)
        if not items:
            return None  # Let legacy /strategies leaderboard handle if Phase 9.2 store is empty
        rows = [[s["strategy_id"], s["status"], s["symbol"], s["strategy_name"], s.get("epistemic_label", "")] for s in items]
        return {"strategies": items}, render_table(["ID", "STATUS", "SYMBOL", "STRATEGY", "LABEL"], rows)

    if c == "/experiments":
        reg = StrategyRegistry(base_dir=base_dir)
        if sub == "show" and rest:
            e = reg.get_experiment(rest[0])
            if not e:
                return {"ok": False, "error": "not_found"}, "Experiment '{0}' not found.".format(rest[0])
            return e, json.dumps(e, indent=2)
        if sub == "compare" and len(rest) >= 2:
            cmp_res = reg.compare_experiments(rest[0], rest[1])
            return cmp_res, json.dumps(cmp_res, indent=2)
        items = reg.list_experiments(limit=20)
        rows = [[e["experiment_id"], e["status"], e["symbol"], e["strategy"], str(e.get("regime", ""))] for e in items]
        return {"experiments": items}, render_table(["EXP_ID", "STATUS", "SYMBOL", "STRATEGY", "REGIME"], rows) if rows else "No experiments recorded yet."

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

    # --- /health, /diagnostics, /logs ---
    if c in ("/health", "/diagnostics"):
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

    if c == "/logs":
        rows = logger.recent_logs(limit=20)
        tbl = [[r["timestamp"], r["component"], r["status"], r["event"][:45]] for r in rows]
        return {"logs": rows}, render_table(["TIMESTAMP", "COMPONENT", "STATUS", "EVENT"], tbl) if tbl else "No Phase 9.2 logs recorded yet."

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
