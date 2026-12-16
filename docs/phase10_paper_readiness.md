# MARCUS Phase 10 — Stage 6 Paper-Trading Readiness Assessment

**Module:** `agents/hermes/verification_readiness.py` (`assess_paper_readiness`)  
**CLI:** `marcus readiness [--report]`  
**Slash Command:** `/readiness [--report]`

## 1. Readiness Outcomes

- `READY_FOR_PAPER_SIMULATION`: All health checks `HEALTHY`, safety `PASS`, verification `PASS`, and monitor operational.
- `CONDITIONALLY_READY`: No critical blockers (`NOT_READY`), but non-fatal warnings or missing optional evidence exist (e.g., delayed-only market data, unauthenticated optional Hermes CLI, unverified internal NSE adapter, or inactive monitor).
- `NOT_READY`: Any safety invariant `FAIL`, any verification `FAIL`, or any core health `UNAVAILABLE`.
- `INSUFFICIENT_EVIDENCE`: Health contains `UNKNOWN` without blockers.

## 2. Non-Negotiable Rules

- `live_trading_authorized` is always `False`.
- `auto_paper_order_authorized` is always `False`.
- Every assessment persists an immutable JSON report under `trader/state/readiness_reports/readiness_<timestamp>_<id>.json` containing `blockers`, `warnings`, `missing_evidence`, `health`, `safety`, `verification`, and `monitor_summary`.
