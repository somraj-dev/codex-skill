#!/usr/bin/env python3
"""Built-in MARCUS Phase 6A Skills wired to existing Phase 1-5 engines.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Never duplicates trading math or bypasses permissions.yaml.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))

for p in (
    HERMES_DIR,
    os.path.join(ROOT, "trader-quant"),
    os.path.join(ROOT, "trader-backtest"),
    os.path.join(ROOT, "trader-regime"),
    os.path.join(ROOT, "trader-portfolio"),
):
    if p not in sys.path:
        sys.path.insert(0, p)

from skills.registry import SkillRegistry, SkillSpec  # noqa: E402


def _skill_market_regime(inputs):
    import phase4_regime as p4_reg
    bars = inputs["bars"]
    symbol = inputs.get("symbol", "UNKNOWN")
    win = min(20, max(2, len(bars) // 3))
    return p4_reg.analyze_regime(bars, symbol=symbol, trend_window=win, slow_window=win, vol_window=win)


def _skill_portfolio_risk(inputs):
    import phase4_risk as p4_risk
    return p4_risk.analyze_portfolio_risk(
        weights=inputs["weights"],
        weight_kind=inputs.get("weight_kind", "target_weights"),
        equity_curve=inputs.get("equity_curve"),
    )


def _skill_drawdown_analysis(inputs):
    import phase4_risk as p4_risk
    return p4_risk.analyze_portfolio_drawdown(inputs["equity_curve"])


def _skill_portfolio_optimization(inputs):
    import phase4_portfolio_research as p4_pr
    return p4_pr.run_portfolio_research(
        inputs["asset_returns"],
        weights=inputs.get("weights"),
        weighting_mode=inputs.get("weighting_mode", "equal_weight"),
    )


def _skill_monte_carlo_validation(inputs):
    import phase4_bootstrap as p4_boot
    return p4_boot.analyze_temporal_bootstrap(
        inputs["series"],
        series_kind=inputs.get("series_kind", "trade_pnl"),
        method=inputs.get("method", "stationary_bootstrap"),
        block_length=int(inputs.get("block_length", 5)),
        n_boot=int(inputs.get("n_boot", 100)),
        seed=int(inputs.get("seed", 42)),
    )


def _skill_backtest_analysis(inputs):
    import backtest as bt_mod
    return bt_mod.run_backtest_on_bars(
        inputs["bars"],
        inputs.get("symbol", "SPY"),
        inputs.get("market", "us"),
        inputs.get("interval", "1d"),
        strategy=inputs.get("strategy", "sma_cross"),
        params=inputs.get("params") or {},
        assumptions=inputs.get("assumptions") or {},
    )


def _skill_momentum_research(inputs):
    import backtest as bt_mod
    return bt_mod.run_backtest_on_bars(
        inputs["bars"],
        inputs.get("symbol", "SPY"),
        inputs.get("market", "us"),
        inputs.get("interval", "1d"),
        strategy="momentum_breakout",
        params=inputs.get("params") or {"lookback": 15, "exit_lookback": 7},
        assumptions=inputs.get("assumptions") or {},
    )


def _skill_mean_reversion(inputs):
    import backtest as bt_mod
    return bt_mod.run_backtest_on_bars(
        inputs["bars"],
        inputs.get("symbol", "SPY"),
        inputs.get("market", "us"),
        inputs.get("interval", "1d"),
        strategy="mean_reversion_zscore",
        params=inputs.get("params") or {"lookback": 20, "entry_z": 1.5, "exit_z": 0.0},
        assumptions=inputs.get("assumptions") or {},
    )


def _skill_walk_forward_validation(inputs):
    import phase3_validation as p3_val
    return p3_val.run_walkforward(
        inputs["strategy_spec"],
        inputs["bars"],
        params=inputs.get("params"),
        train_bars=int(inputs.get("train_bars", 60)),
        test_bars=int(inputs.get("test_bars", 30)),
    )


def _skill_technical_analysis(inputs):
    import quant as quant_mod
    return quant_mod.analyze_single(inputs["series"], lookback=int(inputs.get("lookback", 20)))


def _skill_volatility_analysis(inputs):
    import quant as quant_mod
    bars = inputs["series"].get("bars") or []
    closes = [float(b["close"]) for b in bars if "close" in b]
    rets = [(closes[i] / closes[i - 1]) - 1.0 for i in range(1, len(closes)) if closes[i - 1] > 0]
    ewma = quant_mod.ewma_volatility(rets) if rets else None
    return {"symbol": inputs["series"].get("symbol"), "observations": len(rets), "ewma_volatility": ewma}


def _skill_pairs_trading(inputs):
    import quant as quant_mod
    return quant_mod.analyze_pairs(
        inputs["series_a"],
        inputs["series_b"],
        lookback=int(inputs.get("lookback", 20)),
        entry_z=float(inputs.get("entry_z", 2.0)),
    )


def _skill_execution_quality(inputs):
    import intelligence as intel_mod
    paths = intel_mod.default_paths(inputs.get("base_dir", "trader"))
    return intel_mod.build_trades_summary(paths)


def _skill_trade_journal(inputs):
    import intelligence as intel_mod
    paths = intel_mod.default_paths(inputs.get("base_dir", "trader"))
    return intel_mod.build_journal_view(paths)


def _skill_statistical_arbitrage(inputs):
    import quant as quant_mod
    import market_data

    series_map = dict(inputs.get("series_map") or {})
    universe = list(inputs.get("universe") or list(series_map.keys()))
    if not series_map and universe:
        reg = market_data.ProviderRegistry(base_dir=inputs.get("base_dir", "trader"))
        for sym in universe:
            hist = reg.get_ohlcv(sym, timeframe=inputs.get("interval", "1d"), range_str=inputs.get("range", "6mo"))
            if hist.get("ok") and hist.get("series"):
                series_map[hist["instrument"]] = hist["series"]

    syms = sorted(series_map.keys())
    if len(syms) < 2:
        return {"ok": False, "status": "INSUFFICIENT_UNIVERSE", "universe": syms, "pairs": []}

    lookback = int(inputs.get("lookback", 20))
    entry_z = float(inputs.get("entry_z", 2.0))
    pair_results = []
    for i in range(len(syms)):
        for j in range(i + 1, len(syms)):
            sa = dict(series_map[syms[i]])
            sb = dict(series_map[syms[j]])
            sa.setdefault("symbol", syms[i])
            sb.setdefault("symbol", syms[j])
            sa.setdefault("market", "nse" if syms[i].endswith(".NS") else "us")
            sb.setdefault("market", "nse" if syms[j].endswith(".NS") else "us")
            res = quant_mod.analyze_pairs(sa, sb, lookback=lookback, entry_z=entry_z)
            pair_results.append({
                "pair": "{0}/{1}".format(syms[i], syms[j]),
                "symbol_a": syms[i],
                "symbol_b": syms[j],
                "correlation": res.get("pearson_correlation"),
                "hedge_ratio": res.get("hedge_ratio"),
                "cointegrated_5pct": bool((res.get("cointegration") or {}).get("cointegrated_5pct", False)),
                "adf_stat": (res.get("cointegration") or {}).get("adf_statistic"),
                "zscore": res.get("current_zscore"),
                "signal": res.get("signal"),
            })
    pair_results.sort(key=lambda r: (not r["cointegrated_5pct"], -abs(float(r.get("zscore") or 0.0))))
    opps = [r for r in pair_results if r["cointegrated_5pct"] or abs(float(r.get("zscore") or 0.0)) >= entry_z]
    return {
        "ok": True,
        "universe": syms,
        "pairs_evaluated": len(pair_results),
        "cointegrated_count": sum(1 for r in pair_results if r["cointegrated_5pct"]),
        "opportunities": opps,
        "pairs": pair_results,
    }


def _skill_market_scanning(inputs):
    import json
    base_dir = inputs.get("base_dir", "trader")
    wl_path = os.path.join(base_dir, "watchlist.json")
    if not os.path.isfile(wl_path):
        return {"status": "EMPTY", "watchlist": [], "note": "No watchlist.json found; run trader-scanner/scan.py."}
    with open(wl_path, "r", encoding="utf-8") as fh:
        return json.load(fh)


def build_default_skill_registry(repo_root=ROOT):
    """Build the authoritative SkillRegistry with 16 Phase 6A skills."""
    reg = SkillRegistry(repo_root=repo_root)

    specs = [
        SkillSpec(
            "market-regime-analysis", "Market Regime Analysis",
            "Causal trend, volatility, and market-structure classification via phase4_regime.",
            category="Market Intelligence", required_inputs=["bars"],
            dependencies=["agents/hermes/phase4_regime.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_market_regime,
            docs_ref="docs/MARCUS_PHASE4_FREEZE.md", test_ref="test_marcus_phase6a_stage2",
        ),
        SkillSpec(
            "technical-analysis", "Technical & Quant Signal Analysis",
            "Single-asset quantitative signal analysis via trader-quant/quant.py.",
            category="Market Intelligence", required_inputs=["series"],
            dependencies=["trader-quant/quant.py"],
            required_permissions=["read_market_data"],
            availability="EXECUTABLE", handler=_skill_technical_analysis,
        ),
        SkillSpec(
            "volatility-analysis", "Volatility Analysis",
            "EWMA volatility estimation via trader-quant/quant.py.",
            category="Market Intelligence", required_inputs=["series"],
            dependencies=["trader-quant/quant.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_volatility_analysis,
        ),
        SkillSpec(
            "pairs-trading", "Pairs Trading & Cointegration",
            "OLS hedge ratio, correlation, and Engle-Granger cointegration via trader-quant/quant.py.",
            category="Quantitative Research", required_inputs=["series_a", "series_b"],
            dependencies=["trader-quant/quant.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_pairs_trading,
        ),
        SkillSpec(
            "momentum-research", "Momentum Strategy Research",
            "Causal momentum breakout backtest via trader-backtest/backtest.py.",
            category="Quantitative Research", required_inputs=["bars"],
            dependencies=["trader-backtest/backtest.py"],
            required_permissions=["run_backtests"],
            availability="EXECUTABLE", handler=_skill_momentum_research,
        ),
        SkillSpec(
            "mean-reversion", "Mean Reversion Research",
            "Causal z-score mean-reversion backtest via trader-backtest/backtest.py.",
            category="Quantitative Research", required_inputs=["bars"],
            dependencies=["trader-backtest/backtest.py"],
            required_permissions=["run_backtests"],
            availability="EXECUTABLE", handler=_skill_mean_reversion,
        ),
        SkillSpec(
            "backtest-analysis", "Backtest Analysis",
            "Event-driven strategy backtest via trader-backtest/backtest.py.",
            category="Quantitative Research", required_inputs=["bars"],
            dependencies=["trader-backtest/backtest.py"],
            required_permissions=["run_backtests"],
            availability="EXECUTABLE", handler=_skill_backtest_analysis,
        ),
        SkillSpec(
            "walk-forward-validation", "Walk-Forward Validation",
            "Out-of-sample walk-forward validation via phase3_validation.py.",
            category="Validation & Robustness", required_inputs=["strategy_spec", "bars"],
            dependencies=["agents/hermes/phase3_validation.py", "trader-backtest/backtest.py"],
            required_permissions=["run_backtests"],
            availability="EXECUTABLE", handler=_skill_walk_forward_validation,
        ),
        SkillSpec(
            "monte-carlo-validation", "Temporal Bootstrap Validation",
            "Moving/circular/stationary block bootstrap via phase4_bootstrap.py.",
            category="Validation & Robustness", required_inputs=["series"],
            dependencies=["agents/hermes/phase4_bootstrap.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_monte_carlo_validation,
        ),
        SkillSpec(
            "portfolio-optimization", "Multi-Asset Portfolio Research",
            "Multi-asset alignment, weights, and correlation research via phase4_portfolio_research.py.",
            category="Portfolio & Risk", required_inputs=["asset_returns"],
            dependencies=["agents/hermes/phase4_portfolio_research.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_portfolio_optimization,
        ),
        SkillSpec(
            "portfolio-risk-analysis", "Portfolio Risk & Concentration",
            "Gross/net exposure, HHI concentration, and stress scenarios via phase4_risk.py.",
            category="Portfolio & Risk", required_inputs=["weights"],
            dependencies=["agents/hermes/phase4_risk.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_portfolio_risk,
        ),
        SkillSpec(
            "drawdown-analysis", "Drawdown Episode Analysis",
            "Expanding-peak drawdown and recovery analysis via phase4_risk.py.",
            category="Portfolio & Risk", required_inputs=["equity_curve"],
            dependencies=["agents/hermes/phase4_risk.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_drawdown_analysis,
        ),
        SkillSpec(
            "execution-quality-analysis", "Paper Execution Quality Analysis",
            "Inspect simulated fills, fees, and slippage from paper ledger.",
            category="Paper Trading & Audit", required_inputs=[],
            dependencies=["agents/hermes/intelligence.py"],
            required_permissions=["write_journal_and_logs"],
            availability="EXECUTABLE", handler=_skill_execution_quality,
        ),
        SkillSpec(
            "market-scanning", "Watchlist & Market Scan Summary",
            "Reads current watchlist.json produced by trader-scanner/scan.py.",
            category="Market Intelligence", required_inputs=[],
            dependencies=["trader-scanner/scan.py"],
            required_permissions=["read_market_data"],
            availability="EXECUTABLE", handler=_skill_market_scanning,
        ),
        SkillSpec(
            "trade-journal-analysis", "Trade Journal Analysis",
            "Reads persistent trade journal metrics via intelligence.py.",
            category="Paper Trading & Audit", required_inputs=[],
            dependencies=["agents/hermes/intelligence.py", "trader-journal/journal.py"],
            required_permissions=["read_market_data"],
            availability="EXECUTABLE", handler=_skill_trade_journal,
        ),
        SkillSpec(
            "statistical-arbitrage", "Multi-Pair Statistical Arbitrage",
            "Cross-universe pairs cointegration, OLS hedge ratio, and z-score screening via trader-quant/quant.py.",
            category="Quantitative Research", required_inputs=["universe"],
            dependencies=["trader-quant/quant.py", "agents/hermes/market_data.py"],
            required_permissions=["run_quant_research"],
            availability="EXECUTABLE", handler=_skill_statistical_arbitrage,
            test_ref="test_marcus_phase9_1_skills",
        ),
    ]
    for sp in specs:
        reg.register(sp)
    return reg
