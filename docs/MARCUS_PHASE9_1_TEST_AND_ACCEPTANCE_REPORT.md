# MARCUS Phase 9.1 — Test and Acceptance Report

## Test Results

- `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -v`: **12/12 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_marcus_phase6a_stage2.py" -v`: **5/5 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_marcus_phase9_operational.py" -q`: **9/9 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_marcus_phase7_terminal.py" -q`: **3/3 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_marcus_phase8_e2e.py" -q`: **4/4 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_repo.py" -q`: **9/9 PASS** (exit 0)
- `python -m unittest discover -s tests -p "test_phase9_e2e.py" -q`: **4/4 PASS** (exit 0)
- `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q`: **32/32 PASS** (exit 0)

## Live Evidence & Remaining Blockers

- **Live Yahoo Finance:** Verified NSE quotes & 126-bar OHLCV + live `/research` + live `statistical-arbitrage`.
- **Live Codex Handoff:** Verified `gpt-6-luna` via `HermesSupervisor.delegate_to_codex`.
- **Remaining Blockers:**
  1. Direct Hermes CLI LLM auth (`hermes setup` / API key in `~/AppData/Local/hermes/.env`).
  2. Broker real-time market data credentials (`KITE_API_KEY`, `SMARTAPI_API_KEY`, `APCA_API_KEY_ID`).
