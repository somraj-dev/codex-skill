# MARCUS PHASE 8 — SKILL REGISTRY

MARCUS unifies **16 native quantitative skills** (`agents/hermes/skills/builtins.py`) and **18 Codex-format skills** discovered dynamically from `.agents/skills/*/SKILL.md` (`agents/hermes/skills/discovery.py`) = **34 total registered skills**.

## 1. Native Quantitative Skills (`15 EXECUTABLE`, `1 UNAVAILABLE`)

- `market-regime-analysis`, `technical-analysis`, `volatility-analysis`, `pairs-trading`, `momentum-research`, `mean-reversion`, `backtest-analysis`, `walk-forward-validation`, `monte-carlo-validation`, `portfolio-optimization`, `portfolio-risk-analysis`, `drawdown-analysis`, `execution-quality-analysis`, `market-scanning`, `trade-journal-analysis` -> `EXECUTABLE`.
- `statistical-arbitrage` -> `UNAVAILABLE` (no standalone stat-arb portfolio engine).

## 2. Discovered `.agents/skills/` Codex Skills (`18 EXECUTABLE`)

`trader-alerts`, `trader-analyst`, `trader-backtest`, `trader-broker`, `trader-budget`, `trader-data`, `trader-entry`, `trader-exit`, `trader-journal`, `trader-news`, `trader-nse-scanner`, `trader-pelosi`, `trader-portfolio`, `trader-quant`, `trader-regime`, `trader-risk`, `trader-scanner`, `trader-timemachine`.

## 3. Commands

`/skills`, `/skills list`, `/skills search <query>`, `/skills info <name>`, `/skills run <name>`, `/skills status`, `/skills validate <name>`.
