# MARCUS Phase 9 — Engine Integration Matrix (All 18 Engines)

Registered in `agents/hermes/engine_registry.py` and verified via `engine_registry.list_engines(verify_cli=True)` (**18 / 18 VERIFIED**):

| Engine | Script | Operations | Data Dependencies | Output Schema | Test Coverage | Status |
| --- | --- | --- | --- | --- | --- | --- |
| `trader-alerts` | `trader-alerts/alerts.py` | `clock`, `quotes`, `check`, `watch` | Yahoo, Stooq | `alerts.json`, `prices.json` | `test_alerts.py` | **VERIFIED** |
| `trader-analyst` | `trader-analyst/facts.py` | `facts`, `earnings` | SEC EDGAR | `metrics.json` | `test_analyst.py` | **VERIFIED** |
| `trader-backtest` | `trader-backtest/backtest.py` | `run`, `walk-forward`, `sensitivity` | `trader-data` | `backtest_result_json` | `test_quant_terminal.py`, `test_phase9_e2e.py` | **VERIFIED** |
| `trader-broker` | `trader-broker/ticket.py` | `show`, `approve`, `result`, `flatten` | `broker.json`, `portfolio.json` | `broker.json` | `test_broker.py`, `test_phase9_e2e.py` | **VERIFIED** |
| `trader-budget` | `trader-budget/size.py` | `size`, `allocate` | `prices.json` | `orders.json` | `test_budget.py` | **VERIFIED** |
| `trader-data` | `trader-data/data.py` | `overview`, `fetch`, `quality` | Yahoo, Stooq, Alpaca | `ohlcv_series` + `data_quality_report` | `test_data.py`, `test_data_cache.py` | **VERIFIED** |
| `trader-entry` | `trader-entry/entry.py` | `watch`, `check` | Yahoo | `entry.json` | `test_entry.py` | **VERIFIED** |
| `trader-exit` | `trader-exit/exit.py` | `plan` | `entry.json` | `plan.json` | `test_exit.py` | **VERIFIED** |
| `trader-journal` | `trader-journal/journal.py` | `sync`, `performance`, `summary` | `plan/orders/risk/broker` | `journal.json` | `test_portfolio_journal.py`, `test_phase9_e2e.py` | **VERIFIED** |
| `trader-news` | `trader-news/news.py` | `check`, `watch` | Yahoo RSS, SEC EDGAR | `news.json` | `test_news.py` | **VERIFIED** |
| `trader-nse-scanner` | `trader-nse-scanner/nse_orb.py` | `scan`, `status` | Yahoo, NSE holidays | `nse_signal_history.json` | `trader-nse-scanner/tests/` (32) | **VERIFIED** |
| `trader-pelosi` | `trader-pelosi/ptr.py` | `check`, `parse` | House Clerk ZIP/PDF | `pelosi.json` | `test_pelosi.py` | **VERIFIED** |
| `trader-portfolio` | `trader-portfolio/portfolio.py` | `overview`, `exposure`, `correlation`, `stress-test` | `prices.json`, `broker.json` | `portfolio_snapshot_json` | `test_portfolio_journal.py`, `test_phase9_e2e.py` | **VERIFIED** |
| `trader-quant` | `trader-quant/quant.py` | `pairs`, `signal`, `volatility`, `factors` | `trader-data` | `quant_analysis_json` | `test_quant_terminal.py` | **VERIFIED** |
| `trader-regime` | `trader-regime/regime.py` | `overview`, `detect` | `trader-data` | `regime_classification_json` | `test_quant_terminal.py` | **VERIFIED** |
| `trader-risk` | `trader-risk/check.py` | `check` | `broker.json` | `risk.json` | `test_risk.py`, `test_phase9_e2e.py` | **VERIFIED** |
| `trader-scanner` | `trader-scanner/scan.py` | `universe`, `daily`, `orb` | Nasdaq Trader, Yahoo | `watchlist.json` | `test_scanner.py` | **VERIFIED** |
| `trader-timemachine` | `trader-timemachine/timemachine.py` | `replay`, `simulate` | Yahoo, offline bars | `timemachine.json` | `test_timemachine.py` | **VERIFIED** |
