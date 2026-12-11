# MARCUS Phase 9 — Hermes & LLM Integration Report

## Hermes CLI Installation Audit (`C:\Users\HP\AppData\Local\hermes`)

- **Binary:** `C:\Users\HP\AppData\Local\hermes\bin\hermes.exe` (`Hermes Agent v1.0.0 (2026.9.24)`)
- **Environment:** Python 3.14.9, SQLite 3.53.1 (`state.db`, `cron/executions.db`, `projects.db`, `kanban.db`), `SOUL.md`, `memories/`, `skills/` all present and healthy.
- **Auth / LLM Provider Status:**
  - `C:\Users\HP\AppData\Local\hermes\.env` contains no `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `NOUS_API_KEY`.
  - `Nous Portal` is not logged in; `hermes doctor` / `hermes chat` on Nous free tier triggers a browser verification challenge (`https://portal.nousresearch.com/challenge?code=...`), which MARCUS never bypasses.
  - `integrations.probe_hermes_status()` truthfully reports `installed=True`, `auth_configured=False`, `connected=False` without triggering browser challenges.
- **How to Enable Hermes Direct LLM:**
  - Run `hermes setup`, or add `OPENROUTER_API_KEY` / `OPENAI_API_KEY` to `C:\Users\HP\AppData\Local\hermes\.env`, or run `hermes auth add openai-codex --type oauth`.

## Verified Active LLM & Agent Handoff

- **Codex CLI (`codex-cli 0.174.0`):** Authenticated (`codex login status` -> `Logged in using ChatGPT`).
- **Live Inference Verified:** `codex exec --skip-git-repo-check -s read-only -` succeeded with `model: gpt-6-luna`, `provider: openai`.
- **Hermes-to-Codex Handoff Verified:** `HermesSupervisor.delegate_to_codex(...)` executed live and logged auditable handoffs in `trader/state/handoffs.jsonl`.
- **Hermes Supervisor (`agents/hermes/hermes_supervisor.py`):** Operational with synchronous and asynchronous task execution over `bus.py`, research memory persistence (`trader/state/research_memory.json`), and `permissions.yaml` enforcement.
