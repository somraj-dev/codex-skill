# MARCUS Phase 10 — Market Data Architecture (Stage 2)

## Pipeline
`REQUEST -> SYMBOL VALIDATION -> PROVIDER SELECTION -> DATA RETRIEVAL -> NORMALIZATION -> VALIDATION -> FRESHNESS CHECK -> PROVENANCE -> CACHE -> CONSUMER`

## Modules
- `agents/hermes/market_data_validation.py`: Typed `MarketDataRequest`, `MarketDataResponse`, `DataProvenance`, `validate_ohlcv_dataset`, `evaluate_data_freshness`, `compute_dataset_identity`.
- `agents/hermes/market_data.py`: `ProviderRegistry.select_provider_for_request`, `fetch_market_data`, `invalidate_cache`, `YahooFinanceProvider`, `NSEMCPProvider`, `CredentialedProviderStub`.
- `trader-data/data.py`: Underlying Yahoo Finance HTTP client & series parser reused by `YahooFinanceProvider`.

## Provider Capability & Live-Probe Matrix
| Provider | Type | Markets | Live Probe Status | Data Status | External Credentials |
| --- | --- | --- | --- | --- | --- |
| `yahoo_finance` | Public delayed feed | US, NSE, BSE, Global, ETF, FX | `CONNECTED` (`478.0ms`) | `DELAYED` / `HISTORICAL` | None |
| `nse_mcp` | Internal adapter (`nse_mcp_internal_adapter`, `is_official_nse=False`) | NSE, BSE, Index | `CONNECTED` (`internal_adapter`) | `DELAYED` | Optional `MARCUS_NSE_MCP_CMD` |
| `alpaca_data` | Credentialed stub | US, ETF | `NOT_CONFIGURED` | `UNAVAILABLE` | `APCA_API_KEY_ID`, `APCA_API_SECRET_KEY` |
| `zerodha_kite` | Credentialed stub | NSE, BSE | `NOT_CONFIGURED` | `UNAVAILABLE` | `KITE_API_KEY`, `KITE_ACCESS_TOKEN` |
| `angel_smartapi` | Credentialed stub | NSE, BSE | `NOT_CONFIGURED` | `UNAVAILABLE` | `SMARTAPI_API_KEY`, `SMARTAPI_CLIENT_CODE` |
