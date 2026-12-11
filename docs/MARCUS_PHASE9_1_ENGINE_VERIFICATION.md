# MARCUS Phase 9.1 — Engine Verification (18/18 VERIFIED)

All 18 `trader-*` engines in `agents/hermes/engine_registry.py` passed CLI verification (`verify_cli=True`) in `test_marcus_phase9_1_engines.py`, and core quantitative/execution engines (`trader-data`, `trader-quant`, `trader-regime`, `trader-backtest`, `trader-portfolio`, `trader-journal`, `trader-risk`, `trader-budget`, `trader-exit`, `trader-broker`) are verified on real/offline datasets in `test_marcus_phase9_1_research_e2e.py`, `test_phase9_e2e.py`, and live `/research` runs.
