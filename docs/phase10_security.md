# MARCUS Phase 10 — Security

`agents/hermes/permissions.yaml` invariants (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`) remain unchanged. `nse_mcp_registry.py` blocks order-mutating MCP tools, `nse_mcp_models.py` neutralizes prompt-injection payloads and redacts secrets, and `research_pipeline.py` fails closed on missing approval or risk pass.
