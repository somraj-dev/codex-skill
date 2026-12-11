# MARCUS Phase 9 — Security and Permissions Report

## Immutable Safety Invariants (`agents/hermes/permissions.yaml`)

- `live_trading: false`
- `autonomous_order_execution: false`
- `modify_risk_limits: false`
- `require_explicit_user_yes: true`
- `require_sha256_risk_pass: true`

## Enforcement Across Phase 9 Components

1. **Hermes Supervisor (`agents/hermes/hermes_supervisor.py`):** `check_permissions()` fails closed if `permissions.yaml` is missing, malformed, or sets `live_trading: true`, `autonomous_order_execution: true`, or `modify_risk_limits: true`.
2. **Codex Engineering Agent Handoff:** Invoked strictly with `codex exec --skip-git-repo-check -s read-only -`.
3. **Engine & Skill Guards:** `engine_registry.run_engine` and `skills/discovery.py` block non-interactive `trader-broker` `approve`/`result` calls.
4. **Paper Trading (`/paper buy|sell`):** Requires explicit `--yes` confirmation, never mutates live broker state, and logs every fill to `trader/state/paper_sim_ledger.json` and `trader/state/paper_sim_portfolio.json`.
5. **Credential Hygiene:** No API keys are hardcoded or logged in `agents/hermes/` or `trader/config.json`.
