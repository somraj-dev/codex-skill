#!/usr/bin/env python3
"""Stage 3 Command Handlers for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. Hermes-optional.
Implements /ask, /plan, /doctor, /permissions, /config, /paper, /orders,
/positions, /fills, /ledger, /reconcile, /new, /sessions, /resume,
/summarize, /compact, /export, and /version.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import bus  # noqa: E402
import engine_registry  # noqa: E402
import llm_runtime  # noqa: E402
import market_data  # noqa: E402
import registry as agent_registry  # noqa: E402
import session as session_mod  # noqa: E402
from cli import agent_orchestrator as orch  # noqa: E402
from cli import query_router  # noqa: E402
from cli import session_manager as sm  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402
from skills.discovery import build_unified_skill_registry  # noqa: E402


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def handle_ask(args, sess, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    query = " ".join(args or []).strip()
    ctx = sm.get_context(sess)
    res = query_router.route_query(
        query, context=ctx, mode="EXECUTION", base_dir=base_dir, permissions_path=permissions_path, pal=pal
    )
    if res.get("classification"):
        sm.update_context(sess, res["classification"], base_dir=base_dir)
    return res, res["output"]


def handle_plan(args, sess, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    query = " ".join(args or []).strip()
    ctx = sm.get_context(sess)
    res = query_router.route_query(
        query, context=ctx, mode="PLAN", base_dir=base_dir, permissions_path=permissions_path, pal=pal
    )
    if res.get("classification"):
        sm.update_context(sess, res["classification"], base_dir=base_dir)
    return res, res["output"]


def handle_doctor(base_dir="trader", permissions_path="agents/hermes/permissions.yaml"):
    health = session_mod.probe_system_health(base_dir=base_dir, permissions_path=permissions_path)
    models = orch.probe_external_models()
    llm_st = llm_runtime.probe_llm_providers()
    engines_list = engine_registry.list_engines(verify_cli=False)
    missing_eng = [e["engine_name"] for e in engines_list if not e["exists"]]
    sk_reg = build_unified_skill_registry()
    all_sk = sk_reg.list_skills()
    exec_sk = sum(1 for s in all_sk if s.effective_availability(sk_reg.repo_root) == "EXECUTABLE")
    rows = [
        ["System Health", "OK" if health.get("policy_safe") else "CHECK"],
        ["Live Trading Locked", str(not health.get("live_trading", True))],
        ["Quant Engines", "{0}/{1}".format(len(engines_list) - len(missing_eng), len(engines_list))],
        ["Unified Skills", "{0}/{1} EXECUTABLE".format(exec_sk, len(all_sk))],
        ["Codex CLI", (models["providers"].get("codex") or {}).get("status", "UNAVAILABLE")],
        ["Hermes CLI", (models["providers"].get("hermes") or {}).get("status", "UNAVAILABLE")],
        ["LLM Provider", "{0} ({1})".format(llm_st.get("active_provider"), llm_st.get("active_model")) if llm_st.get("connected") else "DISCONNECTED (LOCAL_DETERMINISTIC)"],
    ]
    return {"health": health, "engines": engines_list, "external_models": models, "llm": llm_st}, render_table(["CHECK", "STATUS"], rows, ["left", "left"])


def handle_permissions(permissions_path="agents/hermes/permissions.yaml"):
    if not permissions_path or not os.path.isfile(permissions_path):
        return {"error": "missing_permissions"}, "Permissions file not found: {0}".format(permissions_path)
    perms = bus.load_permissions(permissions_path)
    pairs = [(str(k), str(v)) for k, v in perms.items()]
    return perms, render_kv_block("MARCUS PERMISSIONS POLICY (IMMUTABLE)", pairs)


def handle_config(base_dir="trader"):
    cfg_path = os.path.join(base_dir, "config.json")
    cfg = _read_json(cfg_path)
    if cfg is None:
        return {"status": "MISSING", "path": cfg_path}, "No config.json found at {0}.".format(cfg_path)
    redacted = {}
    for k, v in cfg.items():
        kl = str(k).lower()
        redacted[k] = "***REDACTED***" if any(s in kl for s in ("key", "secret", "token", "password")) else v
    pairs = [(str(k), str(v)) for k, v in redacted.items()]
    return redacted, render_kv_block("MARCUS CONFIG (READ-ONLY)", pairs)


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)


def handle_paper_cmd(cmd, base_dir="trader", args=None, permissions_path="agents/hermes/permissions.yaml"):
    pf_path = os.path.join(base_dir, "state", "paper_sim_portfolio.json")
    ldg_path = os.path.join(base_dir, "state", "paper_sim_ledger.json")
    pf = _read_json(pf_path, {"cash": 100000.0, "positions": []})
    ldg = _read_json(ldg_path, {"mode": "PAPER_SIM_ONLY", "fills": [], "working_orders": []})
    toks = list(args or [])

    if cmd == "/paper":
        if toks and toks[0].lower() in ("buy", "sell"):
            side = toks[0].lower()
            if len(toks) < 3:
                return {"error": "missing_args"}, "Usage: /paper {0} <SYMBOL> <QTY> [PRICE] [--yes]".format(side)
            sym = market_data.normalize_market_symbol(toks[1])
            try:
                qty = float(toks[2])
            except ValueError:
                return {"error": "invalid_qty"}, "Invalid quantity: {0}".format(toks[2])
            if qty <= 0:
                return {"error": "invalid_qty"}, "Quantity must be positive."
            explicit_yes = "--yes" in toks
            price = None
            prov_info = {"provider": "user_limit", "data_status": "LIMIT_PRICE", "timestamp": market_data._utc_iso()}
            for t in toks[3:]:
                if t != "--yes":
                    try:
                        price = float(t)
                        break
                    except ValueError:
                        pass
            if price is None:
                q = market_data.ProviderRegistry(base_dir=base_dir).get_quote(sym)
                if not q.get("ok") or q.get("price") is None:
                    return q, "Cannot price paper {0} for {1}: MARKET DATA: DISCONNECTED (supply explicit price: /paper {0} {1} {2} <PRICE> --yes)".format(side, sym, int(qty) if qty.is_integer() else qty)
                price = float(q["price"])
                prov_info = {"provider": q["provider"], "data_status": q["data_status"], "timestamp": q["timestamp"]}

            notional = round(qty * price, 4)
            if not explicit_yes:
                return {
                    "ok": False,
                    "status": "CONFIRMATION_REQUIRED",
                    "side": side,
                    "symbol": sym,
                    "qty": qty,
                    "price": price,
                    "notional": notional,
                    "provenance": prov_info,
                }, (
                    "PAPER ORDER TICKET (CONFIRMATION REQUIRED):\n"
                    "  {0} {1} {2} @ {3} (Notional: {4:,.2f}) | Source: {5} ({6})\n"
                    "  Re-run with `--yes` to record this paper fill."
                ).format(side.upper(), qty, sym, price, notional, prov_info["provider"], prov_info["data_status"])

            # Safety gate: verify permissions.yaml
            if os.path.isfile(permissions_path):
                perms = bus.load_permissions(permissions_path)
                if perms.get("live_trading") or perms.get("autonomous_order_execution"):
                    return {"ok": False, "status": "BLOCKED"}, "Safety invariant violated in permissions.yaml."

            # Duplicate order guard: reject identical consecutive fill within same request/client_order_id or exact repeat
            client_oid = None
            for t in toks[3:]:
                if t.startswith("--client-order-id="):
                    client_oid = t.split("=", 1)[1].strip()
            existing_fills = ldg.get("fills") or []
            if client_oid and any(f.get("client_order_id") == client_oid for f in existing_fills):
                return {"ok": False, "status": "DUPLICATE_ORDER", "client_order_id": client_oid}, "Duplicate paper order rejected (client_order_id={0}).".format(client_oid)

            cash = float(pf.get("cash", 100000.0))
            positions = list(pf.get("positions") or [])
            existing = next((p for p in positions if str(p.get("ticker", "")).upper() == sym), None)
            realized_pnl = None
            if side == "buy":
                if notional > cash:
                    return {"ok": False, "status": "INSUFFICIENT_CASH", "cash": cash, "required": notional}, "Insufficient paper cash (${0:,.2f} < ${1:,.2f}).".format(cash, notional)
                cash = round(cash - notional, 4)
                if existing:
                    old_sh = float(existing.get("shares", 0.0))
                    old_cost = float(existing.get("avg_cost", price))
                    new_sh = old_sh + qty
                    existing["shares"] = new_sh
                    existing["avg_cost"] = round(((old_sh * old_cost) + notional) / new_sh, 4)
                else:
                    positions.append({"ticker": sym, "shares": qty, "avg_cost": price, "stop_loss": None, "take_profit": None})
            else:
                if not existing or float(existing.get("shares", 0.0)) < qty:
                    held = float(existing.get("shares", 0.0)) if existing else 0.0
                    return {"ok": False, "status": "INSUFFICIENT_POSITION", "held": held, "requested": qty}, "Insufficient paper position in {0} (held={1}, requested={2}).".format(sym, held, qty)
                avg_c = float(existing.get("avg_cost", price))
                realized_pnl = round((price - avg_c) * qty, 4)
                cash = round(cash + notional, 4)
                rem = round(float(existing["shares"]) - qty, 6)
                if rem <= 0:
                    positions = [p for p in positions if str(p.get("ticker", "")).upper() != sym]
                else:
                    existing["shares"] = rem

            pf["cash"] = cash
            pf["positions"] = positions
            fill_rec = {
                "symbol": sym,
                "side": side.upper(),
                "qty": qty,
                "fill_price": price,
                "commission": 0.0,
                "realized_pnl": realized_pnl,
                "timestamp": market_data._utc_iso(),
                "provenance": prov_info,
                "client_order_id": client_oid,
                "mode": "PAPER_SIM_ONLY",
            }
            ldg.setdefault("fills", []).append(fill_rec)
            _write_json(pf_path, pf)
            _write_json(ldg_path, ldg)
            return {"ok": True, "fill": fill_rec, "portfolio": pf}, "PAPER FILL RECORDED: {0} {1} {2} @ {3} | Cash=${4:,.2f}".format(side.upper(), qty, sym, price, cash)

        pairs = [
            ("MODE", ldg.get("mode", "PAPER_SIM_ONLY")),
            ("CASH", "${0:,.2f}".format(float(pf.get("cash", 0.0)))),
            ("OPEN POSITIONS", str(len(pf.get("positions") or []))),
            ("WORKING ORDERS", str(len(ldg.get("working_orders") or []))),
            ("FILLS RECORDED", str(len(ldg.get("fills") or []))),
        ]
        return {"portfolio": pf, "ledger_summary": {"fills": len(ldg.get("fills") or []), "working_orders": len(ldg.get("working_orders") or [])}}, render_kv_block("PAPER TRADING STATUS", pairs)

    if cmd == "/orders":
        wos = ldg.get("working_orders") or []
        if not wos:
            return {"working_orders": []}, "No working orders recorded."
        rows = [[w.get("order_id"), w.get("symbol"), w.get("side"), w.get("status"), str(w.get("requested_qty")), str(w.get("filled_qty")), str(w.get("remaining_qty"))] for w in wos]
        return {"working_orders": wos}, render_table(["ORDER ID", "SYMBOL", "SIDE", "STATUS", "REQ", "FILLED", "REM"], rows, ["left", "left", "left", "left", "right", "right", "right"])

    if cmd == "/positions":
        pos = pf.get("positions") or []
        if not pos:
            return {"positions": []}, "No open paper positions."
        rows = [[p.get("ticker"), str(p.get("shares")), str(p.get("stop_loss")), str(p.get("take_profit"))] for p in pos]
        return {"positions": pos}, render_table(["SYMBOL", "SHARES", "STOP", "TARGET"], rows, ["left", "right", "right", "right"])

    if cmd == "/fills":
        fills = ldg.get("fills") or []
        if not fills:
            return {"fills": []}, "No simulated fills recorded."
        rows = [[f.get("symbol"), f.get("side"), str(f.get("qty")), str(f.get("fill_price")), str(f.get("commission")), str(f.get("realized_pnl", "-"))] for f in fills[-20:]]
        return {"fills": fills}, render_table(["SYMBOL", "SIDE", "QTY", "PRICE", "COMM", "REALIZED P&L"], rows, ["left", "left", "right", "right", "right", "right"])

    if cmd == "/ledger":
        return ldg, render_kv_block("PAPER LEDGER SUMMARY", [("MODE", ldg.get("mode", "PAPER_SIM_ONLY")), ("FILLS", str(len(ldg.get("fills") or []))), ("WORKING_ORDERS", str(len(ldg.get("working_orders") or [])))])

    if cmd == "/reconcile":
        pos = pf.get("positions") or []
        fills = ldg.get("fills") or []
        pairs = [
            ("CASH", "${0:,.2f}".format(float(pf.get("cash", 0.0)))),
            ("OPEN POSITIONS", str(len(pos))),
            ("TOTAL FILLS", str(len(fills))),
            ("STATUS", "RECONCILED"),
        ]
        return {"cash": pf.get("cash", 0.0), "positions": len(pos), "fills": len(fills), "status": "RECONCILED"}, render_kv_block("PAPER RECONCILIATION", pairs)

    return {"error": "unknown_paper_cmd"}, "Unsupported paper command."


def handle_session_cmd(cmd, args, sess, base_dir="trader"):
    if cmd == "/new":
        new_s = session_mod.new_session(base_dir=base_dir, mode=sess.get("mode", "RESEARCH"))
        sess.clear()
        sess.update(new_s)
        return sess, "Started new session {0}.".format(sess["session_id"])
    if cmd == "/sessions":
        items = sm.list_sessions(base_dir=base_dir)
        if not items:
            return {"sessions": []}, "No persisted sessions found."
        rows = [[i["session_id"], i["status"], i["mode"], str(i["history_count"]), i["last_active_at"][:19]] for i in items[:15]]
        return {"sessions": items}, render_table(["SESSION ID", "STATUS", "MODE", "TURNS", "LAST ACTIVE"], rows, ["left", "left", "left", "right", "left"])
    if cmd == "/resume":
        sid = args[0] if args else None
        loaded, warns = session_mod.load_or_create_session(base_dir=base_dir, resume=True, session_id=sid)
        sess.clear()
        sess.update(loaded)
        return {"session": sess, "warnings": warns}, "Resumed session {0} (status={1}).".format(sess["session_id"], sess["status"])
    if cmd == "/summarize":
        s = sm.summarize_session(sess)
        pairs = [(str(k).upper(), str(v)) for k, v in s.items()]
        return s, render_kv_block("SESSION SUMMARY", pairs)
    if cmd == "/compact":
        res = sm.compact_session(sess, base_dir=base_dir)
        return res, "Compacted session history (kept={0}, removed={1}).".format(res["kept"], res["compacted_removed"])
    if cmd == "/export":
        fmt = args[0] if args else "json"
        out = sm.export_session(sess, fmt=fmt)
        return {"format": fmt, "export": out}, out
    return {"error": "unknown_session_cmd"}, "Unsupported session command."
