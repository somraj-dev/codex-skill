# MARCUS PHASE 6A — STAGE 1 FINAL TEST REPORT

- **Execution Date:** `2026-12-10`
- **Resolution Applied (Option A, Approved):** Relocated `MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` to `docs/MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` (all 8 Phase 5 audit files preserved verbatim; `tests/test_repo.py` untouched).

| Suite | Exact Command | Tests | Passed | Failed | Errors | Skipped | Duration | Exit Code |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Repo Structure Suite | `python -m unittest discover -s tests -p "test_repo.py" -v` | 9 | 9 | 0 | 0 | 0 | 0.184s | 0 |
| Stage 1 Unit Suite (incl. Hermes isolation) | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage1.py" -v` | 6 | 6 | 0 | 0 | 0 | 0.096s | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 | 0 | 0.021s | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 493 | 493 | 0 | 0 | 0 | 86.331s | 0 |
| **Combined Unique Total** | — | **525** | **525** | **0** | **0** | **0** | — | **0** |

- **Original Baseline Preserved:** All `519` original tests (`487` main + `32` NSE) passed.
- **New Stage 1 Tests:** `6` passed (`0` failed).
- **Changed-File Inventory:**
  - Created: `agents/hermes/cli/{__init__,rendering,command_registry,parser,help_system,completion}.py`, `tests/test_marcus_phase6a_stage1.py`, `docs/MARCUS_PHASE6A_*.md`.
  - Relocated (verbatim): `docs/MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` (8 files).
  - Untouched: `paper_sim.py`, `runtime.py`, `phase3_loop.py`, Phase 4 modules, all 18 `trader-*` engines, `permissions.yaml`, `tests/test_repo.py`.
