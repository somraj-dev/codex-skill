# Marcus Phase 4 — Task 4.5: Research CLI Integration

**CLI Entrypoints:** `agents/hermes/marcus.py` (`block-bootstrap`, `portfolio-research`, `regime-report`, `portfolio-risk` and `/`-prefixed shell equivalents)
**Helper Module:** `agents/hermes/phase4_cli.py`
**Tests:** `tests/test_marcus_phase4_cli.py`
**Mode:** Strictly `RESEARCH_ONLY` — isolated from order execution, broker APIs, and `trader-risk/check.py`.

---

## 1. CLI Commands & Usage Examples

### A. `block-bootstrap` (Task 4.1 — `phase4_bootstrap.py`)
```powershell
python agents/hermes/marcus.py block-bootstrap --input returns.json --method stationary_bootstrap --block-length 5 --n-boot 500 --seed 42 --json
python agents/hermes/marcus.py block-bootstrap --returns 0.01,-0.02,0.015 --series-kind trade_pnl
```
- **Arguments:** `--input PATH` (JSON list or `{"series": [...]}`), `--returns CSV`, `--series-kind` (`trade_pnl` | `portfolio_return`), `--method` (`moving_block` | `circular_block` | `stationary_bootstrap`), `--block-length INT`, `--n-boot INT`, `--seed INT`.

### B. `portfolio-research` (Task 4.2 — `phase4_portfolio_research.py`)
```powershell
python agents/hermes/marcus.py portfolio-research --input portfolio.json --weights AAPL=0.6,MSFT=0.4 --alignment inner_join --periods-per-year 252 --risk-free-rate 0.04
python agents/hermes/marcus.py portfolio-research --input portfolio.json --equal-weight --alignment strict_complete
```
- **Arguments:** `--input PATH` (`{"asset_returns": {...}, "weights": {...}}` or `{sym: [...]}`), `--weights`, `--equal-weight`, `--alignment` (`inner_join` | `strict_complete`), `--periods-per-year`, `--risk-free-rate`, `--bootstrap-method`, `--block-length`, `--n-boot`, `--seed`.

### C. `regime-report` (Task 4.3 — `phase4_regime.py`)
```powershell
python agents/hermes/marcus.py regime-report --input spy_bars.json --symbol SPY --trend-window 20 --vol-window 20
python agents/hermes/marcus.py regime-report --input multi_bars.json --benchmark SPY --alignment inner_join
```
- **Arguments:** `--input PATH` (bar list for single-asset, or `{sym: bars}` / `{"asset_bars": {...}, "weights": {...}}` for multi-asset), `--symbol`, `--benchmark`, `--alignment`, `--trend-window`, `--vol-window`, `--er-threshold`.

### D. `portfolio-risk` (Task 4.4 — `phase4_risk.py`)
```powershell
python agents/hermes/marcus.py portfolio-risk --input risk.json --missing-shock-policy reject --run-bootstrap --seed 42
```
- **Arguments:** `--input PATH` (JSON with `weights`, optional `equity_curve`, `asset_returns`, `scenarios`, `categories`), `--weight-kind` (`target_weights` | `actual_holdings`), `--missing-shock-policy` (`reject` | `partial_coverage`), `--run-bootstrap`, `--seed`.

---

## 2. Validation, Error Handling & Safety Boundaries
- Missing files, malformed JSON, and invalid arguments return `status: "ERROR"` with readable messages and CLI exit code `1`, without crashing the Marcus shell.
- Unavailable metrics render as `N/A (unavailable)` or `None` in JSON, never fabricated as `0.0`.
- Research commands never place orders, modify `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`), or bypass `trader-risk/check.py`.

---

## 3. Inherited Known Limitations (Tasks 4.1–4.4)
- **Task 4.1:** i.i.d. bootstrap limitations remain documented where applicable; temporal block bootstrap does not eliminate all statistical assumptions.
- **Task 4.2:** Static-weight retrospective simulation limitations and possible survivorship bias remain documented.
- **Task 4.3:** `rolling_drawdown` is an alias for expanding drawdown; default benchmark selection depends on input ordering unless explicitly selected; confidence is a deterministic heuristic, not a calibrated probability; contemporaneous attribution is retrospective while lagged attribution uses the prior regime.
- **Task 4.4:** `actual_holdings` is caller-asserted metadata, not independently verified against market values and cash; partial scenario coverage ratio is based on symbol count; partial scenario returns are unnormalized covered-symbol contributions; positive-equity requirement remains; deterministic scenarios do not model tail correlation, liquidity, or slippage; historical stress test coverage limitations remain documented.
