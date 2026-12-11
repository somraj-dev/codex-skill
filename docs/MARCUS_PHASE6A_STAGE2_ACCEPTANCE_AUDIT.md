# MARCUS PHASE 6A — STAGE 2 INDEPENDENT ACCEPTANCE AUDIT

- **Audit Mode:** STRICT READ-ONLY
- **Target:** MARCUS Phase 6A Stage 2 (`skills/registry.py`, `skills/builtins.py`, `cli/stage2_handlers.py`, `cli/command_registry.py`, `marcus.py`)
- **Final Verdict:** **`ACCEPTED WITH DOCUMENTED LIMITATIONS`**

---

## 1. Executive Summary

Independent read-only inspection, adversarial execution, Hermes-isolation subprocess verification, and full 530-test regression execution confirm that Stage 2 satisfies its architecture, capability, and safety requirements:
- `skills/registry.py` enforces slug validation (`^[a-z0-9][a-z0-9\-]{1,63}$`), rejects duplicates and non-`SkillSpec` objects, blocks `UNTRUSTED_THIRD_PARTY`, `INFORMATIONAL`, `EXTERNAL`, and `UNAVAILABLE` skills from executing, and enforces `permissions.yaml` (including all 5 safety invariants).
- `skills/builtins.py` registers 16 skills: `15` `EXECUTABLE` skills wired directly to existing Phase 1–5 engines and `1` `statistical-arbitrage` skill honestly marked `UNAVAILABLE`.
- `/skills` and `/agents` handlers in `cli/stage2_handlers.py` and `marcus.py` operate cleanly and preserve `/agents activity`, `/agents capabilities`, and `/agents status`.
- **530 unique tests** (`498` main + `32` NSE scanner) passed with `0` failures, `0` errors, `0` skipped, exit code `0`.

## 2. Documented Non-Blocking Limitations

1. `/agents run <agent_id>` returns `REQUIRES_OBJECTIVE` (directing users to `objective run --objective "..."`) rather than executing a standalone single-agent task directly.
2. `/skills` is wired in `marcus.py::handle_shell_line` (interactive shell); direct `argparse` subcommand `marcus skills` is deferred to Stage 3.
3. `statistical-arbitrage` is explicitly `UNAVAILABLE` (`handler=None`).
