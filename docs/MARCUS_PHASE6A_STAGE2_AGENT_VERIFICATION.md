# MARCUS PHASE 6A — STAGE 2 AGENT VERIFICATION

- **Inspected Modules:** `agents/hermes/registry.py`, `agents/hermes/cli/stage2_handlers.py`, `agents/hermes/marcus.py`
- **Verdict:** **PASS (with documented `/agents run` limitation)**

| Command | Behavior Verified | Backward Compatibility |
|---|---|---|
| `/agents` / `/agents status` | Queries `registry.list_agents(permissions_path=...)` | Preserved (`marcus.py:1282`) |
| `/agents capabilities` | Displays full `supported_capabilities` per agent | Preserved (`marcus.py:1285`) |
| `/agents activity` | Queries `intelligence.build_agents_activity()` | Preserved (`marcus.py:1278`) |
| `/agents list` | Unified table via `stage2_handlers.handle_agents` | New Stage 2 |
| `/agents info <id>` | Live engine/missing-engine/permission inspection (`unknown_x` -> `Unknown agent`) | New Stage 2 |
| `/agents run <id>` | Checks real `availability`; returns `REQUIRES_OBJECTIVE` when `AVAILABLE` | New Stage 2 (no fake execution) |
