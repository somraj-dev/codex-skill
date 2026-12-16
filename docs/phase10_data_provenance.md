# MARCUS Phase 10 — Data Provenance & Dataset Identity

Every `MarketDataResponse` includes:
- `provenance`: `provider_identity`, `provider_type`, `is_official_exchange`, `exchange`, `instrument`, `retrieval_timestamp`, `latest_candle_timestamp`, `timeframe`, `requested_range`, `actual_range`, `data_classification`, `freshness`, `validation_summary`, `transformations`, `cache_status`, `selection_reason`, `fallback_used`, `fallback_reason`.
- `dataset_identity`: Canonical SHA-256 over normalized bars, provider, symbol, exchange, timeframe, transformations, `schema_version` (`10.2.0`), `validation_version` (`10.2.0`), and `normalization_version` (`10.2.0`).
