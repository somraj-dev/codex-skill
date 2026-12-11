# MARCUS Phase 9 — Skill Execution Matrix (34 Skills)

Discovered via `agents/hermes/skills/discovery.py::build_unified_skill_registry()` and validated via `/skills validate all`:
- **Total Registered:** 34 (16 built-in Python quantitative skills + 18 `.agents/skills/*/SKILL.md` skills)
- **EXECUTABLE & Validated:** 33 / 34
- **UNAVAILABLE (Honest Disclosure):** 1 / 34 (`statistical-arbitrage` — multi-factor stat-arb portfolio execution is unimplemented; single-pair `pairs-trading` IS `EXECUTABLE`).

## Built-in Quantitative Skills (16)

1. `market-regime-analysis` — EXECUTABLE (`phase4_regime.py`)
2. `portfolio-risk-analysis` — EXECUTABLE (`phase4_risk.py`)
3. `drawdown-analysis` — EXECUTABLE (`phase4_risk.py`)
4. `portfolio-optimization` — EXECUTABLE (`phase4_portfolio_research.py`)
5. `monte-carlo-validation` — EXECUTABLE (`phase4_bootstrap.py`)
6. `backtest-analysis` — EXECUTABLE (`trader-backtest/backtest.py`)
7. `momentum-research` — EXECUTABLE (`trader-backtest/backtest.py`)
8. `mean-reversion` — EXECUTABLE (`trader-backtest/backtest.py`)
9. `walk-forward-validation` — EXECUTABLE (`phase3_validation.py`)
10. `volatility-analysis` — EXECUTABLE (`trader-quant/quant.py`)
11. `pairs-trading` — EXECUTABLE (`trader-quant/quant.py`)
12. `factor-research` — EXECUTABLE (`trader-quant/quant.py`)
13. `market-scanning` — EXECUTABLE (`trader-scanner/scan.py` / `trader-nse-scanner/nse_orb.py`)
14. `strategy-comparison` — EXECUTABLE (`phase3_memory.py`)
15. `performance-attribution` — EXECUTABLE (`intelligence.py`)
16. `statistical-arbitrage` — **UNAVAILABLE** (multi-factor stat-arb portfolio engine not implemented)

## Discovered `.agents/skills` (18)

All 18 (`trader-alerts`, `trader-analyst`, `trader-backtest`, `trader-broker`, `trader-budget`, `trader-data`, `trader-entry`, `trader-exit`, `trader-journal`, `trader-news`, `trader-nse-scanner`, `trader-pelosi`, `trader-portfolio`, `trader-quant`, `trader-regime`, `trader-risk`, `trader-scanner`, `trader-timemachine`) are **EXECUTABLE** with `trader-broker` `approve`/`result` guarded for interactive confirmation only.
