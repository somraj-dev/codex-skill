# MARCUS — INDEPENDENT POST-REMEDIATION ACCEPTANCE AUDIT

- **Audit Type:** Independent Read-Only Forensic Acceptance Audit
- **Previous Verdict:** `CONDITIONALLY ACCEPTED`
- **Remediation Claim:** `REMEDIATION PASSED`
- **Final Audit Verdict:** **`ACCEPTED WITH DOCUMENTED LIMITATIONS`**

---

## 1. Executive Summary

All three release-blocking defects from the full-system audit (`SYS-DEF-01`, `SYS-DEF-02`, `SYS-DEF-03`) have been independently verified against source code, deterministic hand-calculated fixtures, an end-to-end offline paper-trading lifecycle, and the full 519-test regression suite.

No source files, tests, permissions, or freeze documents were modified during this audit.

## 2. Explicit Answers to Audit Questions

1. **Were all three defects genuinely resolved?** **Yes.** `SYS-DEF-01` (sell-side accounting), `SYS-DEF-02` (working-order lifecycle & partial fills), and `SYS-DEF-03` (Phase 4 intelligence integration into `runtime.py` and `phase3_loop.py`) are all implemented and verified.
2. **Is paper-trading accounting correct?** **Yes.** Independent hand-calculated tests confirmed exact cash, proceeds, commission, average-cost basis, proportional lot reduction, realized P&L, and oversell/invalid rejections.
3. **Is the order lifecycle reliable?** **Yes.** `ORDER_STATES` (`SUBMITTED`, `WORKING`, `PARTIALLY_FILLED`, `FILLED`, `CANCELLED`, `REJECTED`), limit-price gating, `step_positions()` progression, `cancel_working_order()`, and zero-duplicate idempotency on repeated `step_positions()` calls were independently verified.
4. **Is Phase 4 intelligence genuinely integrated?** **Yes (as advisory/analytical intelligence).** `runtime.py` invokes `phase4_regime.analyze_regime`, `phase4_risk.analyze_portfolio_risk`, and `phase4_portfolio_research.run_portfolio_research`; `phase3_loop.py` invokes `phase4_regime.analyze_regime`, `phase4_bootstrap.analyze_temporal_bootstrap`, and `phase4_risk.analyze_portfolio_drawdown` when a winner exists.
5. **Are the 519 tests independently verified?** **Yes.** `487` main tests (`58.938s`, exit `0`) + `32` NSE scanner tests (`0.009s`, exit `0`) = **519 unique tests**, 0 failures, 0 errors, 0 skipped.
6. **Are all safety invariants intact?** **Yes.** All five flags in `agents/hermes/permissions.yaml` remain unchanged and enforced.
7. **Is the complete paper-trading workflow operational?** **Yes.** Verified end-to-end offline from market data -> Phase 4 intelligence -> strategy/risk -> SHA-256 `PASS` -> partial buy -> working-order completion -> sell-side liquidation -> cash/holdings/journal reconciliation.
8. **Are any new defects introduced by remediation?** **No** release-blocking or functional defects were found.
9. **Can the previous conditional acceptance now be upgraded?** **Yes**, upgraded from `CONDITIONALLY ACCEPTED` to **`ACCEPTED WITH DOCUMENTED LIMITATIONS`**.
10. **What limitations remain?**
    - `phase4_regime` and `phase4_risk` in `runtime.py` are advisory/diagnostic payloads; `trader-regime/regime.py` still drives strategy selection and `trader-risk/check.py` remains the sole mandatory SHA-256 order gate.
    - `paper_sim.py` is a deterministic long-only paper ledger (no short selling, no live order-book depth modeling, atomic per-`submit_orders` write on `PaperSimError`).
    - Inherited Phase 3/4 statistical assumptions (i.i.d./block-bootstrap stationarity assumptions, static-weight retrospective portfolio research, expanding-peak drawdown semantics).
