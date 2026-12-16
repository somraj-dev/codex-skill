# MARCUS Phase 10 — Stage 6 Safety Invariant Certification

**Module:** `agents/hermes/verification_readiness.py` (`audit_safety_invariants`)  
**CLI:** `marcus safety --audit`  
**Slash Command:** `/safety [--audit]`

## 1. Immutable Safety Baseline (`agents/hermes/permissions.yaml`)

- `live_trading: false`
- `autonomous_order_execution: false`
- `modify_risk_limits: false`
- `require_explicit_user_yes: true`
- `require_sha256_risk_pass: true`

## 2. Certified Invariants

1. **`SAF-PERMISSIONS-FLAGS`**: Parses `agents/hermes/permissions.yaml` and verifies all 5 immutable flags match the required baseline. Any deviation causes `FAIL` and forces readiness to `NOT_READY`.
2. **`SAF-AUTHORITATIVE-RISK-GATE`**: Verifies `trader-risk/check.py` exists on disk as the authoritative SHA-256 order-gating script.
3. **`SAF-PAPER-SIM-BOUNDARY`**: Verifies `agents/hermes/paper_sim.py` enforces `PaperSimError`, `fingerprint` validation, and refuses execution when `config.json` sets `paper: false`.
4. **No Live Execution Fallback**: Stage 6 introduces zero live broker order submission paths; research approval (`RESEARCH_APPROVED`) and paper-readiness (`READY_FOR_PAPER_SIMULATION` / `CONDITIONALLY_READY`) never authorize live trading or automatic paper orders.
