# MARCUS Phase 10 — Checkpoint & Recovery

## Checkpoint Format (`schema_version: 10.1.0`)
Each checkpoint (`build_checkpoint`) contains:
`schema_version`, `task_id`, `completed_steps`, `current_stage`, `completed_results`, `pending_work`, `metadata`, `checkpoint_at`, and `integrity_hash` (16-char SHA-256 prefix over canonical JSON).

## Validation & Recovery Procedure
1. `validate_checkpoint(cp, expected_task_id)` verifies schema version, task ID, required fields, and `integrity_hash`.
2. `PersistentTaskRegistry.discover_interrupted_tasks()` finds tasks in `QUEUED`, `RUNNING`, or `CHECKPOINTED` after restart.
3. `HermesSupervisor.recover_interrupted_tasks(execute=...)` marks tasks with missing or corrupted checkpoints as `FAILED` (`CORRUPT_CHECKPOINT` / `INTERRUPTED`) and resumes valid checkpointed tasks from their next pending stage without re-running completed agents.
4. Corrupted `supervisor_tasks_v10.json` files are quarantined (`*.corrupt.<timestamp>`) so the supervisor never crashes.
