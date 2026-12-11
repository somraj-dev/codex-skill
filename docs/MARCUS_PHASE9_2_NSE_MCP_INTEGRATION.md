# MARCUS Phase 9.2 — NSE MCP Integration

## Modules
- `agents/hermes/nse_mcp_models.py`: Normalized Indian market quote schema (`exchange`, `instrument_type`, `symbol`, `timestamp`, `received_at`, `provider`, `source`, `price`, `open`, `high`, `low`, `close`, `volume`, `turnover`, `currency`, `delay_seconds`, `delay_note`, `validation_status`, `data_status`), explicit states (`LIVE`, `DELAYED`, `HISTORICAL`, `CACHED`, `STALE`, `DISCONNECTED`, `INVALID`, `UNKNOWN`), OHLC & staleness validation, secret redaction, and prompt-injection sanitization.
- `agents/hermes/nse_mcp_registry.py`: Dynamic tool registry built from `tools/list`, schema validation, and read-only enforcement (blocks `place_order`, `modify_order`, `cancel_order`, `exit_position`, `close_position`, etc.).
- `agents/hermes/nse_mcp_client.py`: JSON-RPC 2.0 stdio/in-process client with bounded retries, timeouts, and normalized error codes.
- `agents/hermes/nse_mcp_health.py`: Real connection, discovery, and optional live quote freshness probes.
- `agents/hermes/nse_mcp_adapter.py`: Dual-mode adapter (external `MARCUS_NSE_MCP_CMD` or internal `InternalNSEAdapterTransport` over delayed Yahoo Finance + `nse_market.py`).
- `agents/hermes/market_data.py`: `NSEMCPProvider` registered in `ProviderRegistry`.

## Supported Capabilities & Honest Limitations
- **Internal Adapter (`nse_mcp_internal_adapter`):** Supports `nse_get_quote`, `nse_get_indices`, `nse_get_history`, `nse_get_sectors`, `nse_get_instruments`, `nse_market_status` (`DELAYED`/`HISTORICAL`, `is_official_nse: false`).
- **Unsupported by Internal Adapter:** `nse_get_breadth`, `nse_get_announcements`, `nse_get_corporate_actions`, `nse_get_option_chain` return `UNSUPPORTED_BY_PROVIDER` rather than fabricating data.
