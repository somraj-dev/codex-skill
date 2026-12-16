# MARCUS Phase 10 — Research Pipeline Lifecycle

## States
`RESEARCH_REQUESTED -> RESEARCHING -> CANDIDATES_GENERATED -> CANDIDATES_VALIDATED -> DATA_VALIDATED -> BACKTESTING -> ROBUSTNESS_TESTING -> RISK_REVIEW -> COMPLETED | REJECTED | FAILED | CANCELLED`

Persisted atomically in `trader/state/research_pipelines.json` with `FileLock`, `idempotency_key` deduplication, corrupt-file quarantine, and cooperative cancellation.
