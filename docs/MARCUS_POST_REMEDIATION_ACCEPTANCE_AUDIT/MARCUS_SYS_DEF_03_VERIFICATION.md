# SYS-DEF-03 VERIFICATION — PHASE 4 INTELLIGENCE INTEGRATION

- **Targets:** `agents/hermes/runtime.py`, `agents/hermes/phase3_loop.py`
- **Verdict:** **PASS (with documented advisory-boundary limitation)**

---

## 1. Verified Integration Paths

1. **Market Regime (`runtime.py`):**
   - `run_research_agent` (lines 140–177) invokes `p4_reg.analyze_regime(...)` and attaches `phase4_regime` (`status`, `current_regime`, `trend_regime`, `volatility_regime`, `market_structure`, `confidence`) to `hyp_payload`.
   - `run_strategy_agent` (line 308) propagates `phase4_regime` onto `exp_payload`.
2. **Portfolio Risk (`runtime.py`):**
   - `run_risk_agent` (lines 550–589) constructs `exp_weights` from proposed order notional and existing positions, calls `p4_risk.analyze_portfolio_risk(weights=exp_weights, weight_kind="target_weights")`, and attaches `phase4_risk_summary` (`gross_exposure`, `hhi`, `effective_holdings`) to `rsk_payload`.
   - Authoritative `trader-risk/check.py` (line 565) remains the sole mandatory SHA-256 order gate.
3. **Multi-Asset Portfolio Research (`runtime.py`):**
   - `execute_objective_workflow` (lines 939–940, 970) invokes `p4_pr.run_portfolio_research(asset_rets, weighting_mode="equal_weight")` when `len(asset_rets) >= 2`, returning `results["phase4_portfolio"]` (and `None` when `< 2` assets).
4. **Bootstrap & Drawdown Intelligence (`phase3_loop.py`):**
   - `run_autonomous_research` (lines 228–270, 331) computes `phase4_intelligence` (`phase4_regime`, `phase4_temporal_bootstrap` with `seed=42`, `phase4_drawdown_risk`) only when a tournament `winner` exists, returning `INSUFFICIENT_EVIDENCE` cleanly if `trade_pnls` or `eq_curve` is insufficient.

## 2. Documented Non-Blocking Limitation

- `phase4_regime` and `phase4_risk_summary` in `runtime.py` are structured advisory/diagnostic outputs: `trader-regime/regime.py` continues to drive `run_research_agent` strategy selection, and `trader-risk/check.py` remains the authoritative order-level gate.
