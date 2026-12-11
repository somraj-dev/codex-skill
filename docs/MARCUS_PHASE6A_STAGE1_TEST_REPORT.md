# MARCUS PHASE 6A — STAGE 1 TEST REPORT

- **Execution Date:** `2026-12-10`
- **New Stage 1 Tests:** **6 passed**, 0 failed (`0.110s`, exit `0`)
- **NSE Scanner Suite:** **32 passed**, 0 failed (`0.024s`, exit `0`)
- **Main Test Suite (`tests`):** **493 run** (`487` original + `6` Stage 1) — **492 passed**, **1 failed** (`85.234s`, exit `1`)
- **Combined Unique Tests:** **525** (`519` original + `6` Stage 1) — **524 passed**, **1 failed**

---

## 1. Stage 1 Unit Suite (`tests/test_marcus_phase6a_stage1.py`)

Command: `python -m unittest discover -s tests -p "test_marcus_phase6a_stage1.py" -v`

| Test | Verified Behavior | Result |
|---|---|---|
| `test_01_registry_specs_aliases_and_duplicates` | Canonical & alias resolution, `UNAVAILABLE`/`EXTERNAL` flags, duplicate/invalid rejection | PASS |
| `test_02_nested_commands_and_permissions` | Nested `/skills run ...` resolution, `check_permissions` allow/block | PASS |
| `test_03_parser_slash_direct_nl_and_errors` | Empty, slash, quoted args, Windows backslashes, direct CLI, NL, unknown slash, parse error | PASS |
| `test_04_help_system_derives_from_registry` | General help, command help, category help, commands table, missing topic | PASS |
| `test_05_autocomplete_and_unknown_suggestions` | Prefix, nested subcommand, symbol/strategy/skill/agent completion, fuzzy suggestions | PASS |
| `test_06_rendering_and_hermes_independence` | ANSI palette, table/KV/progress/message rendering, isolated subprocess `hermes_bridge` check | PASS |

---

## 2. Full Regression Suite Note

The sole failure in `python -m unittest discover -s tests` is:
- `FAIL: test_root_structure_is_codex_native (test_repo.Repo.test_root_structure_is_codex_native)` (`tests/test_repo.py:98`):
  - **Cause:** The pre-existing `MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` directory at repository root (created during the Phase 5 acceptance audit, which must not be modified or deleted).
  - **Stage 1 Impact:** None. All `486/487` other original main tests, `32/32` NSE scanner tests, and `6/6` Stage 1 tests passed.
