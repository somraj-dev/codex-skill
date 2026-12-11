# MARCUS — RUNTIME VERIFICATION EVIDENCE

## 1. Test Suites Executed (2026-12-10)
- **Full Main Suite (`python -m unittest discover -s tests`):** `Ran 484 tests in 58.462s` -> `OK`, exit code `0` (0 failed, 0 errors, 0 skipped).
- **NSE Scanner Suite (`python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v`):** `Ran 32 tests in 0.009s` -> `OK`, exit code `0`.
- **Combined Unique Count:** **516 passed** (`484 + 32`, non-overlapping directories).

## 2. Live CLI & Runtime Probes Executed
- **`python agents/hermes/runner.py validate-policy --json`:** Exit code `0`, `safe: true`, all 5 safety flags verified.
- **`python agents/hermes/marcus.py system --json`:** Exit code `0`:
  - `codex`: `CONNECTED` (`codex-cli 0.174.0`)
  - `hermes`: `AVAILABLE` (`installed: true`, `configured: true`, `connected: false`, `doctor` timed out after 5s)
  - All 7 logical agents (`supervisor_agent` through `performance_audit_agent`): `AVAILABLE`, `policy_safe: true`.
- **Phase 4 Cross-Component & CLI Subprocess Checks:** Verified `4.1 -> 4.2`, `4.2 -> 4.3`, `4.1+4.2+4.3 -> 4.4`, and direct subprocess `--json` execution of `block-bootstrap`, `portfolio-research`, `regime-report`, and `portfolio-risk`.
