# MARCUS Phase 9.1 — Security Audit

- **Immutable `agents/hermes/permissions.yaml`:** `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`.
- **Fail-Closed Checks:** Verified in `test_marcus_phase9_1_safety.py` that unsafe `permissions.yaml` blocks `HermesSupervisor`, and `engine_registry.run_engine("trader-broker", ["approve", ...])` is refused.
- **Credential Hygiene:** No API keys committed or logged; anonymous Nous free-tier token is never treated as authenticated.
