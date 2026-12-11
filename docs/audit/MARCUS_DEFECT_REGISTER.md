# MARCUS — DEFECT REGISTER (PHASES 1–5)

| ID | Severity | Phase / Feature | Location | Summary & Impact |
|---|---|---|---|---|
| SYS-DEF-01 | `MEDIUM` | P5 / `paper_sim.py` | `agents/hermes/paper_sim.py:193-220` | `submit_orders()` only updates `pf["positions"]` for `side == "buy"`; a `sell` entry order logs a fill without opening a short position or updating cash. |
| SYS-DEF-02 | `MEDIUM` | P5 / `paper_sim.py` | `agents/hermes/paper_sim.py:178-188, 253-335` | Limit orders that do not cross market are stored in `ledger["working_orders"]`, but `step_positions()` never evaluates or fills `working_orders`, nor does `submit_orders` model partial fills. |
| SYS-DEF-03 | `MEDIUM` | P4->P2/3 Integration | `agents/hermes/runtime.py`, `phase3_loop.py` | Phase 4 intelligence (`phase4_bootstrap.py`, `phase4_portfolio_research.py`, `phase4_regime.py`, `phase4_risk.py`) is integrated into `marcus.py` CLI but not yet consumed by `runtime.py` or `phase3_loop.py` (which still use i.i.d. `_bootstrap_trades` and single-symbol `trader-regime`). |
| SYS-DEF-04 | `LOW` | P5 / Standalone Scripts | `agents/hermes/monitor_loop.py`, `orchestrator.py` | `monitor_loop.py` and `orchestrator.py` duplicate/overlap `runtime.py` workflows and are not wired into `marcus.py` CLI. |
| SYS-DEF-05 | `LOW` | P2 / Hermes CLI | `agents/hermes/integrations.py` | `hermes doctor` timed out after 5s (`state: "AVAILABLE"`, `connected: false`); MARCUS runs standalone via local runtime & Codex (`CONNECTED`). |
| FINDING-43C-01 | `LOW` | P4 / Task 4.3 | `tests/test_marcus_phase4_regime.py:299-304` | `test_28` does not assert exact `volatility_percentile` ties or 25th/75th boundary thresholds. |
| FINDING-44-01 | `LOW` | P4 / Task 4.4 | `agents/hermes/phase4_risk.py:261,324` | `weight_kind="actual_holdings"` is caller-asserted metadata without market-value/cash verification. |
| FINDING-44-02 | `LOW` | P4 / Task 4.4 | `agents/hermes/phase4_risk.py:501-522` | `partial_coverage` reports `coverage_ratio` by symbol count without separate `covered_weight`/`uncovered_weight`. |
| FINDING-44-03 | `LOW` | P4 / Task 4.4 | `tests/test_marcus_phase4_risk.py` | `historical_stress` output fields lack dedicated assertions. |
| FINDING-45-01 | `LOW` | P4 / Task 4.5 | `docs/MARCUS_PHASE4_TASK45.md` | Windows `shlex.split` unquoted-backslash limitation omitted from Task 4.5 docs (captured in `MARCUS_PHASE4_FREEZE.md`). |
| FINDING-45-02 | `LOW` | P4 / Task 4.5 | `tests/test_marcus_phase4_cli.py` | Dedicated assertions for `portfolio-risk` standalone `equity_curve` and `portfolio-research --equal-weight` absent from `test_marcus_phase4_cli.py`. |
