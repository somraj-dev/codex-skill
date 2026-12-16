# MARCUS Phase 10 — Stage 6 Unified System Health & Diagnostics

**Module:** `agents/hermes/observability.py` (`assess_system_health`)  
**CLI:** `marcus health [--full]`, `marcus diagnostics [--verify]`  
**Slash Commands:** `/health [--full]`, `/diagnostics [--verify]`

## 1. Health Status Vocabulary

- `HEALTHY`: Subsystem verified operational with complete evidence.
- `DEGRADED`: Subsystem partially operational (e.g., optional Hermes CLI `UNAUTHENTICATED`, unconfigured optional market-data providers, or delayed-only feeds).
- `UNAVAILABLE`: Core dependency, module, or permissions configuration unavailable.
- `NOT_CONFIGURED`: Optional external provider/connector not configured.
- `UNKNOWN`: Status could not be determined. **Never reported as `HEALTHY`.**

## 2. Subsystems Assessed

1. **Core System (`core_system`)**: Python runtime version, 12 core Stage 1–5/observability module imports, `agents/hermes/permissions.yaml` presence, and atomic write + `fsync` probe in `trader/state/`.
2. **Quantitative Engines (`quantitative_engines`)**: All 18 registered engines in `engine_registry.py` (`--full` additionally runs CLI `--help` verification).
3. **Agents & Skills (`agents_and_skills`)**: Distinguishes registered (9 specialist agents in `ResearchOrchestrator`), valid on disk (18 repository skills in `.agents/skills/*/SKILL.md`), installed/authenticated/connected states for Codex CLI (`CONNECTED`) vs Hermes CLI (`UNAUTHENTICATED`).
4. **Market Data (`market_data`)**: `ProviderRegistry` and `NSEMCPAdapter` health, explicitly separating `CONNECTED`/`DELAYED` providers (`yahoo_finance`, `nse_mcp` internal adapter with `is_official_nse=False`) from `NOT_CONFIGURED` providers (`alpaca_data`, `zerodha_kite`, `angel_smartapi`).
5. **Research Pipeline (`research_pipeline`)**: Validates `ResearchMemoryStore`, `supervisor_tasks_v10.json`, `research_pipelines.json`, and `strategy_experiments.json` readability and counts.
