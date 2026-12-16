# MARCUS Phase 10 — Alert Lifecycle

## States
`CREATED -> ACTIVE -> ACKNOWLEDGED -> RESOLVED` (plus `DISMISSED`, `SUPPRESSED`, `EXPIRED`).

## Persistence & Filtering
- Persisted atomically in `trader/state/market_alerts.json` with `FileLock` and corrupt-file quarantine (`*.corrupt.<timestamp>`).
- Supports `acknowledge_alert`, `dismiss_alert(reason=...)`, `resolve_alert(reason=...)`, and `list_alerts(status=..., severity=..., symbol=..., since=..., until=...)`.
