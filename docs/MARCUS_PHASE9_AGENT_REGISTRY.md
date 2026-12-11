# MARCUS Phase 9 — Agent Registry

## Hermes Supervisor Agents (`agents/hermes/hermes_supervisor.py`)

| Supervisor Agent ID | Role | Backing Registry / Engine | Permissions | Status |
| --- | --- | --- | --- | --- |
| `codex_engineering_agent` | Codex Engineering Agent | `codex` CLI (`read-only`) | `read_market_data` | **AVAILABLE (LIVE VERIFIED)** |
| `quantitative_research_agent` | Quantitative Research Agent | `research_agent` / `trader-quant/quant.py` | `read_market_data`, `run_quant_research` | **AVAILABLE** |
| `market_intelligence_agent` | Market Intelligence Agent | `research_agent` / `trader-scanner/scan.py` | `read_market_data` | **AVAILABLE** |
| `strategy_development_agent` | Strategy Development Agent | `strategy_agent` / `trader-backtest/backtest.py` | `read_market_data`, `run_backtests`, `run_quant_research` | **AVAILABLE** |
| `risk_analysis_agent` | Risk Analysis Agent | `risk_agent` / `trader-risk/check.py` | `read_market_data` | **AVAILABLE** |
| `portfolio_analysis_agent` | Portfolio Analysis Agent | `performance_audit_agent` / `trader-portfolio/portfolio.py` | `read_market_data`, `write_journal_and_logs` | **AVAILABLE** |
| `data_validation_agent` | Data Validation Agent | `validation_agent` / `trader-data/data.py` | `read_market_data` | **AVAILABLE** |

All 7 underlying `registry.py` agents (`supervisor_agent`, `research_agent`, `strategy_agent`, `validation_agent`, `risk_agent`, `execution_monitoring_agent`, `performance_audit_agent`) remain intact and `AVAILABLE`.
