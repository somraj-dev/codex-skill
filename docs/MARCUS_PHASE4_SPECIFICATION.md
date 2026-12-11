# Marcus Phase 4 — Portfolio Intelligence & Advanced Quantitative Research Specification

**Status:** PLANNING SPECIFICATION (Design Only — No Phase 4 Implementation Started)  
**Date:** 2026-12-10  
**Frozen Prerequisites:**
- Phase 2 Frozen Baseline (`docs/MARCUS_PHASE2_FREEZE.md`)
- Phase 3 Frozen Baseline (`docs/MARCUS_PHASE3_FREEZE.md`, `docs/MARCUS_PHASE3_LIMITATIONS.md`)
- Immutable Safety Policy (`agents/hermes/permissions.yaml`: `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`)

---

## A. Executive Objective

Phase 4 extends Marcus from a **single-symbol strategy research and paper-candidate engine** (Phase 3) into a **multi-asset portfolio intelligence, temporal robustness, and regime-aware quantitative research system** — while remaining strictly **terminal-only**, **research-only / paper-only**, and **non-breaking** with respect to frozen Phase 2, Phase 3, and all 18 root-level trading engines.

---

## B. Existing Architecture Assessment

### Reusable Root-Level Trading Engines
- `trader-data/data.py`: Unified US & NSE OHLCV fetcher (`fetch_series`), UTC/local timestamp normalization, deduplication, missing-interval & staleness quality reporting, and offline fixture support.
- `trader-scanner/scan.py` & `trader-nse-scanner/nse_orb.py`: Universe discovery and US/NSE setup scanning.
- `trader-news/news.py`: Delayed RSS & SEC 8-K catalyst monitoring.
- `trader-quant/quant.py`: Single-asset momentum/mean-reversion signals, Pearson/Spearman correlation, OLS hedge ratio, Engle-Granger residual ADF cointegration, realized & EWMA volatility, and beta.
- `trader-regime/regime.py`: Advisory market regime classifier (`classify_regime`) using 20-bar Kaufman Efficiency Ratio (`TRENDING_UP`, `TRENDING_DOWN`, `RANGING`), 20-day realized volatility percentile (`HIGH_VOL`, `NORMAL_VOL`, `LOW_VOL`), breadth (`% > 20-SMA`), and `RISK_ON`/`NEUTRAL`/`RISK_OFF`.
- `trader-entry/entry.py`, `trader-exit/exit.py`, `trader-timemachine/timemachine.py`: Intraday ORB confirmation, pre-entry stop/target planning, and 10,000-path Monte Carlo replay.
- `trader-backtest/backtest.py`: Causal single-symbol bar-by-bar simulator (`run_backtest_on_bars`, signal on bar `t` close -> fill on bar `t+1` open) with slippage, spread, commissions, and liquidity participation caps.
- `trader-budget/size.py`: Risk-bounded share sizing (`size_trade`, `bracket_order`) and `--weights` target allocation.
- `trader-risk/check.py`: Authoritative pre-trade risk gate producing SHA-256 fingerprinted `PASS`/`BLOCK` verdicts.
- `trader-portfolio/portfolio.py`: Read-only snapshot analytics (`analyze_portfolio`) over `portfolio.json` & `prices.json` computing equity, cash, sector/market exposure, HHI concentration, pairwise return correlation (`_corr`), beta (`_beta`), and 4 static stress scenarios.
- `trader-journal/journal.py` & `agents/hermes/intelligence.py`: Trade ledger reconciliation, deduplication, and performance reporting.

### Reusable Marcus Phase 2 & Phase 3 Infrastructure
- **Phase 2 (`agents/hermes/`):** `bus.py` (FileLock, dependency DAG, audit log), `runtime.py` & `registry.py` (7-agent capability runtime), `paper_sim.py` (isolated paper ledger), `memory.py` (versioned memory & lineage), `session.py`, `integrations.py`.
- **Phase 3 (`agents/hermes/phase3_*.py`):** `phase3_discovery.py` (hypotheses & validated strategy generation), `phase3_validation.py` (experiment runner, bounded grid/random optimizer, chronological walk-forward, `ascii_sparkline`), `phase3_robustness.py` (ordered robustness gates, i.i.d. bootstrap, tournament), `phase3_loop.py` (end-to-end research loop & `validate_paper_candidate`), `phase3_memory.py` (checksummed Phase 3 stores).

---

## C. Current Capability Gaps

1. **No Multi-Asset Portfolio Simulation:** `trader-backtest/backtest.py` and `phase3_validation.py` simulate one symbol at a time; they cannot align multi-symbol calendars, allocate shared capital across concurrent signals, rebalance weights, or measure portfolio-level drawdown and turnover.
2. **i.i.d. Bootstrap Only:** `phase3_robustness.py` (`_bootstrap_trades`) resamples individual trade P&Ls independently with replacement, ignoring serial correlation, volatility clustering, and losing streaks.
3. **No Research-vs-Portfolio Risk Separation:** `trader-portfolio/portfolio.py` analyzes static holdings snapshots, but there is no dynamic portfolio-level risk simulator (volatility targeting, correlation concentration limits, aggregate drawdown limits) for multi-asset strategy research.
4. **Point-in-Time Regime Only:** `trader-regime/regime.py` classifies only the latest bar window (`closes[-21:]`); it does not produce historical regime time series for regime-conditioned backtest attribution, stress-correlation shifts, or OOS regime-transition testing.
5. **Limited Terminal Portfolio Visualization:** `marcus.py` renders ASCII tables and single-line sparklines, but lacks multi-line ASCII equity/drawdown charts, correlation matrices, symbol attribution tables, and regime breakdowns.

---

## D. Proposed Phase 4 Architecture

Phase 4 will be implemented as **additive, isolated modules** under `agents/hermes/phase4_*.py` with persistent state under `trader/state/phase4/`, leaving all Phase 2 and Phase 3 modules untouched except for additive CLI/shell registration in `marcus.py`:

```text
trader-data (fetch_series)
    |
    v
phase4_portfolio_research.py  <-- aligns multi-symbol bars, simulates shared capital,
    |                             rebalancing, portfolio costs & symbol attribution
    +---> phase4_regime.py    <-- historical regime series, stress-correlation & OOS transitions
    |
    +---> phase4_bootstrap.py <-- moving/circular/stationary block bootstrap (additive to Phase 3 i.i.d.)
    |
    +---> phase4_risk.py      <-- research-level portfolio risk metrics & allocation constraints
    |                             (advisory; trader-risk/check.py remains authoritative for orders)
    v
phase4_cli.py / marcus.py     <-- terminal-only ASCII charts, correlation matrix & reports
```

---

## E. Multi-Asset Portfolio Research Design

1. **Multi-Symbol Historical Data Alignment:**
   - Align bars across symbols by normalized trading date (`timestamp_local[:10]` in market timezone, or UTC timestamp for intraday).
   - **Calendar handling:** Support `inner_join` (strict common trading days — default to avoid forward-fill bias) and `explicit_missing_report` (disclose dropped dates, market holiday differences between US/NSE, and partial coverage).
   - **Survivorship & look-ahead:** Explicitly record static-universe survivorship disclaimer and enforce bar `t` close signal -> bar `t+1` open execution across all symbols simultaneously.
2. **Capital Allocation & Rebalancing:**
   - Supported allocation schemes: `equal_weight`, `inverse_volatility` (trailing `N`-bar realized vol, causal `bars[0..t]`), `risk_parity_approx`, and `signal_weighted` (bounded by `max_symbol_weight` and `min_cash_buffer_pct`).
   - Rebalancing schedules: `none` (signal-driven), `periodic` (e.g., weekly/monthly bar count), and `threshold` (drift > `delta`).
3. **Portfolio vs. Strategy Performance Separation:**
   - **Strategy-level metrics** (per symbol/strategy): standalone Sharpe, win rate, trade count.
   - **Portfolio-level metrics** (shared capital): portfolio equity curve, cumulative/annualized return, portfolio realized volatility, portfolio max drawdown, Sharpe & Sortino ratios, aggregate turnover, portfolio-level transaction costs (commissions + slippage + spread per rebalance/fill), **symbol-level P&L contribution**, and **sector/market concentration**.

---

## F. Advanced Bootstrap and Temporal Robustness Design

Phase 4 adds temporal-dependence-aware resampling in `phase4_bootstrap.py` **without replacing** Phase 3's `_bootstrap_trades`:

| Method | Mechanism | Assumptions | Advantages | Disadvantages |
|---|---|---|---|---|
| **Moving Block Bootstrap (MBB)** | Samples overlapping blocks of fixed length `L` with replacement | Stationarity within blocks; dependence decays beyond `L` | Preserves short-range serial correlation & drawdown clustering | Edge effects (end observations sampled less often); sensitive to `L` |
| **Circular Block Bootstrap (CBB)** | Wraps series into a circle before sampling overlapping blocks of length `L` | Periodic boundary approximation | Eliminates MBB edge under-weighting | May create artificial boundary jump between end and start |
| **Stationary Bootstrap (SB)** | Samples blocks with random geometric length `p = 1/L_avg` (Politis-Romano) | Weak stationarity | Stationary resampled series; less sensitive to exact `L` | Higher variance in block-length realizations on small samples |

- **Sample-Size Requirements:** Require minimum `N >= 20` trades (or `>= 60` daily portfolio return bars) before reporting block-bootstrap confidence intervals (`p5`, `p25`, `median`, `p95`); otherwise return `INSUFFICIENT_EVIDENCE`.
- **Regime-Dependent & Parameter Stability:** Evaluate block bootstrap conditioned on regime segments and report parameter-stability variance across chronological windows.

---

## G. Portfolio Risk Architecture

Clearly separates **Research-Level Portfolio Risk Metrics** (computed during simulation/evaluation) from **Enforceable Order-Level Trading Controls**:

- **Research-Level Portfolio Risk Controls (`phase4_risk.py`):**
  - Maximum portfolio drawdown limit (e.g. `max_portfolio_dd_pct`)
  - Maximum single-symbol weight (`max_symbol_exposure_pct`) and sector exposure (`max_sector_exposure_pct`)
  - Correlation concentration alert/cap (pairwise correlation > `0.75` or effective number of bets `< min_effective_bets`)
  - Portfolio volatility limit / target (`max_annualized_vol_pct`)
  - Available capital & cash buffer floor (`min_cash_buffer_pct`)
  - Stress scenarios: historical worst-window replay, `2x` correlation-shock scenario, `2x` execution-cost stress, and sector shock.
- **Authoritative Order-Level Enforcement:**
  - `trader-risk/check.py` remains the **sole authoritative pre-trade risk gate** for any `trader/orders.json` entry.
  - Phase 4 research verdicts (`PASS`/`WARN`/`REJECT`) never modify `trader/config.json`, never loosen limits, and never authorize live or autonomous execution.

---

## H. Market Regime Integration

Extends `trader-regime/regime.py` (`classify_regime`) over rolling historical windows (`t = 25..N`, strictly causal `bars[0..t]`):

1. **Historical Regime Series:** Labels each bar `t` with `(trend_regime, vol_regime, risk_sentiment)` (`TRENDING_UP`/`TRENDING_DOWN`/`RANGING` x `HIGH_VOL`/`NORMAL_VOL`/`LOW_VOL`).
2. **Regime-Conditioned Attribution:** Aggregates portfolio return, Sharpe, drawdown, and trade win rate per regime bucket.
3. **Stress-Correlation Shifts:** Computes separate pairwise correlation matrices during `NORMAL_VOL`/`LOW_VOL` vs `HIGH_VOL`/`RISK_OFF` regimes to quantify diversification breakdown during market stress.
4. **Regime-Transition Detection & OOS Validation:** Detects regime transitions (`ER` or `vol_percentile` crossings) and requires chronological out-of-sample validation before any regime-adaptive exposure rule can be considered valid.

---

## I. Marcus CLI Visualization Design

Strictly terminal-only (no web server, browser UI, or GUI), reusing `marcus.py`'s `render_table` and `_Palette`:

1. **ASCII Equity Curve & Drawdown Chart:** Multi-row scaled ASCII line/bar plot (`width=60, height=10`) showing portfolio equity vs benchmark and underwater drawdown % below `0%`.
2. **Daily & Cumulative P&L Table:** Compact tabular summary with ANSI green/red P&L coloring.
3. **Symbol Contribution & Capital Allocation Table:** Symbol, weight %, allocated capital, realized/unrealized P&L, contribution %, and turnover.
4. **Sector & Market Exposure Table:** Reusing `trader-portfolio/portfolio.py` exposure breakdown with limit breach indicators.
5. **ASCII Correlation Matrix:** Square matrix of pairwise correlations (`[-1.00 .. +1.00]`) with high-correlation flags (`>= 0.75`).
6. **Regime & Strategy Comparison Tables:** Side-by-side OOS Sharpe, drawdown, block-bootstrap `p5`, and regime-conditioned metrics.

---

## J. Data Requirements

- **Multi-symbol OHLCV:** Consistent `interval` (primarily `1d` for multi-asset portfolio research; `5m` optional for intraday), aligned timestamps, minimum `60` overlapping clean bars for portfolio/regime analysis.
- **Metadata:** Sector/market mappings (reusing `trader-portfolio` sector map), explicit handling of missing bars and market-calendar mismatches (US vs NSE).
- **Determinism:** Offline fixture directories (`--offline PATH`) and seeded RNGs (`seed=42`) for all stochastic/bootstrap components.

---

## K. Proposed Module Structure

### 1. `agents/hermes/phase4_portfolio_research.py`
- **Responsibility:** Multi-symbol bar alignment, shared-capital causal portfolio simulation, allocation/rebalancing, transaction costs, and symbol/sector attribution.
- **Inputs:** List of symbols, strategy specs/signals, `ohlcv_series` dict, allocation config (`method`, `rebalance`, `initial_capital`, `cost_assumptions`).
- **Outputs:** Versioned `portfolio_research_report` JSON (`equity_curve`, `portfolio_metrics`, `symbol_contributions`, `turnover`, `alignment_report`, `mode="SIMULATED_PORTFOLIO_BACKTEST"`).
- **Dependencies:** `trader-data/data.py`, `trader-backtest/backtest.py` (signal adapters), `trader-portfolio/portfolio.py` (sector/market helpers), `phase3_discovery.py` (param validation).
- **Failure conditions:** `< 2` valid symbols, `< 25` aligned overlapping bars, non-finite prices, invalid allocation weights (`sum != 1` or negative).
- **Required tests:** Calendar alignment with missing dates, causal bar `t+1` execution, hand-calculated 2-asset portfolio return/drawdown/costs, rebalancing & turnover accuracy, survivorship/missing-data rejection.

### 2. `agents/hermes/phase4_bootstrap.py`
- **Responsibility:** Temporal-dependence-aware block bootstrap (`moving_block`, `circular_block`, `stationary_bootstrap`) over trade P&Ls or portfolio bar returns.
- **Inputs:** Chronological return/PnL series, `method`, `block_length`, `n_boot`, `seed`.
- **Outputs:** `temporal_bootstrap_report` (`method`, `block_length`, `sample_size`, `positive_pct`, `p5`, `p25`, `median`, `p95`, `max_drawdown_p95`, `autocorrelation_lag1`, `status`).
- **Dependencies:** Standard library (`math`, `random`) only.
- **Failure conditions:** Insufficient sample size (`< 20` trades or `< 60` bars -> `INSUFFICIENT_EVIDENCE`), non-finite values, `block_length < 1` or `> N`.
- **Required tests:** Deterministic seeding, MBB/CBB/SB block preservation on serially correlated synthetic series vs i.i.d. series, `INSUFFICIENT_EVIDENCE` on small samples, boundary `block_length`.

### 3. `agents/hermes/phase4_risk.py`
- **Responsibility:** Research-level portfolio risk evaluation (drawdown, symbol/sector caps, correlation concentration, volatility limits, stress scenarios).
- **Inputs:** `portfolio_research_report`, pairwise correlation matrix, `portfolio_risk_limits` config.
- **Outputs:** `portfolio_risk_assessment` (`verdict`: `PASS`/`WARN`/`REJECT`, `breaches`, `stress_results`, `effective_bets`).
- **Dependencies:** `trader-portfolio/portfolio.py`, `phase4_portfolio_research.py`.
- **Failure conditions:** Missing/malformed portfolio metrics, non-finite inputs, `permissions.yaml` unsafe (fail-closed).
- **Required tests:** Drawdown/exposure/correlation/volatility breach detection, stress scenario calculations, fail-closed on missing inputs, non-interference with `trader-risk/check.py`.

### 4. `agents/hermes/phase4_regime.py`
- **Responsibility:** Causal rolling historical regime classification, regime-conditioned performance attribution, and stress-correlation analysis.
- **Inputs:** Benchmark `ohlcv_series`, optional breadth series, portfolio return series, symbol return series.
- **Outputs:** `regime_intelligence_report` (`regime_series`, `performance_by_regime`, `normal_vs_stress_correlations`, `transitions`).
- **Dependencies:** `trader-regime/regime.py` (`classify_regime`), `trader-portfolio/portfolio.py` (`_corr`).
- **Failure conditions:** `< 25` bars, misaligned benchmark/portfolio dates.
- **Required tests:** Causal rolling window (no future bar leakage), regime-conditioned return attribution on synthetic bull/bear/sideways fixture, stress-correlation shift detection.

### 5. `agents/hermes/phase4_cli.py` (wired into `marcus.py`)
- **Responsibility:** Terminal-only ASCII charts (equity curve, drawdown, correlation matrix, attribution/regime tables) and Phase 4 CLI/shell commands (`/portfolio-research`, `/block-bootstrap`, `/portfolio-risk-sim`, `/regime-report`).
- **Inputs:** Phase 4 report JSONs or CLI arguments.
- **Outputs:** Formatted ASCII/ANSI terminal text and `--json` output.
- **Dependencies:** `marcus.py` (`render_table`, `_Palette`), `phase4_*.py`.
- **Failure conditions:** Empty/missing data handled gracefully without crashing; invalid CLI flags return non-zero exit with usage message.
- **Required tests:** Non-crashing empty/valid rendering, `--json` schema validity, shell slash-command routing.

---

## L. Testing and Validation Strategy

- **Unit & Numerical Tests:** Hand-calculated 2-asset and 3-asset portfolio fixtures verifying exact weights, rebalance trades, costs, portfolio return, and drawdown.
- **Leakage & Causality Tests:** Verify rolling regime classification and inverse-vol allocation at bar `t` never change when bars `t+1..N` are altered.
- **Temporal Bootstrap Verification:** Synthetic AR(1) / autocorrelated PnL series proving block bootstrap captures higher drawdown tail risk (`p5` / `max_drawdown_p95`) than i.i.d. bootstrap.
- **Safety & Regression:** Verify `permissions.yaml` unchanged, `trader-risk/check.py` remains authoritative, and all 449 existing Phase 1–3 + NSE tests remain passing.

---

## M. Dependencies and Implementation Risks

- **Zero external dependencies:** Must remain Python 3.8+ standard-library only (matching `test_repo.py`).
- **Data alignment risk:** US vs NSE holidays differ; cross-market portfolios must use `inner_join` or explicit missing-bar disclosure rather than silent forward-filling.
- **Overfitting risk:** Regime-adaptive allocation rules must be validated out-of-sample; otherwise regime conditioning becomes an additional degree of overfit freedom.
- **Threshold calibration:** Portfolio risk limits and block lengths must be explicit and configurable, not hard-coded magic numbers.

---

## N. Phase 4 Implementation Roadmap

Recommended isolated implementation order:
1. **Task 4.1 (`phase4_bootstrap.py`):** Implement Moving, Circular, and Stationary Block Bootstrap + unit tests (zero coupling to other Phase 4 modules).
2. **Task 4.2 (`phase4_portfolio_research.py`):** Implement multi-symbol bar alignment and shared-capital causal portfolio simulation + numerical tests.
3. **Task 4.3 (`phase4_regime.py`):** Implement causal rolling regime series, regime-conditioned attribution, and stress-correlation analysis + leakage tests.
4. **Task 4.4 (`phase4_risk.py`):** Implement research-level portfolio risk limits and stress scenarios + breach tests.
5. **Task 4.5 (`phase4_cli.py` & `marcus.py`):** Add terminal ASCII equity/drawdown charts, correlation matrix, and CLI/shell commands + integration tests.

---

## O. Acceptance Criteria

Phase 4 may be accepted only when:
1. Multi-asset portfolio simulation matches independent hand calculations and prevents look-ahead/alignment leakage.
2. Block bootstrap (`MBB`, `CBB`, `SB`) is deterministic, preserves temporal dependence, and fails closed on insufficient samples.
3. Research-level portfolio risk checks operate cleanly without weakening `trader-risk/check.py` or `permissions.yaml`.
4. Rolling regime intelligence is strictly causal and validated out-of-sample.
5. All terminal visualizations remain strictly terminal-only (no GUI/web).
6. All 449 existing Phase 1–3 tests plus new Phase 4 tests pass with 0 failures.

---

## First Isolated Phase 4 Development Task

**Task 4.1 — `agents/hermes/phase4_bootstrap.py`:** Implement Moving Block Bootstrap (`MBB`), Circular Block Bootstrap (`CBB`), and Stationary Bootstrap (`SB`) as a standalone, Python 3.8+ standard-library module with `tests/test_marcus_phase4_bootstrap.py`, preserving Phase 3's i.i.d. `_bootstrap_trades` untouched.
