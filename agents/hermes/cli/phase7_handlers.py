#!/usr/bin/env python3
"""Phase 7 Command Handlers for Marcus Interactive Terminal.

Python 3.8+ standard-library only. Hermes-optional.
Wires Core, Market Intelligence, Quantitative Research, Paper Controls,
Extensibility, and DevOps commands to actual existing MARCUS backends.
Never fabricates live prices, connectivity, or unimplemented results.
"""

import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))

for p in (
    HERMES_DIR,
    os.path.join(ROOT, "trader-data"),
    os.path.join(ROOT, "trader-quant"),
    os.path.join(ROOT, "trader-regime"),
    os.path.join(ROOT, "trader-portfolio"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import bus  # noqa: E402
import engine_registry  # noqa: E402
import hermes_supervisor  # noqa: E402
import intelligence as intel_mod  # noqa: E402
import llm_runtime  # noqa: E402
import market_data  # noqa: E402
import paper_sim  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
import registry as agent_registry  # noqa: E402
from cli import agent_orchestrator as orch  # noqa: E402
from cli import interactive_shell as ishell  # noqa: E402
from cli import service_adapters as adapters  # noqa: E402
from cli import tool_registry as tool_reg  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def _ascii_sparkline(closes, width=30):
    if not closes:
        return ""
    vals = [float(x) for x in closes[-width:]]
    lo, hi = min(vals), max(vals)
    chars = "._-:=+*#%@"
    if hi <= lo:
        return "=" * len(vals)
    return "".join(chars[min(len(chars) - 1, int((v - lo) / (hi - lo) * (len(chars) - 1)))] for v in vals)


def handle_phase7_command(cmd, args, sess, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    """Dispatch Phase 7 (and Phase 9.2) commands; returns (payload, text) or None if not handled here."""
    c = str(cmd or "").lower()
    tokens = list(args or [])

    if c in ("/memory", "/nse", "/monitor", "/alerts", "/events", "/discover", "/experiments", "/intelligence", "/diagnostics", "/research", "/agents", "/tasks", "/data", "/strategies", "/portfolio", "/risk", "/health", "/logs", "/supervisor", "/pipeline", "/verify", "/resilience", "/safety", "/readiness", "/paper", "/execution", "/connections", "/market-data", "/broker"):
        from cli import phase9_2_handlers as p92
        res92 = p92.handle_phase9_2_command(c, tokens, sess=sess, base_dir=base_dir, permissions_path=permissions_path, pal=pal)
        if res92 is not None:
            return res92

    # --- Core ---
    if c in ("/version", "/ver"):
        data = {"marcus_version": ishell.MARCUS_VERSION, "contract_version": agent_registry.CONTRACT_VERSION, "frozen_phases": ["Phase 2", "Phase 3", "Phase 4", "Phase 5 (Accepted w/ Limitations)"]}
        return data, render_kv_block("MARCUS VERSION", [("VERSION", data["marcus_version"]), ("CONTRACT", data["contract_version"]), ("BASELINE", ", ".join(data["frozen_phases"]))])

    if c in ("/theme", "/settings"):
        settings = ishell.load_cli_settings(base_dir)
        if c == "/theme":
            if not tokens:
                return {"theme": settings.get("theme"), "available": list(ishell.VALID_THEMES)}, "Current theme: {0} (available: {1})".format(settings.get("theme"), ", ".join(ishell.VALID_THEMES))
            th = tokens[0].lower()
            if th not in ishell.VALID_THEMES:
                return {"error": "invalid_theme"}, "Invalid theme '{0}'. Choose from: {1}".format(th, ", ".join(ishell.VALID_THEMES))
            settings["theme"] = th
            ishell.save_cli_settings(settings, base_dir)
            return settings, "Theme updated to '{0}'.".format(th)
        sub = tokens[0].lower() if tokens else "show"
        if sub == "set" and len(tokens) >= 3:
            k, v = tokens[1], tokens[2]
            if k == "theme" and v.lower() not in ishell.VALID_THEMES:
                return {"error": "invalid_theme"}, "Invalid theme '{0}'.".format(v)
            settings[k] = True if v.lower() == "true" else (False if v.lower() == "false" else v)
            ishell.save_cli_settings(settings, base_dir)
            return settings, "Setting '{0}' updated to {1}.".format(k, settings[k])
        return settings, render_kv_block("TERMINAL SETTINGS", [(k.upper(), str(v)) for k, v in settings.items()])

    if c == "/approvals":
        risk_path = os.path.join(base_dir, "state", "risk.json")
        rdoc = _read_json(risk_path)
        perms = bus.load_permissions(permissions_path) if os.path.isfile(permissions_path) else {}
        pairs = [
            ("REQUIRE EXPLICIT YES", str(perms.get("require_explicit_user_yes", True))),
            ("REQUIRE SHA256 RISK PASS", str(perms.get("require_sha256_risk_pass", True))),
            ("RISK FILE", risk_path if rdoc else "None recorded"),
            ("LAST RISK DATE", str((rdoc or {}).get("date", "N/A"))),
            ("LAST RESULTS COUNT", str(len((rdoc or {}).get("results") or []))),
        ]
        return {"permissions": perms, "risk": rdoc}, render_kv_block("APPROVALS & RISK GATE", pairs)

    # --- Market Intelligence ---
    if c == "/watchlist":
        wl_path = os.path.join(base_dir, "watchlist.json")
        doc = _read_json(wl_path)
        if not doc:
            return {"status": "EMPTY", "watchlist": []}, "No watchlist.json found at {0}.".format(wl_path)
        return doc, json.dumps(doc, indent=2)[:1200]

    if c in ("/market", "/quote", "/chart"):
        if c in ("/quote", "/chart") and not tokens:
            return {"error": "missing_symbol"}, "Usage: {0} <SYMBOL> [--offline <path>]".format(c)
        mkt_reg = market_data.ProviderRegistry(base_dir=base_dir)
        if c == "/market":
            mkt_arg = tokens[0].lower() if tokens and not tokens[0].startswith("--") else "india"
            if mkt_arg in ("hours", "overview"):
                mkt_arg = "india"
            if "--offline" in tokens:
                px_doc = _read_json(os.path.join(base_dir, "prices.json"), {})
                raw_px = px_doc.get("prices") if isinstance(px_doc.get("prices"), dict) else (px_doc or {})
                if not raw_px:
                    return {"status": "DISCONNECTED", "prices": {}}, "MARKET DATA: DISCONNECTED (no local prices.json)."
                rows = [[str(k), str(v.get("price") if isinstance(v, dict) else v), "CACHED", "local_cache"] for k, v in sorted(raw_px.items())]
                return {"status": "CACHED", "prices": raw_px}, render_table(["SYMBOL", "PRICE", "STATUS", "PROVIDER"], rows, ["left", "right", "left", "left"])
            ov = mkt_reg.get_market_overview(mkt_arg)
            if not ov.get("ok"):
                return ov, "MARKET DATA: DISCONNECTED (unable to reach external market data providers)."
            rows = []
            for q in ov["quotes"]:
                if q.get("ok"):
                    chg = "{0:+.2f}%".format(q["change_pct"]) if q.get("change_pct") is not None else "N/A"
                    rows.append([
                        q["instrument"], str(q.get("price")), chg,
                        q.get("exchange", ""), q.get("data_status", ""),
                        q.get("provider", ""), q.get("timestamp", ""),
                        "OPEN" if q.get("market_open") else "CLOSED",
                    ])
                else:
                    rows.append([q.get("instrument", "?"), "ERR", "-", q.get("exchange", ""), "DISCONNECTED", "NONE", q.get("retrieved_at", ""), "-"])
            hdr = ["SYMBOL", "PRICE", "CHG%", "EXCH", "STATUS", "PROVIDER", "TIMESTAMP", "MKT"]
            return ov, render_table(hdr, rows, ["left", "right", "right", "left", "left", "left", "left", "left"])

        sym = tokens[0].upper()
        off_path = tokens[tokens.index("--offline") + 1] if "--offline" in tokens and tokens.index("--offline") + 1 < len(tokens) else None
        if off_path:
            loaded = orch._load_bars_with_provenance(sym, base_dir=base_dir, offline_path=off_path)
            if not loaded["ok"]:
                return loaded, "Market data unavailable for {0}: {1}".format(sym, loaded["reason"])
            bars = loaded["bars"]
            last = bars[-1]
            prov = loaded["provenance"]
            if c == "/chart":
                spark = _ascii_sparkline([b["close"] for b in bars])
                return {"symbol": sym, "provenance": prov, "sparkline": spark, "last_close": last["close"]}, "{0} ({1} | {2})\nClose: {3} | Sparkline: {4}".format(sym, prov["data_class"], prov["provider"], last["close"], spark)
            pairs = [
                ("SYMBOL", sym),
                ("EXCHANGE", str(prov["exchange"])),
                ("CLOSE", str(last["close"])),
                ("TIMESTAMP", str(prov["timestamp"])),
                ("TIMEZONE", str(prov["timezone"])),
                ("DATA CLASS", str(prov["data_class"])),
                ("PROVIDER", str(prov["provider"])),
            ]
            return {"symbol": sym, "bar": last, "provenance": prov}, render_kv_block("QUOTE (OFFLINE FIXTURE)", pairs)

        if c == "/chart":
            hist = mkt_reg.get_ohlcv(sym, timeframe="1d", range_str="3mo")
            if not hist.get("ok") or not hist.get("bars"):
                return hist, "MARKET DATA: DISCONNECTED for {0} ({1})".format(sym, hist.get("error", "no bars"))
            bars = hist["bars"]
            spark = _ascii_sparkline([b["close"] for b in bars])
            last = bars[-1]
            return {"symbol": hist["instrument"], "provenance": hist, "sparkline": spark, "last_close": last["close"]}, (
                "{0} ({1} | {2} | {3} | MKT={4})\nClose: {5} | Timestamp: {6} | Retrieved: {7}\nSparkline: {8}"
            ).format(
                hist["instrument"], hist["exchange"], hist["data_status"], hist["provider"],
                "OPEN" if hist["market_open"] else "CLOSED", last["close"],
                hist["timestamp"], hist["retrieved_at"], spark,
            )

        q = mkt_reg.get_quote(sym)
        if not q.get("ok"):
            return q, "MARKET DATA: DISCONNECTED for {0} ({1})".format(sym, q.get("error", "unavailable"))
        pairs = [
            ("INSTRUMENT", str(q["instrument"])),
            ("EXCHANGE", str(q["exchange"])),
            ("PRICE", "{0} {1}".format(q.get("price"), q.get("currency", ""))),
            ("CHANGE %", "{0:+.2f}%".format(q["change_pct"]) if q.get("change_pct") is not None else "N/A"),
            ("DATA STATUS", str(q["data_status"])),
            ("PROVIDER", str(q["provider"])),
            ("TIMESTAMP", str(q["timestamp"])),
            ("RETRIEVED AT", str(q["retrieved_at"])),
            ("FRESHNESS (s)", str(q.get("freshness_seconds"))),
            ("MARKET OPEN", "{0} ({1})".format(q["market_open"], q.get("market_session_state", ""))),
        ]
        return q, render_kv_block("MARKET QUOTE (PROVENANCE VERIFIED)", pairs)

    if c in ("/sector", "/exposure"):
        paths = intel_mod.default_paths(base_dir)
        pf_view = intel_mod.build_portfolio_view(paths)
        psim_pf = _read_json(os.path.join(base_dir, "state", "paper_sim_portfolio.json"), {"cash": 0.0, "positions": []})
        total_eq = float(pf_view.get("total_equity") or 0.0)
        weights = {}
        for p in psim_pf.get("positions") or []:
            tkr = str(p.get("ticker", "")).upper()
            cost = sum(float(l.get("cost", 0.0)) for l in (p.get("lots") or []))
            if tkr and total_eq > 0:
                weights[tkr] = round(cost / total_eq, 6)
        exp = p4_risk.analyze_portfolio_exposure(weights=weights, weight_kind="target_weights") if weights else {"status": "EMPTY_PORTFOLIO"}
        return {"portfolio": pf_view, "exposure": exp}, json.dumps(exp, indent=2)

    if c == "/drawdown":
        psim_pf = _read_json(os.path.join(base_dir, "state", "paper_sim_portfolio.json"), {"cash": 0.0})
        paths = intel_mod.default_paths(base_dir)
        rk = intel_mod.build_risk_report(paths)
        return rk, render_kv_block("DRAWDOWN & RISK", [("MAX DRAWDOWN USD", str(rk.get("max_drawdown_usd"))), ("MAX DRAWDOWN PCT", str(rk.get("max_drawdown_pct"))), ("CASH", str(psim_pf.get("cash", 0.0)))])

    if c == "/cancel":
        if not tokens:
            return {"error": "missing_order_id"}, "Usage: /cancel <order_id> --yes"
        oid = tokens[0]
        if "--yes" not in tokens:
            return {"ok": False, "status": "CONFIRMATION_REQUIRED", "order_id": oid}, "Confirmation required: re-run `/cancel {0} --yes` to cancel this working paper order.".format(oid)
        ldg_path = os.path.join(base_dir, "state", "paper_sim_ledger.json")
        res = paper_sim.cancel_working_order(oid, ledger_path=ldg_path)
        return res, "Cancelled working paper order {0} (status={1}).".format(res.get("order_id"), res.get("status"))

    # --- Unavailable / External ---
    if c in ("/liquidity", "/alpha"):
        return {"ok": False, "status": "UNAVAILABLE", "command": c}, "{0} is NOT IMPLEMENTED in this MARCUS release (no fabricated engine).".format(c)

    if c in ("/think", "/mcp", "/plugins", "/extensions", "/models", "/model"):
        models = llm_runtime.probe_llm_providers()
        if c == "/think":
            prompt = " ".join(tokens).strip()
            if not prompt:
                return models, "Usage: /think <question or research prompt>"
            res = llm_runtime.infer(prompt)
            if not res.get("ok"):
                return res, "External LLM unavailable: {0}\n{1}".format(res.get("error"), res.get("setup_instructions") or "")
            return res, "[{0} | {1}]\n{2}".format(res["provider"], res["model"], res["response"])
        if c == "/model" and tokens:
            settings = ishell.load_cli_settings(base_dir)
            settings["active_model"] = tokens[0]
            ishell.save_cli_settings(settings, base_dir)
            return {"active_model": tokens[0], "external_probe": models}, "Active model preference set to '{0}'.".format(tokens[0])
        if c in ("/mcp",):
            sub = tokens[0].lower() if tokens else "status"
            rep = tool_reg.probe_mcp_servers()
            return rep, "{0} ({1}): {2}".format(sub.upper(), rep["status"], rep["note"])
        if c in ("/plugins",):
            return {"status": "NONE_CONFIGURED", "items": []}, "No external PLUGINS configured in this offline environment."
        return models, json.dumps(models, indent=2)

    if c == "/engines":
        sub = tokens[0].lower() if tokens else "list"
        if sub == "info" and len(tokens) >= 2:
            info = engine_registry.get_engine(tokens[1])
            if not info:
                return {"error": "not_found"}, "Unknown engine: {0}".format(tokens[1])
            return info, render_kv_block("ENGINE: {0}".format(info["engine_name"]), [(k.upper(), str(v)) for k, v in info.items()])
        verify = (sub == "verify")
        items = engine_registry.list_engines(verify_cli=verify)
        rows = [[e["engine_name"], e["execution_status"], ", ".join(e["operations"]), e["purpose"][:48]] for e in items]
        return {"total": len(items), "engines": items}, render_table(["ENGINE", "STATUS", "OPERATIONS", "PURPOSE"], rows, ["left", "left", "left", "left"])

    if c == "/health":
        sup = hermes_supervisor.HermesSupervisor(base_dir=base_dir, permissions_path=permissions_path)
        hc = sup.health_check()
        mkt_hc = market_data.ProviderRegistry(base_dir=base_dir).health_summary(live_probe=("--live" in tokens))
        engs = engine_registry.list_engines(verify_cli=False)
        ldg = _read_json(os.path.join(base_dir, "state", "paper_sim_ledger.json"), {"fills": [], "working_orders": []})
        rk_doc = _read_json(os.path.join(base_dir, "state", "risk.json"), {"results": []})
        rej_cnt = sum(1 for r in (rk_doc.get("results") or []) if r.get("verdict") != "PASS")
        pairs = [
            ("PERMISSIONS", "OK" if hc["permissions_ok"] else "BLOCKED"),
            ("HERMES", hc["hermes"].get("state", "UNKNOWN")),
            ("CODEX", hc["codex"].get("state", "UNKNOWN")),
            ("LLM", "{0} ({1})".format(hc["llm"].get("active_provider"), hc["llm"].get("active_model")) if hc["llm"].get("connected") else "UNAUTHENTICATED"),
            ("MARKET DATA", mkt_hc["market_data_banner"]),
            ("ENGINES", "{0}/{1} AVAILABLE".format(sum(1 for e in engs if e["exists"]), len(engs))),
            ("AGENTS", "{0}/{1} AVAILABLE".format(hc["available_agents"], hc["total_agents"])),
            ("PAPER FILLS", str(len(ldg.get("fills") or []))),
            ("RISK REJECTIONS", str(rej_cnt)),
        ]
        return {"supervisor": hc, "market_data": mkt_hc, "engines_count": len(engs)}, render_kv_block("MARCUS OBSERVABILITY HEALTH", pairs)

    if c == "/data":
        sub = tokens[0].lower() if tokens else "status"
        reg = market_data.ProviderRegistry(base_dir=base_dir)
        if sub == "providers":
            hc = reg.health_summary(live_probe=("--live" in tokens))
            rows = [[pid, str(info.get("status")), str(info.get("data_status", "-")), str(info.get("latency_ms", "-"))] for pid, info in sorted(hc["providers"].items())]
            return hc, render_table(["PROVIDER", "STATUS", "DATA CLASS", "LATENCY(ms)"], rows, ["left", "left", "left", "right"])
        if sub == "freshness":
            cache = reg._load_cache()
            quotes = cache.get("quotes") or {}
            if not quotes:
                return {"quotes": {}}, "No cached quotes in {0}.".format(reg.cache_path)
            rows = [[sym, str(entry["data"].get("data_status")), str(entry["data"].get("timestamp")), str(entry["data"].get("freshness_seconds"))] for sym, entry in sorted(quotes.items())]
            return cache, render_table(["SYMBOL", "STATUS", "TIMESTAMP", "FRESHNESS(s)"], rows, ["left", "left", "left", "right"])
        hc = reg.health_summary(live_probe=("--live" in tokens))
        return hc, render_kv_block("MARKET DATA STATUS", [("BANNER", hc["market_data_banner"]), ("CACHE PATH", reg.cache_path), ("QUOTE TTL(s)", str(reg.quote_ttl_seconds))])

    if c == "/tasks":
        q = bus._read_queue(os.path.join(base_dir, "state", "tasks.json"))
        tasks = q.get("tasks") or []
        if not tasks:
            return {"tasks": []}, "No tasks recorded in MARCUS Task Bus."
        rows = [[t.get("task_id"), t.get("task_type"), t.get("status"), str(t.get("assigned_to", "-"))] for t in tasks[-20:]]
        return {"tasks": tasks}, render_table(["TASK ID", "TYPE", "STATUS", "ASSIGNED TO"], rows, ["left", "left", "left", "left"])

    if c == "/research":
        obj = " ".join(tokens).strip() or "NSE momentum opportunities"
        sup = hermes_supervisor.HermesSupervisor(base_dir=base_dir, permissions_path=permissions_path)
        rep = sup.run_research_workflow(obj)
        if not rep.get("ok"):
            return rep, "Research workflow failed ({0}): {1}".format(rep.get("status"), rep.get("error"))
        rows = [[a["symbol"], str(a["bars_count"]), str(a["regime"]), str(a["ewma_vol"]), str(a["total_return_pct"]), str(a["sharpe_ratio"]), str(a["max_drawdown_pct"])] for a in rep["analyses"]]
        hdr = ["SYMBOL", "BARS", "REGIME", "EWMA VOL", "RET%", "SHARPE", "MAXDD%"]
        summary = "RESEARCH REPORT ({0}) | Strategy={1} | Universe={2}\nCritic: {3}".format(
            rep["run_id"], rep["strategy"], ", ".join(rep["universe"]), "; ".join(rep["critic_review"])
        )
        return rep, summary + "\n" + render_table(hdr, rows, ["left", "right", "left", "right", "right", "right", "right"])

    # --- Extensibility & DevOps ---
    if c == "/tools":
        sub = tokens[0].lower() if tokens else "list"
        if sub == "search":
            q = " ".join(tokens[1:]).strip()
            items = tool_reg.list_tools(query=q)
            rows = [[i["tool_id"], i["kind"], i["path"], i["status"]] for i in items]
            return {"query": q, "tools": items}, render_table(["TOOL ID", "KIND", "PATH", "STATUS"], rows, ["left", "left", "left", "left"]) if rows else "No tools matching '{0}'.".format(q)
        if sub == "info" and len(tokens) >= 2:
            info = tool_reg.get_tool_info(tokens[1])
            if info is None:
                return {"error": "not_found"}, "Unknown tool: {0}".format(tokens[1])
            return info, render_kv_block("TOOL INFO: {0}".format(info["tool_id"]), [(k.upper(), str(v)) for k, v in info.items()])
        items = tool_reg.list_tools()
        rows = [[i["tool_id"], i["path"], i["status"]] for i in items]
        return {"tools": items}, render_table(["TOOL / ENGINE", "PATH", "STATUS"], rows, ["left", "left", "left"])

    if c == "/hooks":
        return {"hooks": ["permissions_guard (pre-execution)", "sha256_risk_gate (pre-paper-sim)"]}, "Active safety hooks: permissions_guard, sha256_risk_gate."

    if c == "/logs":
        tlog = os.path.join(base_dir, "state", "marcus_telemetry.jsonl")
        if not os.path.isfile(tlog):
            return {"logs": []}, "No telemetry logs recorded yet at {0}.".format(tlog)
        with open(tlog, "r", encoding="utf-8") as fh:
            lines = fh.read().splitlines()[-15:]
        return {"logs": lines}, "\n".join(lines) if lines else "Telemetry log is empty."

    if c == "/debug":
        settings = ishell.load_cli_settings(base_dir)
        settings["debug"] = not bool(settings.get("debug", False))
        ishell.save_cli_settings(settings, base_dir)
        return settings, "Debug mode: {0}.".format("ON" if settings["debug"] else "OFF")

    if c == "/cost":
        ldg = _read_json(os.path.join(base_dir, "state", "paper_sim_ledger.json"), {"fills": []})
        fills = ldg.get("fills") or []
        total_comm = round(sum(float(f.get("commission", 0.0)) for f in fills), 2)
        return {"fills_count": len(fills), "total_commissions": total_comm}, "Simulated paper commissions across {0} fills: ${1:.2f}".format(len(fills), total_comm)

    if c == "/diff":
        proc = subprocess.run(["git", "status", "--short"], cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
        out = proc.stdout.strip() or "(clean)"
        return {"returncode": proc.returncode, "status": out}, out

    if c == "/init":
        st_dir = os.path.join(base_dir, "state")
        os.makedirs(st_dir, exist_ok=True)
        return {"initialized": st_dir}, "Initialized state directory at {0} (existing configs untouched).".format(st_dir)

    if c in ("/scanner", "/scan"):
        return adapters.run_scanner_adapter(tokens, base_dir=base_dir)
    if c in ("/analyze", "/volatility", "/vol"):
        return adapters.run_volatility_or_analyze_adapter(c, tokens, base_dir=base_dir)
    if c in ("/correlation", "/corr"):
        return adapters.run_correlation_adapter(tokens, base_dir=base_dir)
    if c in ("/review", "/critic", "/explain"):
        return adapters.run_review_critic_explain_adapter(c, base_dir=base_dir)
    if c == "/attribution":
        return adapters.run_attribution_adapter(base_dir=base_dir)
    if c in ("/news", "/events"):
        return adapters.run_news_or_events_adapter(c, tokens)
    if c in ("/breadth", "/montecarlo", "/mc", "/allocation", "/alloc", "/factor", "/test"):
        return {
            "ok": True,
            "status": "ENGINE_CLI_AVAILABLE",
            "command": c,
            "note": "Use `/ask <question>` or invoke the underlying engine script directly.",
        }, "Command {0} is backed by an operational engine; run via `/ask ...` or its engine CLI.".format(c)

    return None
