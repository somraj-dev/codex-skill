# MARCUS PHASE 8 — ARCHITECTURE

```text
marcus (Windows global shim) / marcus.py
  -> cli/interactive_shell.py (Bloomberg/Codex header, theme, readline)
  -> cli/parser.py + cli/command_registry.py (authoritative command source)
  -> Natural Language: cli/intent_classifier.py -> cli/query_router.py (GREETING / QUANT_EDUCATION / Research / Paper)
  -> Skills Runtime: skills/discovery.py (.agents/skills/*/SKILL.md) + skills/builtins.py (16 Python skills)
  -> Agents & Tools: cli/agent_orchestrator.py + registry.py + cli/tool_registry.py
  -> Service Adapters: cli/service_adapters.py -> 18 trader-* engines, Phase 3/4 modules, paper_sim.py
  -> Safety Gate: permissions.yaml (immutable) + trader-risk/check.py (SHA-256)
```
