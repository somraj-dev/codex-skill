# MARCUS PHASE 6A — STAGE 2 TEST REPORT

- **Execution Date:** `2026-12-10`
- **Original Baseline:** `519` (`487` main + `32` NSE)
- **Stage 1 Tests:** `6` passed (`0.094s`, exit `0`)
- **Stage 2 New Tests:** `5` passed (`0.217s`, exit `0`)
- **Full Main Suite:** `498` passed (`100.969s`, exit `0`)
- **NSE Scanner Suite:** `32` passed (`0.021s`, exit `0`)
- **Combined Unique Total:** **530** — **530 passed**, `0` failures, `0` errors, `0` skipped, exit `0`.

| Suite | Exact Command | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Stage 2 Unit & Integration | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage2.py" -v` | 5 | 5 | 0 | 0 |
| Stage 1 Unit Suite | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage1.py" -v` | 6 | 6 | 0 | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 498 | 498 | 0 | 0 |

## Stage 2 Test Coverage (`tests/test_marcus_phase6a_stage2.py`)

1. `test_01_empty_registry_duplicates_invalid_ids_and_missing_handlers`: Empty registry, invalid IDs, duplicate rejection, missing handler -> `UNAVAILABLE`, missing dependency -> `UNAVAILABLE`.
2. `test_02_builtin_skills_permissions_and_untrusted_blocking`: 16 skills count, `statistical-arbitrage` `UNAVAILABLE`, missing permissions blocked, `live_trading=True` rejected, `UNTRUSTED_THIRD_PARTY` blocked.
3. `test_03_real_skill_execution_via_existing_engines`: Real execution of `portfolio-risk-analysis` and `monte-carlo-validation`.
4. `test_04_marcus_shell_skills_and_agents_handlers`: End-to-end `marcus.handle_shell_line` for `/skills list|search|info|run` and `/agents list|info|run`.
5. `test_05_hermes_independence_subprocess`: Isolated Python subprocess verifying zero `hermes_bridge` import.
