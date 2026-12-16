# MARCUS Phase 10 — Provider Selection & Fallback Policy

`ProviderRegistry.select_provider_for_request(request)` deterministically selects a provider by:
1. Checking `preferred_provider` eligibility (registered, credentials configured, market/exchange supported, and `data_status == "LIVE"` if `require_realtime=True`).
2. If `allow_fallback=False` and preferred is ineligible, returning `None` with explicit reason (never silently substituting a lower-quality source).
3. If `allow_fallback=True`, falling back to `select_provider(symbol, market)` and recording `fallback_used=True` and `fallback_reason`.
4. Rejecting delayed providers whenever `require_realtime=True` or `accept_delayed=False`.
