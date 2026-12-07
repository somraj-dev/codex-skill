# trader-portfolio — Portfolio Analytics & Risk Intelligence

Zero-dependency Python 3.8+ portfolio analytics supporting **US** and **Indian NSE** positions.

## Features
- Account & position tracking (`trader/portfolio.json`, `trader/prices.json`, `trader/state/broker.json`)
- Sector & market exposure (`us` vs `nse`), HHI concentration risk, and limit breach warnings
- Realized and unrealized P&L
- Optional historical risk metrics (annualized volatility, max drawdown, beta vs `SPY`/`^NSEI`, correlation matrix) from `trader/data/*.json`
- Deterministic stress scenarios (`stress-test`)

## CLI Examples
```powershell
python trader-portfolio/portfolio.py overview --market all
python trader-portfolio/portfolio.py exposure --json
python trader-portfolio/portfolio.py stress-test
```
