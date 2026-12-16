# MARCUS Phase 10 — Stage 1 Test Report

## Stage 1 & Regression Test Results (Observed)

| Suite | Command | Result | Notes |
| --- | --- | --- | --- |
| **Phase 10 Stage 1 Supervisor Suite** | `python -m unittest tests/test_marcus_phase10_stage1_supervisor.py -v` | **6/6 PASS** (18.062s) | Lifecycle transitions, corruption/checkpoint tampering, retry backoff & permanent error non-retry, restart cancellation, checkpoint recovery, 9-agent partial results, CLI, security & secret redaction. |
| **Repository & Python 3.8+ Compatibility** | `python -m unittest discover -s tests -p "test_repo.py" -q` | **9/9 PASS** (0.187s) | Clean. |
| **Phase 6A Stage 1 & Phase 10 E2E** | `python -m unittest tests/test_marcus_phase6a_stage1.py tests/test_marcus_phase10_e2e.py -q` | **11/11 PASS** (0.294s) | Clean. |
| **Phase 9.2 Suites** | `python -m unittest discover -s tests -p "test_marcus_phase9_2_*.py" -q` | **11/11 PASS** (16.608s) | Clean. |
| **NSE Scanner Suite** | `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q` | **32/32 PASS** (0.019s) | Clean. |
| **Phase 9.1 Suites** | `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -q` | **11/12 PASS, 1 FAIL** (29.712s) | `test_hermes_binary_and_truthful_auth_probe` failed because local `hermes.exe` returned `state == 'FAILED'` (Hermes LLM auth/runtime not configured; Codex CLI remains connected). |
| **CLI Smoke Test** | `python agents/hermes/marcus.py supervisor status` & `recover` | **EXIT 0** | Truthful status & recovery output. |
