# MARCUS Phase 10 — Strategy Discovery Architecture (Stage 4)

## Pipeline
`STRATEGY DISCOVERY -> CANDIDATE VALIDATION -> DATASET VALIDATION -> EXPERIMENT CONFIGURATION -> BACKTEST -> PERFORMANCE ANALYSIS -> ROBUSTNESS TESTING -> COMPARISON -> STRATEGY REGISTRY -> RESEARCH REPORT`

## Modules Extended
- `agents/hermes/strategy_registry.py`: Typed candidates (`STRATEGY_CATEGORIES`, `STRATEGY_LIFECYCLE`), `config_identity`, `validate_strategy_candidate`, `update_strategy_status`, `compare_experiments`.
- `agents/hermes/strategy_evaluation.py`: `evaluate_strategy_candidate`, `run_parameter_sensitivity`, `run_execution_sensitivity`, `rank_strategy_candidates`.
- `agents/hermes/strategy_experiment.py`: Reproducible experiment runner with Stage 1 cancellation, Stage 2 `dataset_identity`, Stage 3 `related_event_ids`, and robustness.
- `agents/hermes/strategy_discovery.py`: `STRATEGY_CATALOG` discovery with candidate explanations, ranking, and `ResearchMemoryStore` persistence.
