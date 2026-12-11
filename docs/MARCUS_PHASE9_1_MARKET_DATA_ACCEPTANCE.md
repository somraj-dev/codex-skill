# MARCUS Phase 9.1 — Market Data Acceptance

- **Provider:** `YahooFinanceProvider` (`agents/hermes/market_data.py`)
- **Mandatory Provenance Fields Verified:** `provider`, `symbol`, `instrument`, `instrument_type`, `exchange`, `timestamp`, `retrieved_at`, `data_status`, `delay_seconds`, `freshness_seconds`, `market_open`, `market_session_state`, `validation_status`.
- **Supported Statuses:** `LIVE`, `DELAYED`, `HISTORICAL`, `CACHED`, `STALE`, `DISCONNECTED`, `INVALID`.
- **Live Verification Evidence:**
  - NSE Quotes: `^NSEI` (`25719.45 INR`), `^NSEBANK` (`63869.55 INR`), `RELIANCE.NS` (`1278.8 INR`), `TCS.NS` (`2670.1 INR`), `INFY.NS` (`1228.0 INR`), `HDFCBANK.NS` (`854.0 INR`) — `DELAYED`, `yahoo_finance`.
  - Historical OHLCV: `RELIANCE.NS` 126 daily bars (`HISTORICAL`).
- **Remaining Broker Blockers:** `zerodha_kite`, `angel_smartapi`, and `alpaca_data` remain `NOT_CONFIGURED` until credentials are provided.
