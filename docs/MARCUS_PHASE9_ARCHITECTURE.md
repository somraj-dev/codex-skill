# MARCUS Phase 9 — Architecture

**Version:** MARCUS v9.0.0 (`agents/hermes/cli/interactive_shell.py`)  
**Scope:** Terminal-native, AI-native quantitative trading runtime preserving all Phase 2–8 safety invariants.

## Runtime Stack

```text
MARCUS CLI (`agents/hermes/marcus.py` / `cli/interactive_shell.py`)
    |
    +--> Command & NL Router (`cli/command_registry.py`, `cli/query_router.py`, `cli/phase7_handlers.py`, `cli/stage3_handlers.py`)
    |
    +--> Hermes Agent Supervisor (`agents/hermes/hermes_supervisor.py`)
    |       |-- LLM Runtime (`agents/hermes/llm_runtime.py`: Hermes CLI / Codex CLI / OpenAI-compatible HTTP)
    |       |-- 7 Managed Agent Roles -> MARCUS Task Bus (`agents/hermes/bus.py`)
    |       |-- Auditable Handoffs (`trader/state/handoffs.jsonl`) & Research Memory (`trader/state/research_memory.json`)
    |
    +--> Provider-Based Market Data (`agents/hermes/market_data.py`)
    |       |-- `YahooFinanceProvider` (Live delayed US, NSE, BSE, Global, ETFs, Commodities, FX)
    |       |-- `CredentialedProviderStub` (`alpaca_data`, `zerodha_kite`, `angel_smartapi` - NOT_CONFIGURED until env vars set)
    |       |-- Explicit-TTL Cache (`trader/cache/market_data_ttl.json`), ET/IST Market Calendar, Provenance Disclosure
    |
    +--> Unified Engine Registry (`agents/hermes/engine_registry.py`) — All 18 `trader-*` engines
    +--> Unified Skill Registry (`agents/hermes/skills/discovery.py`) — 34 skills (16 built-in + 18 `.agents/skills`)
    +--> Paper Simulation & Risk (`agents/hermes/paper_sim.py`, `trader-risk/check.py`, `agents/hermes/permissions.yaml`)
```
