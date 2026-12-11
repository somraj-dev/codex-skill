# MARCUS PHASE 6A — STAGE 2 SKILL VERIFICATION

- **Inspected Modules:** `agents/hermes/skills/registry.py`, `agents/hermes/skills/builtins.py`, `agents/hermes/cli/stage2_handlers.py`
- **Verdict:** **PASS**

| Check | Expected | Observed |
|---|---|---|
| Identifier validation (`SkillSpec`) | Rejects uppercase/underscore (`BAD_SKILL_ID`) | `ValueError` raised |
| Duplicate `skill_id` | Rejected safely | `ValueError` raised |
| Missing handler / dependency | `effective_availability` -> `UNAVAILABLE` | `UNAVAILABLE`, `run()` returns `ok=False` |
| `INFORMATIONAL` skill execution | Blocked from executing | `run()` returns `status="INFORMATIONAL"`, `ok=False` |
| `UNTRUSTED_THIRD_PARTY` blocking | Blocked from executing | `run()` returns `status="UNTRUSTED"`, `ok=False` |
| Permission / invariant bypass attempt | Blocked (`live_trading=True`, missing perm) | `run()` returns `status="PERMISSION_DENIED"`, `ok=False` |
| `statistical-arbitrage` status | `UNAVAILABLE` | `UNAVAILABLE` |
| 15 `EXECUTABLE` built-in skills | Invoke real Phase 1–5 engines | Verified via adversarial script + `test_03` (`ok=True`) |
| `/skills [list\|search\|info\|run]` | Accurate tables, error messages on missing/bad args | Verified via `marcus.handle_shell_line` |
