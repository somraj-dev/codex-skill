# MARCUS Phase 10 — Stage 6 Test Report

**Date:** 2026-12-16  
**Environment:** Windows PowerShell 5.1, Python 3.8+ stdlib-only, offline deterministic execution.

## Exact Test Commands & Results

| Suite | Command | Result |
| :--- | :--- | :--- |
| **Stage 6 Reliability & Verification** | `python -m unittest tests/test_marcus_phase10_stage6_reliability.py -v` | **18/18 OK** |
| **Phase 6A Stage 1 + Phase 10 E2E + Stages 1–5** | `python -m unittest tests/test_marcus_phase6a_stage1.py tests/test_marcus_phase10_e2e.py tests/test_marcus_phase10_stage1_supervisor.py tests/test_marcus_phase10_stage2_market_data.py tests/test_marcus_phase10_stage3_events.py tests/test_marcus_phase10_stage4_strategy.py tests/test_marcus_phase10_stage5_pipeline.py -v` | **33/33 OK** |
| **Phase 9 / 9.1 / 9.2 Suites** | `python -m unittest discover -s tests -p "test_marcus_phase9_*.py" -v` | **32/32 OK** |
| **Repository Compliance** | `python -m unittest discover -s tests -p "test_repo.py" -v` | **9/9 OK** |
| **NSE Scanner Suite** | `Push-Location trader-nse-scanner; python -m unittest discover -s tests -v; Pop-Location` | **32/32 OK** |

**Total:** **124/124 passed, 0 failed, 0 errors.**
