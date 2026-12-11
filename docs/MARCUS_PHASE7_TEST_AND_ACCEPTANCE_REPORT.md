# MARCUS PHASE 7 — TEST AND ACCEPTANCE REPORT

- **Execution Date:** `2026-12-10`
- **Previous Baseline:** `535` (`503` main + `32` NSE)
- **Phase 7 New Tests:** `3` passed (`49.678s`, exit `0`)
- **Full Main Suite:** `506` passed (`0` failed, `0` errors, `0` skipped, exit `0`)
- **NSE Scanner Suite:** `32` passed (`0.018s`, exit `0`)
- **Combined Unique Total:** **538** — **538 passed**, `0` failures, `0` errors, `0` skipped, exit `0`.

| Suite | Exact Command | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Phase 7 Terminal Suite | `python -m unittest discover -s tests -p "test_marcus_phase7_terminal.py" -v` | 3 | 3 | 0 | 0 |
| Shell Regression Suite | `python -m unittest discover -s tests -p "test_marcus_shell.py" -v` | 8 | 8 | 0 | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 506 | 506 | 0 | 0 |

## Safety Invariants Verified (`agents/hermes/permissions.yaml`)

- `live_trading: false`
- `autonomous_order_execution: false`
- `modify_risk_limits: false`
- `require_explicit_user_yes: true`
- `require_sha256_risk_pass: true`
