# MARCUS Phase 9.2 — Capability Matrix

| Capability | Status | Backing Module(s) | Notes |
| --- | --- | --- | --- |
| Persistent Research Memory | **OPERATIONAL** | `research_memory.py`, `research_models.py`, `research_index.py`, `research_retrieval.py` | Versioned JSON + `FileLock` + overlap detection |
| 9 Specialist Research Agents | **OPERATIONAL** | `research_orchestrator.py`, `hermes_supervisor.py` | Concurrent Stage 1 (`ThreadPoolExecutor`), conflict escalation |
| NSE MCP (Internal Delayed Adapter) | **OPERATIONAL** | `nse_mcp_adapter.py`, `nse_mcp_client.py`, `nse_mcp_registry.py`, `nse_mcp_models.py`, `nse_mcp_health.py` | Delayed Yahoo Finance + NSE IST calendar; not official NSE |
| NSE MCP (External Authorized Server) | **CONFIGURABLE** | `nse_mcp_client.py` (`StdioMCPTransport`) | Enabled via `MARCUS_NSE_MCP_CMD`; read-only enforced |
| NSE Live F&O Option Chain / Breadth | **UNSUPPORTED_BY_PROVIDER** | `nse_mcp_adapter.py` | Truthfully reported unavailable without external authorized MCP |
| Continuous Market Monitoring | **OPERATIONAL (POLLING_DELAYED)** | `market_monitor.py`, `event_detector.py`, `alert_manager.py`, `market_intelligence.py` | Polling-based; never places trades |
| Strategy Discovery & OOS Validation | **OPERATIONAL** | `strategy_discovery.py`, `strategy_experiment.py`, `strategy_evaluation.py`, `strategy_registry.py` | Uses `trader-backtest`, `phase3_validation`, `phase4_regime` |
| Portfolio & Risk Intelligence | **OPERATIONAL** | `portfolio_risk_intel.py` | Exposure, HHI, correlation, stress, historical VaR/ES |
| Research-to-Paper Pipeline | **OPERATIONAL (GATED)** | `research_pipeline.py`, `research_reporter.py`, `paper_sim.py` | Requires `explicit_yes=True` + SHA-256 `risk.json` `PASS` |
| Live Trading / Autonomous Execution | **LOCKED (DISABLED)** | `permissions.yaml` | `live_trading: false`, `autonomous_order_execution: false` |
