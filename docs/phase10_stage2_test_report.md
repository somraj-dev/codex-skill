# MARCUS Phase 10 — Stage 2 Test Report

## Observed Results
- `python -m unittest tests/test_marcus_phase10_stage2_market_data.py -v`: **5/5 PASS**
- `python -m unittest tests/test_marcus_phase10_stage1_supervisor.py tests/test_marcus_phase10_e2e.py tests/test_marcus_phase6a_stage1.py -q`: **17/17 PASS** (3.487s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -q`: **12/12 PASS** (4.387s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_2_*.py" -q`: **11/11 PASS** (1.692s)
- `python -m unittest discover -s tests -p "test_repo.py" -q`: **9/9 PASS** (0.088s)
- `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q`: **32/32 PASS** (0.009s)
