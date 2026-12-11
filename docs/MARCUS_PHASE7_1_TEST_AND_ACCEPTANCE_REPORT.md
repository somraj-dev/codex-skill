# MARCUS PHASE 7.1 — TEST AND ACCEPTANCE REPORT

- **Execution Date:** `2026-12-10`
- **Status:** **`ACCEPTED`**
- **Installed Launcher:** `C:\Users\HP\AppData\Local\Programs\MARCUS\bin\marcus.cmd`

---

## 1. Live Windows Verification (Fresh PowerShell Process)

Executed from `C:\Users\HP` and `C:\Windows\Temp` with registry User+Machine `PATH` loaded:
- `(Get-Command marcus).Source`: `C:\Users\HP\AppData\Local\Programs\MARCUS\bin\marcus.cmd`
- `marcus --version`: `MARCUS v7.0.0` (exit `0`)
- `marcus market`: Returned verified `local_cache` table from repo `trader/prices.json` (exit `0`)
- `marcus` (no arguments from `C:\Windows\Temp`): Launched MARCUS ASCII terminal header, `RESEARCH MODE (PAPER_SIM_ONLY)`, `AGENT STATUS = 7/7 AVAILABLE`, `ACTIVE MODEL = LOCAL_DETERMINISTIC`, and saved/closed session cleanly (exit `0`).

---

## 2. Automated Test Suites

| Suite | Exact Command | Tests | Passed | Failed | Exit Code |
|---|---|---:|---:|---:|---:|
| Phase 7.1 Launcher Suite | `python -m unittest discover -s tests -p "test_marcus_phase7_1_launcher.py" -v` | 2 | 2 | 0 | 0 |
| Repo Integrity Suite | `python -m unittest discover -s tests -p "test_repo.py" -v` | 9 | 9 | 0 | 0 |
| NSE Scanner Suite | `python -m unittest discover -s trader-nse-scanner/tests -t trader-nse-scanner -v` | 32 | 32 | 0 | 0 |
| Full Main Suite | `python -m unittest discover -s tests` | 508 | 508 | 0 | 0 |
| **Combined Unique Total** | — | **540** | **540** | **0** | **0** |
