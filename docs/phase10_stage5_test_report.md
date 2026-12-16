# MARCUS Phase 10 — Stage 5 Test Report

## Observed Results
- `python -m unittest tests/test_marcus_phase10_stage5_pipeline.py -v`: **3/3 PASS** (0.320s)
- `python -m unittest tests/test_marcus_phase10_stage1_supervisor.py tests/test_marcus_phase10_stage2_market_data.py tests/test_marcus_phase10_stage3_events.py tests/test_marcus_phase10_stage4_strategy.py tests/test_marcus_phase10_e2e.py tests/test_marcus_phase6a_stage1.py -q`: **30/30 PASS** (11.112s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -q`: **12/12 PASS** (11.435s)
- `python -m unittest discover -s tests -p "test_marcus_phase9_2_*.py" -q`: **11/11 PASS** (8.561s)
- `python -m unittest discover -s tests -p "test_repo.py" -q`: **9/9 PASS** (0.216s)
- `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q`: **32/32 PASS** (0.020s)
