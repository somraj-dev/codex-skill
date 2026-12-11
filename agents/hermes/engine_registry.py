#!/usr/bin/env python3
"""MARCUS Phase 9 Authoritative Quantitative Engine Registry (All 18 Engines).

Python 3.8+ standard-library only.
Exposes unified metadata, dependency tracking, risk requirements, test coverage,
and safe subprocess execution adapters for all 18 `trader-*` engines.
"""

import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))

ENGINE_SPECS = {
    "trader-data": {
        "script": "trader-data/data.py",
        "purpose": "Unified US & NSE market data abstraction, ET/IST normalization, data quality",
        "operations": ["overview", "fetch", "quality"],
        "required_inputs": ["symbol", "market", "interval"],
        "data_dependencies": ["yahoo_finance", "stooq", "alpaca_data"],
        "output_schema": "ohlcv_series + data_quality_report",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_data.py, tests/test_data_cache.py",
    },
    "trader-scanner": {
        "script": "trader-scanner/scan.py",
        "purpose": "US common stock/ADR universe builder, pre-market daily & 5m ORB scanner",
        "operations": ["universe", "daily", "orb"],
        "required_inputs": ["symbols_or_universe"],
        "data_dependencies": ["nasdaq_trader", "yahoo_finance"],
        "output_schema": "trader/watchlist.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_scanner.py",
    },
    "trader-nse-scanner": {
        "script": "trader-nse-scanner/nse_orb.py",
        "purpose": "NSE India 5-minute Opening Range Breakout scanner (IST, 2026 holidays)",
        "operations": ["scan", "status"],
        "required_inputs": ["symbols"],
        "data_dependencies": ["yahoo_finance", "nse_holidays"],
        "output_schema": "nse_signal_history.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "trader-nse-scanner/tests/",
    },
    "trader-news": {
        "script": "trader-news/news.py",
        "purpose": "Breaking Yahoo RSS news, daily % move, and SEC EDGAR 8-K monitor",
        "operations": ["check", "watch"],
        "required_inputs": ["symbols"],
        "data_dependencies": ["yahoo_rss", "sec_edgar"],
        "output_schema": "trader/state/news.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_news.py",
    },
    "trader-analyst": {
        "script": "trader-analyst/facts.py",
        "purpose": "SEC EDGAR XBRL 10-Q/10-K financials and Item 2.02 8-K earnings summary",
        "operations": ["facts", "earnings"],
        "required_inputs": ["symbol", "sec_user_agent"],
        "data_dependencies": ["sec_edgar"],
        "output_schema": "trader/metrics.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_analyst.py",
    },
    "trader-pelosi": {
        "script": "trader-pelosi/ptr.py",
        "purpose": "US House STOCK Act Periodic Transaction Report (PTR) tracker & PDF parser",
        "operations": ["check", "parse"],
        "required_inputs": ["year"],
        "data_dependencies": ["house_clerk_zip_pdf"],
        "output_schema": "trader/state/pelosi.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_pelosi.py",
    },
    "trader-entry": {
        "script": "trader-entry/entry.py",
        "purpose": "Bar-by-bar 1m/5m completed-close breakout entry confirmation",
        "operations": ["watch", "check"],
        "required_inputs": ["symbol", "level_or_orb"],
        "data_dependencies": ["yahoo_finance"],
        "output_schema": "trader/entry.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_entry.py",
    },
    "trader-exit": {
        "script": "trader-exit/exit.py",
        "purpose": "Pre-entry stop-loss, R-multiple target, and flat-by-close planner",
        "operations": ["plan"],
        "required_inputs": ["symbol", "entry", "stop_rule"],
        "data_dependencies": ["trader/entry.json"],
        "output_schema": "trader/plan.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_exit.py",
    },
    "trader-timemachine": {
        "script": "trader-timemachine/timemachine.py",
        "purpose": "10,000-path seeded Monte Carlo bootstrap + 60-day 5m ORB replay",
        "operations": ["replay", "simulate"],
        "required_inputs": ["trader/plan.json"],
        "data_dependencies": ["yahoo_finance", "offline_bars"],
        "output_schema": "trader/timemachine.json",
        "risk_requirements": "run_backtests",
        "test_coverage": "tests/test_timemachine.py",
    },
    "trader-budget": {
        "script": "trader-budget/size.py",
        "purpose": "Loss/position/order/cash constrained sizing + bracket order builder",
        "operations": ["size", "allocate"],
        "required_inputs": ["trader/plan.json", "trader/config.json"],
        "data_dependencies": ["trader/prices.json"],
        "output_schema": "trader/orders.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_budget.py",
    },
    "trader-risk": {
        "script": "trader-risk/check.py",
        "purpose": "12+ pre-trade risk gates and SHA-256 order fingerprinting",
        "operations": ["check"],
        "required_inputs": ["trader/orders.json", "trader/config.json", "trader/prices.json"],
        "data_dependencies": ["trader/state/broker.json"],
        "output_schema": "trader/state/risk.json",
        "risk_requirements": "require_sha256_risk_pass",
        "test_coverage": "tests/test_risk.py, tests/test_phase9_e2e.py",
    },
    "trader-broker": {
        "script": "trader-broker/ticket.py",
        "purpose": "3-gate order ticket display, explicit 'yes' approval, flatten, fill log",
        "operations": ["show", "approve", "result", "flatten"],
        "required_inputs": ["trader/orders.json", "trader/state/risk.json"],
        "data_dependencies": ["trader/state/broker.json", "trader/portfolio.json"],
        "output_schema": "trader/state/broker.json",
        "risk_requirements": "require_explicit_user_yes + require_sha256_risk_pass",
        "test_coverage": "tests/test_broker.py, tests/test_phase9_e2e.py",
    },
    "trader-alerts": {
        "script": "trader-alerts/alerts.py",
        "purpose": "NYSE 2026-2027 clock, delayed quotes, one-shot price/time/stop alerts",
        "operations": ["clock", "quotes", "check", "watch"],
        "required_inputs": ["symbols_or_plan"],
        "data_dependencies": ["yahoo_finance", "stooq"],
        "output_schema": "trader/alerts.json + trader/prices.json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_alerts.py",
    },
    "trader-portfolio": {
        "script": "trader-portfolio/portfolio.py",
        "purpose": "Portfolio equity, unrealized/realized P&L, concentration, beta, stress tests",
        "operations": ["overview", "exposure", "correlation", "stress-test"],
        "required_inputs": ["trader/portfolio.json"],
        "data_dependencies": ["trader/prices.json", "trader/state/broker.json"],
        "output_schema": "portfolio_snapshot_json",
        "risk_requirements": "read_market_data",
        "test_coverage": "tests/test_portfolio_journal.py, tests/test_phase9_e2e.py",
    },
    "trader-journal": {
        "script": "trader-journal/journal.py",
        "purpose": "Persistent trade journal sync, expectancy, average R, profit factor, drawdown",
        "operations": ["sync", "performance", "summary"],
        "required_inputs": ["workspace_state_files"],
        "data_dependencies": ["plan.json", "orders.json", "risk.json", "broker.json"],
        "output_schema": "trader/state/journal.json",
        "risk_requirements": "write_journal_and_logs",
        "test_coverage": "tests/test_portfolio_journal.py, tests/test_phase9_e2e.py",
    },
    "trader-backtest": {
        "script": "trader-backtest/backtest.py",
        "purpose": "Causal event-driven backtester, walk-forward, sensitivity, Sortino",
        "operations": ["run", "walk-forward", "sensitivity"],
        "required_inputs": ["symbol", "strategy", "bars"],
        "data_dependencies": ["trader-data"],
        "output_schema": "backtest_result_json",
        "risk_requirements": "run_backtests",
        "test_coverage": "tests/test_quant_terminal.py, tests/test_phase9_e2e.py",
    },
    "trader-quant": {
        "script": "trader-quant/quant.py",
        "purpose": "Pairs trading, OLS hedge ratio, Engle-Granger ADF cointegration, z-score, beta",
        "operations": ["pairs", "signal", "volatility", "factors"],
        "required_inputs": ["symbols", "bars"],
        "data_dependencies": ["trader-data"],
        "output_schema": "quant_analysis_json",
        "risk_requirements": "run_quant_research",
        "test_coverage": "tests/test_quant_terminal.py",
    },
    "trader-regime": {
        "script": "trader-regime/regime.py",
        "purpose": "Advisory US (SPY) & NSE (^NSEI) market regime detection (auto_modify_risk=False)",
        "operations": ["overview", "detect"],
        "required_inputs": ["symbol_or_bars"],
        "data_dependencies": ["trader-data"],
        "output_schema": "regime_classification_json",
        "risk_requirements": "read_market_data (advisory_only)",
        "test_coverage": "tests/test_quant_terminal.py",
    },
}


def list_engines(repo_root=ROOT, verify_cli=False):
    """Return inventory of all 18 engines with verified script presence and optional CLI probe."""
    out = []
    for name in sorted(ENGINE_SPECS.keys()):
        spec = dict(ENGINE_SPECS[name])
        abs_path = os.path.join(repo_root, spec["script"])
        exists = os.path.isfile(abs_path)
        status = "AVAILABLE" if exists else "MISSING"
        cli_ok = None
        if exists and verify_cli:
            try:
                proc = subprocess.run(
                    [sys.executable, abs_path, "--help"],
                    cwd=repo_root,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    errors="replace",
                    timeout=10,
                    check=False,
                )
                cli_ok = proc.returncode == 0
                status = "VERIFIED" if cli_ok else "CLI_ERROR"
            except Exception:
                cli_ok = False
                status = "CLI_ERROR"
        spec["engine_name"] = name
        spec["script_abs"] = abs_path
        spec["exists"] = exists
        spec["execution_status"] = status
        spec["cli_verified"] = cli_ok
        out.append(spec)
    return out


def get_engine(engine_name, repo_root=ROOT):
    name = str(engine_name or "").strip().lower()
    if name not in ENGINE_SPECS:
        return None
    for item in list_engines(repo_root=repo_root, verify_cli=False):
        if item["engine_name"] == name:
            return item
    return None


def run_engine(engine_name, args=None, repo_root=ROOT, timeout=30):
    """Execute a registered engine safely via subprocess."""
    spec = get_engine(engine_name, repo_root=repo_root)
    if not spec:
        return {"ok": False, "status": "NOT_FOUND", "error": "Unknown engine: {0}".format(engine_name)}
    if not spec["exists"]:
        return {"ok": False, "status": "MISSING", "error": "Script not found: {0}".format(spec["script"])}
    cli_args = list(args or ["--help"])
    if spec["engine_name"] == "trader-broker" and any(a in ("approve", "result") for a in cli_args):
        return {
            "ok": False,
            "status": "CONFIRMATION_REQUIRED",
            "error": "Interactive explicit 'yes' approval required via trader-broker/ticket.py.",
        }
    env = dict(os.environ)
    env.setdefault("PYTHONIOENCODING", "utf-8:replace")
    proc = subprocess.run(
        [sys.executable, spec["script_abs"]] + cli_args,
        cwd=repo_root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
        timeout=timeout,
        check=False,
    )
    return {
        "ok": proc.returncode == 0,
        "engine_name": spec["engine_name"],
        "script": spec["script"],
        "args": cli_args,
        "returncode": proc.returncode,
        "stdout": (proc.stdout or "").strip(),
        "stderr": (proc.stderr or "").strip(),
    }
