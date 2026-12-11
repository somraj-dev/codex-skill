# MARCUS PHASE 6A — STAGE 3 QUERY ROUTING ARCHITECTURE

```text
User Natural-Language Input (or /ask, /plan)
  -> 1. cli/session_manager.py  (loads/updates active conversation context & entity memory)
  -> 2. cli/intent_classifier.py (classifies intent, extracts entities/params, detects missing inputs)
  -> 3. cli/query_router.py       (resolves CommandSpec & SkillSpec, validates permissions.yaml & availability)
  -> 4. Plan Mode vs Execution Mode:
        - PLAN MODE (/plan or consequential action): returns structured 8-part plan, NO state changes
        - EXECUTION MODE (read-only analysis or explicitly approved plan):
            -> cli/agent_orchestrator.py (multi-agent workflow) OR SkillRegistry.run() OR nl_router.execute_intent()
  -> 5. cli/rendering.py          (formats structured tables, data provenance, or --json)
```

## Key Invariants

- **Single Registries:** Uses Stage 1 `CommandRegistry` and Stage 2 `SkillRegistry` exclusively.
- **No Guessing:** Missing required symbols/parameters return `CLARIFICATION_REQUIRED` with a concise prompt.
- **Safety Gate:** Natural-language text never authorizes live trading (`live_trading: false`), autonomous execution (`autonomous_order_execution: false`), risk modification (`modify_risk_limits: false`), or bypasses `trader-risk/check.py` / explicit `"yes"`.
- **Hermes Optional:** All deterministic workflows run locally without Hermes or external LLMs; `integrations.probe_integrations()` reports truthful external model status.
