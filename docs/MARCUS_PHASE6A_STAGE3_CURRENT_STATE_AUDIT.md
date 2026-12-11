# MARCUS PHASE 6A — STAGE 3 CURRENT STATE AUDIT

- **Date:** 2026-12-10
- **Baseline:** 530 unique passing tests (498 main + 32 NSE scanner)

---

## 1. Existing Capabilities Reused

- **Stage 1 (`cli/`):** `CommandRegistry` (`build_default_registry`), `parse_input`, `CompletionEngine`, `format_help`, `Palette`, `render_table`, `render_kv_block`.
- **Stage 2 (`skills/` & `cli/stage2_handlers.py`):** `SkillRegistry`, 16 built-in skills (`15` `EXECUTABLE`, `1` `statistical-arbitrage` `UNAVAILABLE`), `handle_skills`, `handle_agents`.
- **Phase 1–5 Infrastructure:**
  - `nl_router.py`: `analyze_intent()`, `execute_intent()` (enforces `permissions.yaml` blocks on live trade, risk modification, GUI charts).
  - `session.py`: `new_session`, `load_or_create_session`, `save_session`, `probe_system_health`.
  - `registry.py`: `AGENT_DEFINITIONS`, `list_agents`, `get_agent_descriptor`, `build_agent_result`.
  - `runtime.py`: `execute_objective_workflow`, `resume_objective_workflow`.
  - `phase3_loop.py`: `run_autonomous_research`.
  - `phase4_cli.py`, `phase4_regime.py`, `phase4_risk.py`, `phase4_portfolio_research.py`, `phase4_bootstrap.py`.
  - `paper_sim.py`: `submit_orders`, `step_positions`, `cancel_working_order`, `paper_sim_portfolio.json`, `paper_sim_ledger.json`.
  - `integrations.py`: `probe_integrations()` (truthful external Codex/Hermes status).

## 2. Gaps Addressed in Stage 3

1. Structured multi-category intent classification across Market Intelligence, Quantitative Research, Portfolio Intelligence, Risk Intelligence, Paper Trading, System Operations, and General/Clarification/Unsupported.
2. Entity and parameter extraction (symbols, exchanges, timeframes, strategy names, risk/analysis types) without guessing missing values.
3. Central `cli/query_router.py` reusing `CommandRegistry` and `SkillRegistry` (no parallel registries).
4. `cli/agent_orchestrator.py` coordinating real available agents and multi-agent workflows.
5. Conversational context & follow-up reference resolution (`"it"`, `"both"`, `"volatility"`, etc.) plus Plan vs Execution mode and session management commands.
