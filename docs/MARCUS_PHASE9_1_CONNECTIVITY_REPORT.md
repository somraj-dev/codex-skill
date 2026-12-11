# MARCUS Phase 9.1 — Connectivity Report

- **Hermes CLI (`C:\Users\HP\AppData\Local\hermes\bin\hermes.exe`):** Installed (`v1.0.0`), SQLite/tools healthy; direct LLM inference blocked on user authentication (`nous` anonymous free-tier challenge / missing API key in `.env`).
- **Codex CLI (`codex-cli 0.174.0`):** Authenticated (`Logged in using ChatGPT`), live inference and `HermesSupervisor.delegate_to_codex` verified (`model: gpt-6-luna`, `provider: openai`).
- **Yahoo Finance (`yahoo_finance`):** Live-connected for delayed US, NSE, BSE, Global, ETF, Commodity, and FX quotes & historical OHLCV.
- **Broker APIs (`alpaca_data`, `zerodha_kite`, `angel_smartapi`):** `NOT_CONFIGURED` (missing API env vars).
