# MARCUS Phase 10 — Task Lifecycle

## Lifecycle State Diagram
```text
CREATED -> QUEUED -> RUNNING <-> CHECKPOINTED -> COMPLETED
                       |              |
                       +--------------+-> PARTIALLY_COMPLETED / FAILED / CANCELLED
```

## Task Model (`agents/hermes/task_lifecycle.py`)
Every task record (`supervisor_tasks_v10.json`, schema `10.1.0`) stores:
`task_id`, `trace_id`, `task_type`, `operation`, `status`, `created_at`, `started_at`, `updated_at`, `completed_at`, `parent_task_id`, `child_task_ids`, `assigned_agents`, `current_step`, `retry_count`, `max_retries`, `retry_history`, `timeout_seconds`, `cancel_requested`, `checkpoint`, `error_class`, `failure_reason`, `result_ref`, `idempotency_key`, `metadata`, and `history`.

## Retry Policy & Cancellation
- **RetryPolicy:** Exponential backoff (`base_delay_s * 2**(attempt-1)`) capped at `max_delay_s`, bounded by `max_retries`. Permanent validation errors (`ValueError`, `TypeError`, `PermissionError`, `KeyError`) are classified as `VALIDATION_ERROR` (`retryable=False`) and never retried.
- **Cooperative Cancellation:** `request_cancel` sets `cancel_requested=True` on disk (surviving restarts). Queued/checkpointed tasks transition immediately to `CANCELLED`; running tasks are cancelled at stage boundaries and never marked `COMPLETED`.
