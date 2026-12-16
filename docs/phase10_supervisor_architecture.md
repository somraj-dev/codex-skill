# MARCUS Phase 10 — Supervisor Architecture

## Overview
`HermesSupervisor` (`agents/hermes/hermes_supervisor.py`) is the single unified supervisor coordinating `PersistentTaskRegistry` (`agents/hermes/task_lifecycle.py`), `ResearchOrchestrator` (`agents/hermes/research_orchestrator.py`), the 9 specialist agents, and `ResearchMemoryStore` (`agents/hermes/research_memory.py`).

## Components Reused
- `bus.FileLock` for cross-process locking.
- `memory.sanitize_no_secrets` and `memory.redact_secrets` for secret-free persistence.
- `research_orchestrator.SPECIALIST_AGENTS` (all 9 specialist research agents).
- `marcus.py` CLI subparsers and `cli/phase9_2_handlers.py` slash-command routing.
