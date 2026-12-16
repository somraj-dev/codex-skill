# MARCUS Phase 10 — Stage 6 Independent Verification Framework

**Module:** `agents/hermes/verification_readiness.py` (`verify_stage`, `verify_all`)  
**CLI:** `marcus verify [--stage 1..5 | --all]`  
**Slash Commands:** `/verify [--stage 1..5 | --all]`

## 1. Verification Principles

- Verification inspects persisted Stage 1–5 artifacts independently rather than trusting self-reported flags.
- Statuses: `PASS`, `WARN`, `FAIL`, `NOT_VERIFIABLE`. A `FAIL` is never downgraded to `WARN`.
- Every check returns: `check_id`, `component`, `status`, `evidence_inspected`, `expected_condition`, `observed_condition`, `timestamp`, `explanation`.
- Full verification reports (`verify_all(persist=True)`) are persisted as immutable JSON files under `trader/state/verification_reports/`.

## 2. Stage Checks

1. **Stage 1 (`verify_stage_1`)**: Validates `supervisor_tasks_v10.json` schema, valid lifecycle states, cancellation-completion consistency (`cancel_requested` never `COMPLETED`), idempotency key uniqueness, and independently runs `validate_checkpoint()` on every checkpoint.
2. **Stage 2 (`verify_stage_2`)**: Recomputes `compute_dataset_identity()` to verify SHA-256 determinism and tamper sensitivity, and checks `ProviderRegistry` provenance (Yahoo Finance never marked `LIVE`; internal NSE adapter never marked `is_official_nse=True`).
3. **Stage 3 (`verify_stage_3`)**: Validates `market_events.json`, `market_alerts.json`, `monitor_state.json`, and `monitor_history.json` integrity and monitor execution evidence.
4. **Stage 4 (`verify_stage_4`)**: Verifies `compute_config_identity()` determinism and checks `strategy_experiments.json` completed experiments retain `dataset_identity`.
5. **Stage 5 (`verify_stage_5`)**: Validates `research_pipelines.json` decisions (`RESEARCH_APPROVED`, `RESEARCH_CONDITIONAL`, `RESEARCH_REJECTED`, `INSUFFICIENT_EVIDENCE`) and enforces research-only execution boundaries (`order_submitted` / `live_order_submitted` must be falsy).
