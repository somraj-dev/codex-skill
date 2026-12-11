# MARCUS Phase 10 — Research Supervisor

`HermesSupervisor` (`agents/hermes/hermes_supervisor.py`) and `ResearchOrchestrator` (`agents/hermes/research_orchestrator.py`) manage persistent task lifecycles (`CREATED -> PLANNING -> RUNNING -> VALIDATING -> SYNTHESIZING -> COMPLETED | PARTIALLY_COMPLETED | FAILED | CANCELLED`) with bounded per-agent retries (`_run_with_retries`), task cancellation (`cancel_task`), checkpointed recovery (`resume_task_id`), contradiction detection, and research memory persistence.
