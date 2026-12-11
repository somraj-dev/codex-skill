# MARCUS PHASE 6A — STAGE 2 FINAL ACCEPTANCE MATRIX

| Suite / Audit Area | Exact Command / Check | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Adversarial Audit Script | Inline read-only Python audit (`STAGE2_ADVERSARIAL_AUDIT_OK`) | — | PASS | 0 | 0 |
| Stage 1 Suite | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage1.py" -v` | 6 | 6 | 0 | 0 |
| Stage 2 Suite | `python -m unittest discover -s tests -p "test_marcus_phase6a_stage2.py" -v` | 5 | 5 | 0 | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 498 | 498 | 0 | 0 |
| **Combined Unique Total** | — | **530** | **530** | **0** | **0** |

**Final Verdict:** **`ACCEPTED WITH DOCUMENTED LIMITATIONS`**
