# MARCUS REGRESSION RESULTS

- **Total Unique Tests:** **519** (`487` main + `32` NSE scanner)
- **Failures / Errors / Skipped:** `0` / `0` / `0`
- **Comparison vs. Previous 516-Test Baseline:** `+3` new tests in `tests/test_marcus_remediation.py` covering `SYS-DEF-01`, `SYS-DEF-02`, and `SYS-DEF-03`/E2E.

| Suite | Command | Tests | Duration | Result | Exit Code |
|---|---|---:|---:|---|---:|
| Remediation | `python -m unittest discover -s tests -p "test_marcus_remediation.py" -v` | 3 | 0.114s | `OK` | 0 |
| NSE Scanner | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 0.009s | `OK` | 0 |
| Main Suite | `python -m unittest discover -s tests` | 487 | 58.938s | `OK` | 0 |
| **Combined Unique Total** | — | **519** | — | **`OK`** | **0** |
