# MARCUS PHASE 8 — AGENT AND TOOL INVENTORY

## 1. Registered Agents (`agents/hermes/registry.py`)

`supervisor_agent`, `research_agent`, `strategy_agent`, `validation_agent`, `risk_agent`, `execution_monitoring_agent`, `performance_audit_agent` — all `AVAILABLE` locally without Hermes.
Commands: `/agents`, `/agents list`, `/agents info <name>`, `/agents run <name>`, `/agents status`, `/agents tasks`, `/agents activity`, `/agents capabilities`.

## 2. Unified Tool & MCP Registry (`agents/hermes/cli/tool_registry.py`)

- **Local Python Engines (`/tools`):** 17 entries in `registry.ENGINE_PATHS` covering the `trader-*` engines, `paper_sim`, `task_bus`, and `intelligence` (plus `trader-timemachine` and `trader-pelosi` via `.agents/skills/`).
- **External MCP Servers (`/mcp`):** `NONE_CONFIGURED` (truthfully reported; no credentials exposed).
- **External CLIs (`/models`, `/extensions`):** Probed truthfully via `integrations.probe_codex_status()` and `integrations.probe_hermes_status()`.
