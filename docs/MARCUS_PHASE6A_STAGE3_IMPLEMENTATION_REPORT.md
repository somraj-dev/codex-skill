# MARCUS PHASE 6A — STAGE 3 IMPLEMENTATION REPORT

- **Stage:** Phase 6A, Stage 3 (Natural Language Query Engine & Agent Orchestration)
- **Status:** Implemented (`ACCEPTED WITH DOCUMENTED LIMITATIONS` target)

---

## 1. Changed-File Inventory

| File | Action | Responsibility |
|---|---|---|
| `agents/hermes/cli/intent_classifier.py` | Created | Structured intent classification (Categories A–G), confidence scoring, entity/parameter extraction, follow-up pronoun resolution |
| `agents/hermes/cli/agent_orchestrator.py` | Created | Real-time agent discovery (`registry.py`), workflow agent selection, backend execution (`phase4_*`, `trader-quant`, `trader-data`, `intelligence`), truthful external model probe |
| `agents/hermes/cli/query_router.py` | Created | Central query router reusing Stage 1 `CommandRegistry` & Stage 2 `SkillRegistry`, Plan Mode vs Execution Mode, permission & availability checks |
| `agents/hermes/cli/session_manager.py` | Created | Conversation context memory (`last_symbols`, `last_strategy`, `last_intent`), explicit context reset, `list_sessions`, `summarize_session`, `compact_session`, `export_session` |
| `agents/hermes/cli/stage3_handlers.py` | Created | Shell handlers for `/ask`, `/plan`, `/doctor`, `/permissions`, `/config`, `/paper`, `/orders`, `/positions`, `/fills`, `/ledger`, `/reconcile`, `/new`, `/sessions`, `/resume`, `/summarize`, `/compact`, `/export` |
| `agents/hermes/cli/command_registry.py` | Modified | Marked Stage 3 commands `AVAILABLE` with `stage3_handlers` references |
| `agents/hermes/marcus.py` | Modified | Wired Stage 3 slash commands, `/clear` context reset, and `query_router` NL fallback while preserving Phase 1 `nl_router` intents |
| `tests/test_marcus_phase6a_stage3.py` | Created | 5 dedicated Stage 3 tests covering intent, routing, orchestration, context, safety, and Hermes independence |

## 2. Preserved Modules

`paper_sim.py`, `runtime.py`, `phase3_loop.py`, `phase4_*.py`, `permissions.yaml`, and all 18 root-level `trader-*` engines were not modified.
