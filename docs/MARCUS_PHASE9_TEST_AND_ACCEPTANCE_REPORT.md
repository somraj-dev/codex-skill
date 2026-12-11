# MARCUS Phase 9 — Test and Acceptance Report

## Offline & Unit Test Suites (No Network Required)

| Suite | Tests | Result | Notes |
| --- | --- | --- | --- |
| `tests/test_marcus_phase9_operational.py` | 9 | **PASS** | 18 engines, 34 skills, HermesSupervisor, LLM parser, MarketData provenance/fail-closed, paper buy/sell/reconcile, header, NL, PowerShell startup |
| `tests/test_phase9_e2e.py` | 4 | **PASS** | End-to-end US pipeline, tamper/fingerprint rejection, backtest Sortino |
| `tests/test_marcus_phase8_e2e.py` | 4 | **PASS** | Conversational NL, skill discovery, agents/tools/paper state, interactive subprocess |
| `tests/test_marcus_phase7_terminal.py` | 3 | **PASS** | Terminal header, market quote/chart, settings |
| `tests/test_repo.py` | 9 | **PASS** | Python 3.8+ AST compatibility, safety rules, paper default |
| `trader-nse-scanner/tests` | 32 | **PASS** | NSE holidays, IST market hours, 5m ORB, signal store |

## Live Provider & CLI Integration Verification

- **Yahoo Finance Live Quotes (`india`):** `^NSEI` (`25719.45 INR`), `^NSEBANK` (`63869.55 INR`), `RELIANCE.NS` (`1278.8 INR`), `TCS.NS` (`2670.1 INR`), `INFY.NS` (`1228.0 INR`), `HDFCBANK.NS` (`854.0 INR`) — `DELAYED`, `yahoo_finance`, timestamps and market-open status verified.
- **Yahoo Finance Historical OHLCV (`RELIANCE.NS`):** 126 daily bars retrieved and analyzed via `/analyze RELIANCE` (`REGIME = SIDEWAYS|NORMAL_VOLATILITY`, `EWMA VOL = 29.272965`).
- **Codex CLI Live Inference & Hermes Handoff:** `HermesSupervisor.delegate_to_codex` -> `CODEX_HANDOFF_OK: True`, `model: gpt-6-luna`, `provider: codex (openai)`.
- **18/18 Engine CLIs Verified:** `engine_registry.list_engines(verify_cli=True)` -> `18 / 18 VERIFIED`.

## Honest Acceptance & Blockers

- **Hermes Direct LLM Auth:** `hermes.exe` (`v1.0.0`) is installed and healthy, but `~/AppData/Local/hermes/.env` has no API key and `Nous Portal` is not logged in (free tier requires an interactive browser verification challenge). Codex CLI (`gpt-6-luna`) serves as the verified live LLM provider until the user completes `hermes setup` or adds an API key.
- **Indian Broker Real-Time Feeds (`zerodha_kite`, `angel_smartapi`, `alpaca_data`):** `NOT_CONFIGURED` (missing broker API env vars). Yahoo Finance provides verified `DELAYED` / `HISTORICAL` data.
