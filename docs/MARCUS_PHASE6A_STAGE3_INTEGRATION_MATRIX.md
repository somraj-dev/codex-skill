# MARCUS PHASE 6A — STAGE 3 INTEGRATION MATRIX

| Component | Integrated With | Status | Evidence |
|---|---|---|---|
| `cli/intent_classifier.py` | `cli/query_router.py`, `cli/session_manager.py` | **PASS** | `test_01_intent_classification_entities_and_missing_params` |
| `cli/query_router.py` | Stage 1 `CommandRegistry`, Stage 2 `SkillRegistry`, `cli/agent_orchestrator.py` | **PASS** | `test_02_query_router_plan_vs_execution_and_unavailable` |
| `cli/agent_orchestrator.py` | `registry.py`, `phase4_regime`, `phase4_risk`, `trader-quant`, `trader-data`, `integrations.py` | **PASS** | `test_03_multi_agent_orchestration_and_policy_failure` |
| `cli/session_manager.py` | `session.py`, `marcus.py` (`/new`, `/sessions`, `/resume`, `/summarize`, `/compact`, `/export`, `/clear`) | **PASS** | `test_04_conversation_context_followup_and_shell_commands` |
| Hermes Independence | Isolated subprocess without `hermes_bridge` | **PASS** | `test_05_hermes_independence_subprocess` |
