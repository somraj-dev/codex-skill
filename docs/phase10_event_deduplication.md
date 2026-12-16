# MARCUS Phase 10 — Event Deduplication & Cooldowns

## Deduplication Identity
`dedup_key = "{event_type}:{symbol}:{exchange}:{timeframe}:{YYYY-MM-DDTHH}"`

Repeated polling within the same occurrence window updates the existing active event (`status="UPDATED"`, `observation_count += 1`, history preserved) rather than creating duplicate events.

## Cooldown & Severity Escalation
Default cooldowns: `INFO: 600s`, `LOW: 300s`, `MEDIUM: 300s`, `HIGH: 120s`, `CRITICAL: 30s`.
If a new event within cooldown has a strictly higher `SEVERITY_RANK` than the last alert, cooldown is bypassed (`escalated=True`) so critical escalations are never suppressed.
