# MARCUS Phase 9.2 — Research-to-Paper Pipeline Report

## Implementation
- `agents/hermes/research_reporter.py`: Generates 13-section Markdown and JSON research reports from actual execution results with explicit epistemic labels (`VERIFIED`, `MODEL-GENERATED`, `HYPOTHESIS`, `UNVERIFIED`, `INSUFFICIENT DATA`, `PROVIDER UNAVAILABLE`).
- `agents/hermes/research_pipeline.py`: `ResearchToPaperPipeline` coordinates:
  1. `prepare_paper_experiment(...)`: Runs `ResearchOrchestrator`, `StrategyExperiment`, `PortfolioRiskIntelligence`, saves 13-section report, and creates `PEXP-*` in `AWAITING_USER_APPROVAL`.
  2. `execute_approved_paper_experiment(..., explicit_yes=True)`: Enforces `permissions.yaml` invariants, requires `explicit_yes=True`, enforces duplicate execution protection (`DUPLICATE_BLOCKED`), and delegates to `paper_sim.submit_orders(...)` which verifies the matching SHA-256 `PASS` fingerprint in `trader/state/risk.json`.
  3. Records execution results in `ResearchMemoryStore`.
