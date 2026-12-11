# MARCUS Phase 9.2 — Architecture

**Version:** MARCUS Phase 9.2 (extending v9.0.0)  
**Mode:** Research & Paper-Only (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`)

## Subsystem Overview

```text
MARCUS Interactive Terminal (`cli/interactive_shell.py`, `cli/command_registry.py`, `cli/phase9_2_handlers.py`, `cli/query_router.py`)
   |
   +--> HermesSupervisor (`agents/hermes/hermes_supervisor.py`)
   |       |-- Multi-Agent Research Orchestrator (`agents/hermes/research_orchestrator.py` — 9 specialist agents, DAG + ThreadPoolExecutor)
   |       |-- Persistent Research Memory (`agents/hermes/research_memory.py`, `research_models.py`, `research_index.py`, `research_retrieval.py`)
   |       |-- Structured Research Reporter (`agents/hermes/research_reporter.py`)
   |
   +--> NSE MCP Connector (`agents/hermes/nse_mcp_adapter.py`, `nse_mcp_client.py`, `nse_mcp_registry.py`, `nse_mcp_models.py`, `nse_mcp_health.py`)
   |       |-- Integrated into `agents/hermes/market_data.py` (`NSEMCPProvider` in `ProviderRegistry`)
   |       |-- External authorized MCP (`MARCUS_NSE_MCP_CMD`) OR internal MCP-compatible delayed Yahoo + NSE IST adapter
   |
   +--> Continuous Market Intelligence (`market_intelligence.py`, `market_monitor.py`, `event_detector.py`, `alert_manager.py`)
   +--> Strategy Discovery & OOS Evaluation (`strategy_discovery.py`, `strategy_experiment.py`, `strategy_evaluation.py`, `strategy_registry.py`)
   +--> Portfolio & Risk Intelligence (`portfolio_risk_intel.py` extending `phase4_risk.py` & `trader-portfolio/portfolio.py`)
   +--> Research-to-Paper Pipeline (`research_pipeline.py` -> explicit "yes" -> SHA-256 `risk.json` -> `paper_sim.py`)
   +--> Observability & Health Probes (`observability.py`)
```
