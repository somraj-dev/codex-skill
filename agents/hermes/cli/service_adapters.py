#!/usr/bin/env python3
"""Real Service Adapters connecting Phase 7/8 CLI commands to MARCUS engines.

Python 3.8+ standard-library only. Zero duplicated trading math; every
adapter delegates directly to authoritative trader-* engines or Phase 3/4 modules.
"""

import json
import os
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
    os.path.join(ROOT, "trader-nse-scanner"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

import engine_registry  # noqa: E402
import intelligence as intel_mod  # noqa: E402
import market_data  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402
from cli import agent_orchestrator as orch  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def run_scanner_adapter(tokens, base_dir="trader"):
    """Connect /scanner to actual trader-scanner/scan.py and trader-nse-scanner/nse_orb.py."""
    import nse_market as nse_mkt
    toks = list(tokens or [])
    sub = toks[0].lower() if toks else "us"
    if sub == "nse":
        syms = toks[1:] if len(toks) > 1 else ["RELIANCE.NS", "TCS.NS", "INFY.NS", "HDFCBANK.NS"]
        res = engine_registry.run_engine("trader-nse-scanner", ["--symbols"] + syms + ["--json"], timeout=30)
        nse_status = nse_mkt.market_status()
        out_txt = res.get("stdout") or res.get("stderr") or "NSE scanner completed (rc={0}).".format(res.get("returncode"))
        return {"nse_market": nse_status, "engine_result": res}, out_txt[:1500]
    if sub == "us" or toks:
        sym_arg = ",".join(toks[1:] if sub == "us" and len(toks) > 1 else (toks if sub != "us" else ["SPY", "QQQ", "AAPL", "MSFT", "NVDA"]))
        res = engine_registry.run_engine("trader-scanner", ["daily", "--symbols", sym_arg, "--json"], timeout=30)
        out_txt = res.get("stdout") or res.get("stderr") or "US scanner completed (rc={0}).".format(res.get("returncode"))
        return {"engine_result": res}, out_txt[:1500]
    wl = _read_json(os.path.join(base_dir, "watchlist.json"))
    nse_status = nse_mkt.market_status()
    rows = [
        ["NSE Session State", str(nse_status)],
        ["Watchlist Symbols", str(len((wl or {}).get("symbols") or (wl or {}).get("hits") or []))],
    ]
    return {"nse_market": nse_status, "watchlist": wl}, render_table(["SCANNER FIELD", "VALUE"], rows, ["left", "left"])


def run_volatility_or_analyze_adapter(cmd, tokens, base_dir="trader"):
    """Connect /analyze, /volatility to market_data + trader-data + phase4_regime + trader-quant."""
    raw_sym = tokens[0].upper() if tokens else "AAPL"
    sym = market_data.normalize_market_symbol(raw_sym)
    off_path = tokens[tokens.index("--offline") + 1] if "--offline" in tokens and tokens.index("--offline") + 1 < len(tokens) else None
    if off_path:
        res = orch.run_workflow("orchestrator.asset_analysis", {"symbols": [sym]}, base_dir=base_dir, offline_map={sym: off_path})
        if not res.get("ok"):
            return res, "{0}: {1}".format(res.get("status"), res.get("reason"))
        reg = res.get("regime") or {}
        qsig = res.get("quant_signal") or {}
        pairs = [
            ("SYMBOL", sym),
            ("DATA SOURCE", "{0} ({1})".format(res["provenance"].get("data_class"), res["provenance"].get("provider"))),
            ("REGIME", str(reg.get("current_regime"))),
            ("VOL REGIME", str(reg.get("volatility_regime"))),
            ("QUANT SIGNAL", str(qsig.get("direction"))),
        ]
        return res, render_kv_block("{0} ANALYSIS: {1}".format(cmd[1:].upper(), sym), pairs)

    mkt_reg = market_data.ProviderRegistry(base_dir=base_dir)
    hist = mkt_reg.get_ohlcv(sym, timeframe="1d", range_str="6mo")
    if not hist.get("ok") or len(hist.get("bars") or []) < 20:
        # Fallback to offline fixture if available
        res = orch.run_workflow("orchestrator.asset_analysis", {"symbols": [sym]}, base_dir=base_dir)
        if not res.get("ok"):
            return hist, "MARKET DATA: DISCONNECTED for {0} ({1})".format(sym, hist.get("error", "insufficient bars"))
        reg = res.get("regime") or {}
        qsig = res.get("quant_signal") or {}
        pairs = [
            ("SYMBOL", sym),
            ("DATA SOURCE", "{0} ({1})".format(res["provenance"].get("data_class"), res["provenance"].get("provider"))),
            ("REGIME", str(reg.get("current_regime"))),
            ("VOL REGIME", str(reg.get("volatility_regime"))),
            ("QUANT SIGNAL", str(qsig.get("direction"))),
        ]
        return res, render_kv_block("{0} ANALYSIS: {1}".format(cmd[1:].upper(), sym), pairs)

    import quant as quant_mod
    bars = hist["bars"]
    reg = p4_reg.analyze_regime(bars, symbol=sym, trend_window=20, slow_window=20, vol_window=20)
    closes = [float(b["close"]) for b in bars if b.get("close") is not None]
    rets = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
    ewma_vol = quant_mod.ewma_volatility(rets) if len(rets) >= 5 else None
    trend_dir = "BULLISH" if reg.get("current_regime") == "TRENDING_UP" else ("BEARISH" if reg.get("current_regime") == "TRENDING_DOWN" else "NEUTRAL")
    qsig = {"direction": trend_dir, "ewma_volatility": round(ewma_vol, 6) if ewma_vol is not None else None}
    last_close = bars[-1]["close"]
    pairs = [
        ("INSTRUMENT", sym),
        ("EXCHANGE", str(hist.get("exchange"))),
        ("LAST CLOSE", str(last_close)),
        ("BARS ANALYZED", str(len(bars))),
        ("DATA STATUS", "{0} ({1})".format(hist.get("data_status"), hist.get("provider"))),
        ("TIMESTAMP", str(hist.get("timestamp"))),
        ("RETRIEVED AT", str(hist.get("retrieved_at"))),
        ("REGIME", str(reg.get("current_regime"))),
        ("VOL REGIME", str(reg.get("volatility_regime"))),
        ("EWMA VOL", str(qsig["ewma_volatility"])),
        ("DIRECTION", trend_dir),
        ("LIMITATIONS", "Delayed daily OHLCV; no L2 orderbook; advisory only"),
    ]
    return {"ok": True, "symbol": sym, "provenance": hist, "regime": reg, "quant_signal": qsig}, render_kv_block("{0} ANALYSIS: {1}".format(cmd[1:].upper(), sym), pairs)


def run_correlation_adapter(tokens, base_dir="trader"):
    """Connect /correlation to trader-quant.analyze_pairs."""
    if len(tokens) < 2:
        return {"ok": False, "status": "MISSING_INPUTS"}, "Usage: /correlation <SYM1> <SYM2>"
    res = orch.run_workflow("market.correlation", {"symbols": [tokens[0].upper(), tokens[1].upper()]}, base_dir=base_dir)
    if not res.get("ok"):
        return res, "{0}: {1}".format(res.get("status"), res.get("reason"))
    pa = res.get("pairs_analysis") or {}
    return res, render_kv_block("CORRELATION: {0} vs {1}".format(tokens[0].upper(), tokens[1].upper()), [(k.upper(), str(v)) for k, v in list(pa.items())[:8]])


def run_review_critic_explain_adapter(cmd, base_dir="trader"):
    """Connect /review, /critic, /explain to phase3_memory & intelligence."""
    paths = intel_mod.default_paths(base_dir)
    bt = intel_mod.build_backtest_report(paths)
    rejs_doc = p3_mem.load_records("rejected", base_dir=base_dir)
    exps_doc = p3_mem.load_records("experiments", base_dir=base_dir)
    rejs = rejs_doc.get("rejected", []) if isinstance(rejs_doc, dict) else list(rejs_doc or [])
    exps = exps_doc.get("experiments", []) if isinstance(exps_doc, dict) else list(exps_doc or [])
    pairs = [
        ("BACKTESTS RECORDED", str(bt.get("total_backtests", 0))),
        ("PHASE 3 EXPERIMENTS", str(len(exps))),
        ("REJECTED / OVERFIT", str(len(rejs))),
        ("LATEST REJECTION", str(rejs[-1].get("verdict") if rejs else "None")),
    ]
    return {"backtests": bt, "experiments_count": len(exps), "rejected": rejs[-5:]}, render_kv_block("MARCUS {0}".format(cmd[1:].upper()), pairs)


def run_attribution_adapter(base_dir="trader"):
    """Connect /attribution to phase3_memory & intelligence performance by strategy/agent."""
    paths = intel_mod.default_paths(base_dir)
    perf = intel_mod.build_performance(paths)
    pairs = [
        ("NET P&L", str(perf.get("net_pnl", 0.0))),
        ("BY STRATEGY", str(len(perf.get("by_strategy") or {}))),
        ("BY AGENT", str(len(perf.get("by_agent") or {}))),
    ]
    return perf, render_kv_block("PERFORMANCE ATTRIBUTION", pairs)


def run_news_or_events_adapter(cmd, tokens):
    """Report truthful offline/network status for /news and /events."""
    sym = tokens[0].upper() if tokens else "MARKET"
    engine = "trader-news/news.py" if cmd == "/news" else "trader-analyst/facts.py"
    return {
        "ok": True,
        "status": "ENGINE_AVAILABLE_NETWORK_REQUIRED",
        "engine": engine,
        "symbol": sym,
    }, "{0} for {1}: backed by {2} (requires explicit CLI invocation with network/SEC_USER_AGENT or --offline fixture).".format(cmd, sym, engine)
