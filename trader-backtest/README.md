# trader-backtest — Event-Driven Strategy Backtester

Zero-dependency Python 3.8+ causal backtesting engine for **US** and **NSE India** markets.

## CLI Examples
```powershell
python trader-backtest/backtest.py run trader-backtest/strategy.example.yaml
python trader-backtest/backtest.py walk-forward AAPL --strategy sma_cross --train-bars 60 --test-bars 30
python trader-backtest/backtest.py sensitivity RELIANCE --market nse --param fast_period --values 5,10,15,20
```
