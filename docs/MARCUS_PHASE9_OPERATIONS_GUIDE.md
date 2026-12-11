# MARCUS Phase 9 — Operations Guide

## Launching MARCUS

```powershell
python agents/hermes/marcus.py
```

## Key Terminal Commands

- `/doctor` — System health, 18 engines, 34 skills, Codex/Hermes/LLM & market data status
- `/market india` | `/market us` | `/market global` — Live delayed market overview with provenance
- `/quote RELIANCE` | `/chart RELIANCE` — Quote / ASCII chart with provider, timestamp, and freshness
- `/analyze RELIANCE` — Live/historical OHLCV + regime + EWMA volatility analysis
- `/scanner us SPY AAPL` | `/scanner nse RELIANCE.NS TCS.NS` — Run US or NSE scanner engines
- `/engines` | `/engines info trader-backtest` | `/engines verify` — Inspect all 18 `trader-*` engines
- `/skills list` | `/skills validate all` | `/skills run <id>` — Manage and verify all 34 skills
- `/think <prompt>` — Invoke verified external LLM (`codex` / `hermes` / HTTP API)
- `/paper buy RELIANCE 10 --yes` | `/paper sell RELIANCE 4 --yes` | `/positions` | `/fills` | `/reconcile` — Paper trading & ledger

## Enabling Optional Credentials

- **Hermes Direct LLM:** Run `C:\Users\HP\AppData\Local\hermes\bin\hermes.exe setup` or add `OPENROUTER_API_KEY` / `OPENAI_API_KEY` to `C:\Users\HP\AppData\Local\hermes\.env`.
- **Alpaca / Zerodha / Angel One Market Data:** Set `APCA_API_KEY_ID`+`APCA_API_SECRET_KEY`, `KITE_API_KEY`+`KITE_ACCESS_TOKEN`, or `SMARTAPI_API_KEY`+`SMARTAPI_CLIENT_CODE` in OS environment variables (never in `trader/config.json` or git).
