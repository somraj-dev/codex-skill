# Phase 9 — Full System Audit & Quantitative Trading Validation

**Repository:** `somraj-dev/codex-skill`  
**Audit Date:** 2026-12-07  
**Scope:** End-to-end technical, integration, quantitative, security, performance, and paper-trading readiness audit across all 18 Codex skills, `alpha_mt5/`, `.codex/config.toml`, and `tests/`.

---

## A. Executive Summary

The repository has been audited end-to-end and verified against live code, offline fixtures, and mocked broker/network failure tests. During the audit, **four real integration/edge-case defects** were identified and fixed:
1. `trader-portfolio/portfolio.py` failed to read `trader-broker/ticket.py` positions (`"ticker"`, `"shares"`, `"lots"`) and `trader-alerts/alerts.py` `prices.json` (`{"prices": {...}}`).
2. `trader-journal/journal.py` `sync` missed `trader-risk/check.py` verdicts (`"results"` key) and `trader-broker/ticket.py` timestamps (`"at"` key).
3. `trader-backtest/backtest.py` lacked Sortino ratio and conservative intrabar stop-loss/take-profit execution.
4. `trader-quant/quant.py` `adf_residual_test` raised `ValueError` on zero-variance/collinear spreads.

After fixing these issues and adding end-to-end integration and security tests (`tests/test_phase9_e2e.py`), **all 377 main tests and 32 NSE scanner tests (409 total) pass** with zero external `pip` dependencies.

---

## B. Module Health Matrix

| Module | Functionality | Integration | Tests | Status |
| --- | --- | --- | --- | --- |
| `trader-data` | Unified US/NSE OHLCV, ET/IST, quality checks | Shared `contracts.py` + schemas | `test_data.py` (7) | **PASS** |
| `trader-scanner` | US universe (~5,900) + daily/5m ORB | Writes `watchlist.json` | `test_scanner.py` | **PASS** |
| `trader-news` | Yahoo RSS + % move + SEC 8-K Atom | Reads `watchlist/plan/portfolio` | `test_news.py` | **PASS** |
| `trader-analyst` | SEC EDGAR XBRL 10-Q/K + Item 2.02 8-K | Writes `metrics.json` | `test_analyst.py` | **PASS** |
| `trader-pelosi` | House Clerk PTR ZIP/PDF + overlap | Reads `portfolio.json` | `test_pelosi.py` | **PASS** |
| `trader-entry` | 1m/5m completed-close entry timer | Writes `entry.json` | `test_entry.py` | **PASS** |
| `trader-exit` | Pre-entry stop, R-target, `flat_by` | Writes `plan.json` | `test_exit.py` | **PASS** |
| `trader-timemachine` | 10k Monte Carlo + 60d 5m ORB replay | Reads `plan.json` | `test_timemachine.py` | **PASS** |
| `trader-budget` | 4-limit sizing + bracket order | Writes `orders.json` | `test_budget.py` | **PASS** |
| `trader-risk` | 12+ gates + SHA-256 fingerprint | Writes `state/risk.json` | `test_risk.py` + `test_phase9_e2e.py` | **PASS** |
| `trader-broker` | 3-gate ticket, `"yes"`, fills, flatten | Updates `portfolio.json` & `broker.json` | `test_broker.py` + `test_phase9_e2e.py` | **PASS** |
| `trader-alerts` | NYSE 2026-27 clock, Yahoo/Stooq, watches | Writes `alerts.json`, `prices.json` | `test_alerts.py` | **PASS** |
| `trader-portfolio` | Exposure, P&L, beta, DD, stress-test | Reconciles `ticket.py` & `alerts.py` | `test_portfolio_journal.py` + `test_phase9_e2e.py` | **PASS** |
| `trader-journal` | Lifecycle sync, expectancy, R, PF | Syncs `plan/orders/risk/broker` | `test_portfolio_journal.py` + `test_phase9_e2e.py` | **PASS** |
| `trader-backtest` | Causal backtest, WF, sensitivity, Sortino | Uses `trader-data` | `test_quant_terminal.py` + `test_phase9_e2e.py` | **PASS** |
| `trader-quant` | Pairs, ADF cointegration, z-score, beta | Uses `trader-data` | `test_quant_terminal.py` | **PASS** |
| `trader-regime` | Trend/vol/risk-on/breadth (`auto_modify_risk=False`) | Uses `trader-data` | `test_quant_terminal.py` | **PASS** |
| `trader-nse-scanner` | NSE 5m ORB (IST, 2026 holidays, 1.5x vol) | Isolated (`nse_signal_history.json`) | `trader-nse-scanner/tests` (32) | **PASS** |
| `alpha_mt5` | Read-only MT5 adapter + demo risk gate | Isolated (`execution_authorized=False`) | `test_mt5_readonly_adapter.py`, `test_alpha_mt5_risk.py` | **PASS** |

---

## C. Critical Findings & Fixed Defects

1. **[P1 — FIXED] Portfolio & Prices Schema Mismatch (`trader-portfolio/portfolio.py`)**:
   - *Cause:* `ticket.py` writes `portfolio.json` positions with `"ticker"`, `"shares"`, and `"lots"`, and `alerts.py` writes `prices.json` with `{"prices": {...}}`. `portfolio.py` previously expected `"symbol"`/`"qty"` and flat `prices.json`.
   - *Fix:* Updated `_extract_positions()` in `trader-portfolio/portfolio.py` to support both schemas and compute `avg_cost` from FIFO `lots`.
2. **[P1 — FIXED] Journal Sync Schema Mismatch (`trader-journal/journal.py`)**:
   - *Cause:* `check.py` writes verdicts under `"results"`, and `ticket.py` writes timestamps under `"at"` with `status == "filled"`. `journal.py sync` missed both.
   - *Fix:* Updated `sync_from_workspace()` to ingest `risk["results"]` and `broker` `"at"` timestamps + `"fill"` stage with idempotent SHA-256 deduplication.
3. **[P1 — FIXED] Backtest Sortino & Stop-Loss/Take-Profit (`trader-backtest/backtest.py`)**:
   - *Fix:* Added conservative intrabar `stop_loss_pct` / `take_profit_pct` execution (stop checked before target on same bar, gap-down aware) and `sortino_ratio`.
4. **[P2 — FIXED] Zero-Variance Spread Crash (`trader-quant/quant.py`)**:
   - *Fix:* `adf_residual_test()` now catches zero-variance spreads cleanly and returns `cointegrated_5pct: False`.

---

## D. Quantitative Validation

- **Look-Ahead Bias:** Verified in `test_quant_terminal.py` (`test_no_lookahead_bias_fills_next_bar_open`): signals evaluated on bar `t` close execute strictly on bar `t+1` open.
- **Transaction Costs:** Commissions, `slippage_bps`, half-`spread_bps`, and `max_volume_participation_pct` liquidity caps are applied on both entry and exit.
- **Survivorship Bias:** Static symbol lists carry an explicit `survivorship_warning` in `backtest_result`.
- **Statistical Methods:** Pearson/Spearman correlations, OLS hedge ratio, Engle-Granger residual ADF (`-2.86` 5% critical value), EWMA volatility (`lambda=0.94`), Sharpe, Sortino, and Kaufman Efficiency Ratio are deterministic and verified offline.

---

## E. Integration & Security Audit

- **Mandatory 3-Gate Execution:** Preserved intact: (1) `trader-risk/check.py` `PASS` + SHA-256 fingerprint, (2) explicit per-order `"yes"` in `ticket.py approve`, (3) Codex CLI `approval_policy = "on-request"` + MCP `approval_mode = "prompt"`.
- **Tamper & Rejection Tests:** Verified in `test_phase9_e2e.py` that mutating an order after `check.py` blocks `ticket.py approve` (`NOT READY`), non-`"yes"` replies are refused, and rejected/failed orders never mutate `portfolio.json`.
- **Paper-Trading Default & Secret Hygiene:** `"paper": true` in `config.example.json` and `ALPACA_PAPER_TRADE="true"` in `codex_mcp_example.toml`. No credentials are logged or committed.
- **Isolated Modules:** `trader-nse-scanner` and `alpha_mt5` remain cleanly isolated; `trader-regime` enforces `auto_modify_risk: false`.

---

## F. Performance & Reliability (1,000-Bar Offline Benchmarks)

| Operation | Latency | Peak Traced Memory |
| --- | --- | --- |
| `trader-backtest` (`run_backtest_on_bars`, 1,000 bars) | `50.15 ms` | `137.8 KiB` |
| `trader-quant` (`analyze_pairs`, 1,000 bars) | `26.69 ms` | `255.0 KiB` |
| `trader-regime` (`classify_regime`, 1,000 bars) | `22.61 ms` | `71.2 KiB` |

- **Rate-Limit & Outage Handling:** `trader-data` implements `query2` -> `query1` -> `stooq` fallback with polite pauses and clean `ProviderError` failure when all providers are down (verified in `test_data_provider_outage_fails_cleanly_without_fabricating`).

---

## G. Recommended Fixes (Prioritized)

- **P0 (Critical Safety):** None open — all 3 execution safety gates and paper-only defaults verified.
- **P1 (Core Correctness):** All 3 P1 items (Portfolio/Broker schema reconciliation, Journal sync reconciliation, Backtest Sortino & stop/target) **FIXED** in Phase 9.
- **P2 (Reliability/Integration):** Consider unifying `trader-scanner`/`trader-entry` HTTP fetchers onto `trader-data/data.py` in Phase 10 to eliminate duplicate Yahoo fetch code.
- **P3 (Usability):** Add live NSE paper-order broker adapter only if/when an Indian broker MCP (e.g., Kite/Dhan) is explicitly desired and gated behind the same 3-gate approval model.

---

## H. Paper Trading Readiness

**Assessment: READY FOR CONTROLLED PAPER TESTING**

- All 377 main tests and 32 NSE scanner tests pass offline.
- End-to-end US pipeline (`exit -> budget -> risk -> broker -> portfolio -> journal`) is reconciled and verified.
- Paper-trading defaults, SHA-256 order fingerprinting, explicit `"yes"` confirmation, and Codex CLI prompt gates are all enforced.
