# MARCUS PHASE 7 — AI-NATIVE INTERACTIVE TERMINAL ARCHITECTURE

- **Date:** 2026-12-10
- **Baseline:** Phase 6A Stages 1–3 (`535` unique passing tests)

---

## 1. Repository Reconnaissance & Reusable Components

### Existing Components Reused (No Duplication)
- `agents/hermes/cli/`: `command_registry.py` (70+ `CommandSpec`s), `parser.py`, `rendering.py`, `help_system.py`, `completion.py`, `intent_classifier.py`, `query_router.py`, `agent_orchestrator.py`, `session_manager.py`, `stage2_handlers.py`, `stage3_handlers.py`.
- `agents/hermes/skills/`: `registry.py` (`SkillRegistry`, trust & permission gates), `builtins.py` (16 trading skills).
- `agents/hermes/`: `marcus.py`, `session.py`, `nl_router.py`, `registry.py`, `runtime.py`, `phase3_loop.py`, `phase4_*.py`, `paper_sim.py`, `intelligence.py`, `integrations.py`, `bus.py`.
- **18 Root-Level Engines:** `trader-data`, `trader-scanner`, `trader-nse-scanner`, `trader-news`, `trader-quant`, `trader-regime`, `trader-entry`, `trader-exit`, `trader-timemachine`, `trader-backtest`, `trader-budget`, `trader-risk`, `trader-broker`, `trader-alerts`, `trader-analyst`, `trader-pelosi`, `trader-portfolio`, `trader-journal`.

### Untouched / Immutable Components
- `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`).
- All 18 root-level `trader-*` engines, `paper_sim.py`, `runtime.py`, `phase3_loop.py`, Phase 4 modules, and Phase 5 acceptance records.

---

## 2. Phase 7 Additions

1. **`agents/hermes/cli/interactive_shell.py`:**
   - Dedicated Bloomberg/Codex-inspired interactive terminal header (MARCUS version, mode, verified market/data status, agent readiness, truthful active model, active session ID, actual simulated Paper P&L).
   - Theme & appearance settings (`/theme`, `/settings`), persistent history, optional `readline` tab-completion, graceful `Ctrl+C` interruption, and `marcus ❯` prompt.
   - Unified dispatch through `cli/parser.py`, `cli/command_registry.py`, `cli/query_router.py`, and `nl_router.py`.
2. **`agents/hermes/cli/phase7_handlers.py`:**
   - Wires remaining real backends (`/theme`, `/version`, `/settings`, `/approvals`, `/market`, `/quote`, `/chart`, `/scanner`, `/watchlist`, `/news`, `/events`, `/sector`, `/volatility`, `/correlation`, `/breadth`, `/montecarlo`, `/allocation`, `/drawdown`, `/attribution`, `/factor`, `/cancel`, `/exposure`, `/tools`, `/mcp`, `/plugins`, `/extensions`, `/hooks`, `/models`, `/model`, `/logs`, `/debug`, `/test`, `/cost`, `/diff`, `/init`).
   - Explicitly reports `UNAVAILABLE` / `NOT IMPLEMENTED` for `/liquidity`, `/alpha`, and unconfigured external models (`/think`).
3. **`agents/hermes/marcus.py`:**
   - Launching `marcus.py` with no subcommand launches the interactive terminal (`shell`), while all existing subcommands (`marcus.py report`, `marcus.py shell`, etc.) remain 100% backward compatible.

---

## 3. Dependency & Compatibility Risks

- **Zero External Dependencies:** Python 3.8+ standard library only (`readline` imported opportunistically with clean fallback on Windows).
- **Windows 11 Compatibility:** ANSI via `ctypes.windll.kernel32`, `cli/parser.py` preserves Windows backslashes, ASCII-safe fallback when terminal encoding lacks Unicode glyphs.
