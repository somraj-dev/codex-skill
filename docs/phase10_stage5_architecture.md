# MARCUS Phase 10 — Stage 5 Architecture

`ResearchToBacktestPipeline` (`agents/hermes/research_pipeline.py`, version `10.5.0`) connects:
- Stage 1 `PersistentTaskRegistry` (task linkage & cancellation)
- Stage 2 `ProviderRegistry.fetch_market_data()` & `validate_ohlcv_dataset()` & `compute_dataset_identity()`
- Stage 3 `AlertManager.list_events()` (event context & IDs)
- Stage 4 `STRATEGY_CATALOG`, `validate_strategy_candidate()`, `run_strategy_experiment()`, `evaluate_strategy_candidate()`
- `ResearchOrchestrator` (9 specialist agents), `research_reporter.py`, and `ResearchMemoryStore`.

No broker execution path is reachable from Stage 5.
