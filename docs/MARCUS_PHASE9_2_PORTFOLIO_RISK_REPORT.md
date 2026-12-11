# MARCUS Phase 9.2 — Portfolio & Risk Intelligence Report

## Implementation (`agents/hermes/portfolio_risk_intel.py`)
- Reads actual paper portfolio holdings (`trader/state/paper_sim_portfolio.json` or `trader/portfolio.json`), `trader/prices.json`, and `trader/config.json`.
- Extends `phase4_risk.py` and `trader-portfolio/portfolio.py` without modifying risk limits.
- Provides `overview()`, `exposure_analysis()` (HHI + sector weights), `correlation_analysis()`, `stress_analysis()` (5%/10%/20% market drop, 15% largest position drop, historical 95% VaR & Expected Shortfall), and `risk_report()` (limit breach detection).
- Every output includes `metadata`: `data_source`, `calculation_method`, `time_horizon`, `assumptions`, `limitations`, and `timestamp`.
