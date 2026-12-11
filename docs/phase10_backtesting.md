# MARCUS Phase 10 — Backtesting & Pipeline

`research_pipeline.py` enforces OHLCV data validation (`INVALID_DATA` rejection) before strategy evaluation, executes `ResearchOrchestrator` and `run_strategy_experiment`, and generates 13-section evidence-backed reports via `research_reporter.py`.
