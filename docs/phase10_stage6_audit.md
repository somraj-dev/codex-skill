# MARCUS Phase 10 — Stage 6 Initial Repository Audit

**Date:** 2026-12-16  
**Scope:** Operational Reliability, Independent Verification & Paper-Trading Readiness (Stage 6 ONLY)  
**Accepted Baseline:** Phase 10 Stages 0–5 (97/97 tests passing across Stage 1–5, Phase 9.1, Phase 9.2, Phase 6A Stage 1, Phase 10 E2E, `test_repo.py`, and `trader-nse-scanner/tests`).

---

## 1. Existing Capability & Evidence of Operation

| Subsystem | Existing Module(s) | Evidence of Operation | Stage 6 Gaps / Known Defects |
| :--- | :--- | :--- | :--- |
| **Core & Observability** | `agents/hermes/observability.py`, `agents/hermes/marcus.py` (`doctor`, `system`, `audit`) | `ObservabilityLogger` writes redacted JSONL logs to `trader/state/marcus_phase9_2_logs.jsonl`; `probe_all_health()` probes agents, NSE MCP, providers, memory, engines, Hermes, Codex, and LLM. | `probe_all_health()` uses coarse `OPERATIONAL`/`DEGRADED` status rather than `HEALTHY`/`DEGRADED`/`UNAVAILABLE`/`NOT_CONFIGURED`/`UNKNOWN`; does not check core storage/atomic-write/locking health, 34-skill registry integrity, or research pipeline persistence; no `marcus health` or `marcus diagnostics` CLI subcommands. |
| **Quantitative Engines (18)** | `agents/hermes/engine_registry.py` | Lists all 18 quantitative engines (`trader-*/*.py`) and checks file existence. | Lacks per-engine import/CLI verification status and last execution / error history in unified health output. |
| **Agents (9) & Skills (18 repo)** | `agents/hermes/research_orchestrator.py`, `.agents/skills/*/SKILL.md` | 9 specialist agents registered in `ResearchOrchestrator`; 18 repository skills on disk. | Health output does not distinguish installed, registered, authenticated, connected, and operational states for agents/skills; Hermes CLI is installed (`Hermes Agent v1.0.0`) but `UNAUTHENTICATED` (`connected: False`), whereas Codex CLI is `CONNECTED` (`codex-cli 0.174.0`). |
| **Stage 1 Task Lifecycle** | `agents/hermes/task_lifecycle.py`, `agents/hermes/hermes_supervisor.py` | `PersistentTaskRegistry` (`trader/state/supervisor_tasks_v10.json`), `build_checkpoint()`, `validate_checkpoint()`, atomic writes, cancellation, and recovery. | No independent Stage 1 verifier recomputing checkpoint/state invariants from persisted records. |
| **Stage 2 Market Data** | `agents/hermes/market_data.py`, `agents/hermes/market_data_validation.py`, `agents/hermes/nse_mcp_adapter.py` | Deterministic provider selection, OHLCV validation, freshness classification, `compute_dataset_identity()`. Yahoo Finance is `CONNECTED` (`DELAYED`); `nse_mcp` is `CONNECTED` in `internal_adapter` mode (`is_official_nse: False`); Alpaca/Zerodha/Angel are `NOT_CONFIGURED`. | No independent Stage 2 verifier recomputing dataset SHA-256 identities and checking provenance/freshness invariants. |
| **Stage 3 Monitoring & Alerts** | `agents/hermes/market_monitor.py`, `agents/hermes/event_detector.py`, `agents/hermes/alert_manager.py` | `MarketMonitor` persists `monitor_state.json`, uses `_eval_lock`, supports `start`/`stop`/`pause`/`resume`/`run_once`; `AlertManager` persists `market_events.json` and `market_alerts.json`. | **Documented Stage 3 limitation:** `MarketMonitor` lacks `monitor_instance_id`, `last_attempted_eval_at`, `eval_duration_ms`, `next_scheduled_eval_at`, `heartbeat_at`, and persistent execution history (`monitor_history.json` / `history()`), and does not explicitly distinguish configured vs active vs evaluated vs data-fetched. |
| **Stage 4 Strategy & Experiments** | `agents/hermes/strategy_registry.py`, `agents/hermes/strategy_experiment.py`, `agents/hermes/strategy_evaluation.py` | `StrategyRegistry` (`phase9_2_strategies.json`), `compute_config_identity()`, reproducible backtests and robustness evaluation. | No independent Stage 4 verifier checking strategy/experiment identities, metric availability, and robustness completeness. |
| **Stage 5 Research Pipeline** | `agents/hermes/research_pipeline.py` | `ResearchToBacktestPipeline` (`research_pipelines.json`) and deterministic `evaluate_research_risk()`. | No independent Stage 5 verifier validating pipeline lifecycle, dataset/experiment linkage, risk-review evidence, and research-only boundaries. |
| **Safety & Paper Trading** | `agents/hermes/permissions.yaml`, `trader-risk/check.py`, `agents/hermes/paper_sim.py` | `permissions.yaml` enforces `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`; `trader-risk/check.py` enforces SHA-256 order gate. | No dedicated `audit_safety_invariants()` or `assess_paper_readiness()` engine, nor immutable persisted readiness/verification reports. |

---

## 2. Proposed Minimal Stage 6 Changes

1. **Extend `agents/hermes/observability.py`:**
   - Add `assess_system_health(base_dir="trader", permissions_path="agents/hermes/permissions.yaml", live_probe=False, full=False)` returning structured `HEALTHY` / `DEGRADED` / `UNAVAILABLE` / `NOT_CONFIGURED` / `UNKNOWN` results across Core System, 18 Quantitative Engines, 9 Specialist Agents & 34 Skills, Market Data, and Research Pipeline (never reporting `UNKNOWN` as `HEALTHY`), with timestamps, evidence, and explanations.
2. **Extend `agents/hermes/market_monitor.py`:**
   - Add `monitor_instance_id`, `heartbeat_at`, `last_attempted_eval_at`, `eval_duration_ms`, `next_scheduled_eval_at`, and persistent `monitor_history.json` (`history()` method) with bounded atomic writes, plus explicit distinction between `configured`, `process_active`, `evaluation_executed`, `data_fetched`, and `evaluation_completed`.
3. **Create `agents/hermes/verification_readiness.py`:**
   - Independent Stage 1–5 verification (`verify_stage(stage, base_dir)` and `verify_all(base_dir)`), returning `PASS` / `WARN` / `FAIL` / `NOT_VERIFIABLE` with `check_id`, `component`, `evidence_inspected`, `expected_condition`, `observed_condition`, `timestamp`, and `explanation`. Independently recomputes hashes (checkpoints, dataset identities, config identities) and cross-module references without trusting self-reported flags or downgrading `FAIL` to `WARN`.
   - Safety invariant certification (`audit_safety_invariants(permissions_path, base_dir)`), verifying all 5 immutable flags in `permissions.yaml`, `trader-risk/check.py` presence/authority, paper-only boundaries, and absence of live-execution fallback.
   - Resilience & failure-injection report (`run_resilience_diagnostics(base_dir)`).
   - Paper-trading readiness assessment (`assess_paper_readiness(base_dir, permissions_path, live_probe=False)`), returning `READY_FOR_PAPER_SIMULATION` / `CONDITIONALLY_READY` / `NOT_READY` / `INSUFFICIENT_EVIDENCE` and persisting immutable timestamped reports under `trader/state/readiness_reports/` and `trader/state/verification_reports/`.
4. **Terminal Integration (`agents/hermes/marcus.py`, `agents/hermes/cli/phase9_2_handlers.py`, `agents/hermes/cli/phase7_handlers.py`, `agents/hermes/cli/command_registry.py`):**
   - Wire `marcus health [--full]`, `marcus diagnostics [--verify]`, `marcus monitor history`, `marcus verify [--stage 1..5|--all]`, `marcus resilience --report`, `marcus safety --audit`, `marcus readiness [--report]`, and matching `/health`, `/diagnostics`, `/monitor history`, `/verify`, `/resilience`, `/safety`, `/readiness` slash commands.
5. **Tests & Documentation:**
   - Create `tests/test_marcus_phase10_stage6_reliability.py` and run full regressions.
   - Produce all required Stage 6 documentation under `docs/`.
