# MARCUS Phase 9 — Market Data Infrastructure Report

## Provider Architecture (`agents/hermes/market_data.py`)

Implements `MarketDataProvider` (`connect`, `disconnect`, `health_check`, `get_quote`, `get_historical_data`, `get_ohlcv`, `get_orderbook`, `get_instruments`, `subscribe`, `unsubscribe`) and `ProviderRegistry`.

## Provider Status

| Provider | Markets | Status | Data Class | Notes |
| --- | --- | --- | --- | --- |
| `yahoo_finance` | US, NSE (`.NS`, `^NSEI`, `^NSEBANK`), BSE (`.BO`), Global, ETFs, Commodities (`=F`), FX (`=X`) | **CONNECTED (LIVE VERIFIED)** | `DELAYED` / `HISTORICAL` | Verified live quotes (`^NSEI`, `RELIANCE.NS`, `TCS.NS`, `INFY.NS`, `HDFCBANK.NS`) and 126-bar daily OHLCV for `RELIANCE.NS`. |
| `alpaca_data` | US Equities, ETFs | `NOT_CONFIGURED` | `REAL_TIME` (when configured) | Requires `APCA_API_KEY_ID` and `APCA_API_SECRET_KEY`. |
| `zerodha_kite` | NSE, BSE | `NOT_CONFIGURED` | `REAL_TIME` (when configured) | Requires `KITE_API_KEY` and `KITE_ACCESS_TOKEN`. |
| `angel_smartapi` | NSE, BSE | `NOT_CONFIGURED` | `REAL_TIME` (when configured) | Requires `SMARTAPI_API_KEY` and `SMARTAPI_CLIENT_CODE`. |

## Provenance & Fail-Closed Guarantees

- Every quote and OHLCV response discloses: `provider`, `instrument`, `exchange`, `timestamp`, `retrieved_at`, `data_status`, `freshness_seconds`, `market_open`, `market_session_state`.
- Explicit-TTL cache (`trader/cache/market_data_ttl.json`, default 30s quotes / 300s historical) is only used when `allow_cache=True` and marks `data_status="CACHED"`.
- When providers fail, MARCUS returns `MARKET DATA: DISCONNECTED` and never fabricates quotes.
