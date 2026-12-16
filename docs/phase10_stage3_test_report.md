# MARCUS Phase 10 — Stage 3 Test Report

## Observed Results
- `python -m unittest tests/test_marcus_phase10_stage3_events.py -v`: **4/4 PASS** (0.105s)
- `python -m unittest tests/test_marcus_phase10_stage1_supervisor.py tests/test_marcus_phase10_stage2_market_data.py tests/test_marcus_phase10_e2e.py tests/test_marcus_phase6a_stage1.py -q`: **22/22 PASS** (5.731s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -q`: **12/12 PASS** (4.566s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_2_*.py" -q`: **11/11 PASS** (1.717s)
- `python -m unittest discover -s tests -p "test_repo.py" -q`: **9/9 PASS** (0.190s)
- `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q`: **32/32 PASS** (0.011s)
