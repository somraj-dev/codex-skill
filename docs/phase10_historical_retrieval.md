# MARCUS Phase 10 — Historical Retrieval & Caching

- `ProviderRegistry.fetch_market_data(request, allow_cache=False)` isolates cache keys by `"{provider}:{symbol}:{exchange}:{timeframe}:{range_or_dates}"` so data from one provider can never masquerade as data from another.
- Cached responses preserve original `provenance` and `retrieved_at`, mark `data_status="CACHED"` and `provenance.cache_status="HIT"`, and expire after `hist_ttl_seconds`.
- `invalidate_cache(provider=..., symbol=...)` supports targeted cache eviction.
