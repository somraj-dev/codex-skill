# MARCUS Phase 10 — Architecture

Phase 10 unifies MARCUS's interactive terminal (`marcus.py` / `interactive_shell.py`), NL router (`query_router.py` + `phase9_2_handlers.py`), `HermesSupervisor`, `ResearchOrchestrator` (9 specialist agents), `ProviderRegistry` (market data + `NSEMCPProvider`), `MarketIntelligenceService`, `StrategyDiscoveryEngine`, `ResearchToPaperPipeline`, `PortfolioRiskIntelligence`, `ResearchMemoryStore`, and `ObservabilityLogger` into one end-to-end research and paper-trading intelligence system while preserving `live_trading: false`.
