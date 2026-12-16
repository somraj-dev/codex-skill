# MARCUS Phase 10 — Experiment Management

`run_strategy_experiment` (`agents/hermes/strategy_experiment.py`) persists reproducible experiment records (`EXP-*`) in `StrategyRegistry` (`trader/state/phase9_2_strategies.json`) with:
- `strategy_id`, `strategy_version`, `config_identity`, `idempotency_key`
- Stage 2 `dataset_identity` (`dataset_id`, `sha256`, `schema_version`, `validation_version`, `normalization_version`)
- `provider`, `freshness`, `validation_status`, `related_event_ids`
- Lifecycle states: `CREATED -> VALIDATED -> RUNNING -> COMPLETED / FAILED / CANCELLED`
