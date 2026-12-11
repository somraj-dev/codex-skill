#!/usr/bin/env python3
"""Multi-Agent Orchestration Layer for Marcus Phase 6A Stage 3.

Python 3.8+ standard-library only. Hermes-optional.
Discovers actual available agents from registry.py, validates capabilities,
selects agents per workflow, executes real existing Phase 1-5 backends,
and preserves provenance without duplicating trading math.
"""

import json
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))
DATA_DIR = os.path.join(ROOT, "trader-data")
QUANT_DIR = os.path.join(ROOT, "trader-quant")

for p in (HERMES_DIR, DATA_DIR, QUANT_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import integrations  # noqa: E402
import intelligence as intel_mod  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
import registry as agent_registry  # noqa: E402

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def discover_available_agents(permissions_path="agents/hermes/permissions.yaml"):
    """Return real-time availability map from registry.list_agents()."""
    agents = agent_registry.list_agents(permissions_path=permissions_path)
    return {a["agent_id"]: a for a in agents}


def select_agents_for_workflow(workflow_name, permissions_path="agents/hermes/permissions.yaml"):
    """Select required agents and verify each is genuinely AVAILABLE."""
    mapping = {
        "orchestrator.asset_analysis": ["research_agent", "strategy_agent"],
        "orchestrator.strategy_research": ["research_agent", "strategy_agent", "validation_agent", "risk_agent"],
        "orchestrator.research": ["research_agent", "strategy_agent", "validation_agent", "risk_agent"],
        "risk.portfolio": ["risk_agent", "performance_audit_agent"],
        "risk.drawdown": ["risk_agent", "performance_audit_agent"],
        "market.regime": ["research_agent"],
        "market.volatility": ["research_agent", "strategy_agent"],
        "market.correlation": ["research_agent", "strategy_agent"],
        "research.backtest": ["strategy_agent", "validation_agent"],
        "research.walkforward": ["strategy_agent", "validation_agent"],
        "research.explain_backtest": ["validation_agent", "performance_audit_agent"],
        "research.review": ["validation_agent", "performance_audit_agent"],
        "paper.status": ["execution_monitoring_agent", "performance_audit_agent"],
        "paper.orders": ["execution_monitoring_agent"],
        "paper.positions": ["execution_monitoring_agent"],
        "paper.pnl": ["performance_audit_agent"],
        "paper.reconcile": ["execution_monitoring_agent", "performance_audit_agent"],
    }
    needed = mapping.get(workflow_name, ["supervisor_agent"])
    avail_map = discover_available_agents(permissions_path=permissions_path)
    selected = []
    unavailable = []
    for aid in needed:
        desc = avail_map.get(aid)
        if desc and desc.get("availability") == "AVAILABLE":
            selected.append(desc)
        else:
            unavailable.append({"agent_id": aid, "status": desc.get("availability") if desc else "NOT_FOUND"})
    return selected, unavailable


def probe_external_models():
    """Truthfully probe optional external Codex/Hermes integrations without fabricating connectivity."""
    providers = {}
    any_connected = False
    for name, fn in (("codex", integrations.probe_codex_status), ("hermes", integrations.probe_hermes_status)):
        try:
            info = fn(repo_root=ROOT)
        except Exception as exc:
            info = {"status": "UNAVAILABLE", "configured": False, "error": str(exc)}
        st = info.get("status", "UNAVAILABLE")
        providers[name] = {
            "status": st,
            "configured": bool(info.get("configured", False)),
            "detail": info.get("detail") or info.get("error"),
        }
        if st == "CONNECTED":
            any_connected = True
    return {"available": any_connected, "providers": providers}


def _find_offline_fixture(symbol):
    """Locate deterministic offline fixture if present in tests/fixtures; never invent prices."""
    sym_clean = str(symbol or "").upper().replace("^", "")
    candidates = [
        os.path.join(ROOT, "tests", "fixtures", "trader-data", "{0}_1d.json".format(sym_clean)),
        os.path.join(ROOT, "tests", "fixtures", "trader-data", "{0}.NS_1d.json".format(sym_clean)),
        os.path.join(ROOT, "tests", "fixtures", "trader-data", "{0}.json".format(sym_clean)),
        os.path.join(ROOT, "tests", "fixtures", "marcus_phase2", "{0}_1d.json".format(sym_clean)),
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return None


def _load_bars_with_provenance(symbol, base_dir="trader", offline_path=None):
    """Load OHLCV bars via trader-data/data.py or offline fixture with full provenance."""
    import data as data_mod
    sym = str(symbol or "").upper()
    fpath = offline_path or _find_offline_fixture(sym)
    if fpath:
        mkt = "nse" if (sym.endswith(".NS") or sym.startswith("^NSE")) else "us"
        series = data_mod.fetch_series(sym, market=mkt, interval="1d", offline_path=fpath)
        bars = series.get("bars") or []
        return {
            "ok": True,
            "bars": bars,
            "series": series,
            "provenance": {
                "data_class": "SYNTHETIC_FIXTURE" if "fixtures" in fpath else "OFFLINE_FILE",
                "provider": series.get("provider", "offline"),
                "instrument": sym,
                "exchange": "NSE" if mkt == "nse" else "US",
                "timestamp": bars[-1].get("timestamp_local") if bars else None,
                "timezone": series.get("timezone"),
                "freshness": "offline_fixture",
                "warnings": list((series.get("quality") or {}).get("warnings") or []),
            },
        }
    return {
        "ok": False,
        "bars": [],
        "series": None,
        "reason": "No local/offline market data fixture available for {0}. Pass --offline <path> or use live/delayed fetch explicitly.".format(sym),
        "provenance": {
            "data_class": "UNAVAILABLE",
            "provider": None,
            "instrument": sym,
            "exchange": "NSE" if (sym.endswith(".NS") or sym.startswith("^NSE")) else "UNKNOWN",
            "timestamp": None,
            "timezone": None,
            "freshness": "unavailable",
            "warnings": ["No market data loaded; prices were not invented."],
        },
    }


def run_workflow(
    workflow_name,
    entities,
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    offline_map=None,
):
    """Execute a read-only analytical or paper-inspection workflow via real MARCUS engines."""
    selected, unavailable = select_agents_for_workflow(workflow_name, permissions_path=permissions_path)
    if unavailable:
        return {
            "ok": False,
            "status": "AGENT_UNAVAILABLE",
            "workflow": workflow_name,
            "selected_agents": [a["agent_id"] for a in selected],
            "unavailable_agents": unavailable,
            "reason": "Required agent(s) unavailable or policy-locked.",
            "timestamp": _utc_iso(),
        }

    symbols = list((entities or {}).get("symbols") or [])
    off_map = dict(offline_map or {})
    paths = intel_mod.default_paths(base_dir)

    if workflow_name in ("orchestrator.asset_analysis", "market.regime", "market.volatility"):
        sym = symbols[0] if symbols else "SPY"
        loaded = _load_bars_with_provenance(sym, base_dir=base_dir, offline_path=off_map.get(sym))
        if not loaded["ok"]:
            return {
                "ok": False,
                "status": "DATA_UNAVAILABLE",
                "workflow": workflow_name,
                "agents": [a["agent_id"] for a in selected],
                "provenance": loaded["provenance"],
                "reason": loaded["reason"],
            }
        bars = loaded["bars"]
        win = min(20, max(2, len(bars) // 3))
        reg_rep = p4_reg.analyze_regime(bars, symbol=sym, trend_window=win, slow_window=win, vol_window=win)
        import quant as quant_mod
        qsig = quant_mod.analyze_single(loaded["series"], lookback=min(20, max(2, len(bars) // 2)))
        return {
            "ok": True,
            "status": "COMPLETED",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "symbol": sym,
            "provenance": loaded["provenance"],
            "regime": reg_rep,
            "quant_signal": qsig,
            "timestamp": _utc_iso(),
        }

    if workflow_name == "market.correlation":
        if len(symbols) < 2:
            return {"ok": False, "status": "MISSING_INPUTS", "reason": "Correlation requires two symbols."}
        s1, s2 = symbols[0], symbols[1]
        l1 = _load_bars_with_provenance(s1, base_dir=base_dir, offline_path=off_map.get(s1))
        l2 = _load_bars_with_provenance(s2, base_dir=base_dir, offline_path=off_map.get(s2))
        if not l1["ok"] or not l2["ok"]:
            return {
                "ok": False,
                "status": "DATA_UNAVAILABLE",
                "workflow": workflow_name,
                "agents": [a["agent_id"] for a in selected],
                "provenance": [l1["provenance"], l2["provenance"]],
                "reason": l1.get("reason") or l2.get("reason"),
            }
        import quant as quant_mod
        pairs_rep = quant_mod.analyze_pairs(l1["series"], l2["series"], lookback=min(20, max(3, len(l1["bars"]) // 2)))
        return {
            "ok": True,
            "status": "COMPLETED",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "symbols": [s1, s2],
            "provenance": [l1["provenance"], l2["provenance"]],
            "pairs_analysis": pairs_rep,
            "timestamp": _utc_iso(),
        }

    if workflow_name in ("risk.portfolio", "risk.drawdown", "portfolio.view"):
        pf_view = intel_mod.build_portfolio_view(paths)
        rk_view = intel_mod.build_risk_report(paths)
        psim_pf = _read_json(os.path.join(base_dir, "state", "paper_sim_portfolio.json"), {"cash": 0.0, "positions": []})
        positions = psim_pf.get("positions") or []
        total_eq = float(pf_view.get("total_equity") or 0.0)
        weights = {}
        for p in positions:
            tkr = str(p.get("ticker", "")).upper()
            cost = sum(float(l.get("cost", 0.0)) for l in (p.get("lots") or []))
            if tkr and total_eq > 0:
                weights[tkr] = round(cost / total_eq, 6)
        p4_rk = p4_risk.analyze_portfolio_risk(weights=weights, weight_kind="target_weights") if weights else {"status": "EMPTY_PORTFOLIO"}
        return {
            "ok": True,
            "status": "COMPLETED",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "portfolio": pf_view,
            "risk_report": rk_view,
            "phase4_risk": p4_rk,
            "timestamp": _utc_iso(),
        }

    if workflow_name in ("research.backtest", "research.explain_backtest", "research.review", "research.walkforward"):
        bt_view = intel_mod.build_backtest_report(paths)
        rejs_doc = p3_mem.load_records("rejected", base_dir=base_dir)
        exps_doc = p3_mem.load_records("experiments", base_dir=base_dir)
        p3_rejs = rejs_doc.get("rejected", []) if isinstance(rejs_doc, dict) else list(rejs_doc or [])
        p3_exps = exps_doc.get("experiments", []) if isinstance(exps_doc, dict) else list(exps_doc or [])
        return {
            "ok": True,
            "status": "COMPLETED",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "backtests": bt_view,
            "phase3_experiments_count": len(p3_exps),
            "phase3_rejected": p3_rejs[-5:],
            "timestamp": _utc_iso(),
        }

    if workflow_name in ("paper.status", "paper.orders", "paper.positions", "paper.pnl", "paper.reconcile"):
        pf = _read_json(os.path.join(base_dir, "state", "paper_sim_portfolio.json"), {"cash": 0.0, "positions": []})
        ldg = _read_json(os.path.join(base_dir, "state", "paper_sim_ledger.json"), {"mode": "PAPER_SIM_ONLY", "fills": [], "working_orders": []})
        perf = intel_mod.build_performance(paths)
        return {
            "ok": True,
            "status": "COMPLETED",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "mode": ldg.get("mode", "PAPER_SIM_ONLY"),
            "cash": pf.get("cash", 0.0),
            "positions": pf.get("positions", []),
            "working_orders": ldg.get("working_orders", []),
            "fills_count": len(ldg.get("fills", [])),
            "performance": perf,
            "timestamp": _utc_iso(),
        }

    if workflow_name in ("market.scanner", "orchestrator.strategy_research", "orchestrator.research"):
        import sys as _sys
        nse_dir = os.path.join(ROOT, "trader-nse-scanner")
        if nse_dir not in _sys.path:
            _sys.path.insert(0, nse_dir)
        import nse_market as nse_mkt
        nse_st = nse_mkt.market_status()
        wl = _read_json(os.path.join(base_dir, "watchlist.json"))
        exps_doc = p3_mem.load_records("experiments", base_dir=base_dir)
        exps = exps_doc.get("experiments", []) if isinstance(exps_doc, dict) else list(exps_doc or [])
        sym = symbols[0] if symbols else ("^NSEI" if (entities or {}).get("exchange") == "NSE" else "SPY")
        loaded = _load_bars_with_provenance(sym, base_dir=base_dir, offline_path=off_map.get(sym))
        reg_rep = None
        if loaded["ok"]:
            bars = loaded["bars"]
            win = min(20, max(2, len(bars) // 3))
            reg_rep = p4_reg.analyze_regime(bars, symbol=sym, trend_window=win, slow_window=win, vol_window=win)
        return {
            "ok": True,
            "status": "COMPLETED" if loaded["ok"] else "PARTIAL_OFFLINE",
            "workflow": workflow_name,
            "agents": [a["agent_id"] for a in selected],
            "symbol": sym,
            "nse_market": nse_st,
            "watchlist_present": wl is not None,
            "experiments_count": len(exps),
            "provenance": loaded["provenance"],
            "regime": reg_rep,
            "note": None if loaded["ok"] else loaded["reason"],
            "timestamp": _utc_iso(),
        }

    return {
        "ok": True,
        "status": "PLAN_READY",
        "workflow": workflow_name,
        "agents": [a["agent_id"] for a in selected],
        "note": "Use /research or `objective run` for full multi-agent objective execution.",
        "timestamp": _utc_iso(),
    }
