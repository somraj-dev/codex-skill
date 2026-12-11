# MARCUS Phase 10 — Market Data

`agents/hermes/market_data.py` provides deterministic provider selection (`ProviderRegistry.select_provider`) with explicit `selection_reason`, OHLCV & outlier validation (`validate_ohlcv_series`), freshness classification (`LIVE`, `DELAYED`, `HISTORICAL`, `CACHED`, `STALE`, `DISCONNECTED`, `INVALID`), and `NSEMCPProvider` integration. Public Yahoo Finance and `nse_mcp_internal_adapter` are strictly labeled `DELAYED`/`HISTORICAL` and never represented as official NSE feeds.
