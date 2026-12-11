# MARCUS UPDATED INTEGRATION MATRIX

Post-remediation integration status for the three remediated areas (`SYS-DEF-01`, `SYS-DEF-02`, `SYS-DEF-03`).

| Component / Capability | Module | Consumer / Entry Point | Pre-Remediation Status | Post-Remediation Status | Verification |
|---|---|---|---|---|---|
| Sell-side position accounting | `agents/hermes/paper_sim.py` (`submit_orders`, `_execute_fill`) | `runtime.py`, `paper_sim.py` | Incomplete (`SYS-DEF-01`) | **Integrated & Verified** | `test_sys_def_01_sell_side_full_partial_sequential_and_rejections` |
| Working-order lifecycle & partial fills | `agents/hermes/paper_sim.py` (`submit_orders`, `step_positions`, `cancel_working_order`) | `runtime.py`, `paper_sim.py` | Incomplete (`SYS-DEF-02`) | **Integrated & Verified** | `test_sys_def_02_working_orders_partial_fills_and_cancellation` |
| Phase 4 regime intelligence | `agents/hermes/phase4_regime.py` | `phase4_cli.py`, `marcus.py`, `runtime.py`, `phase3_loop.py` | CLI-only (`SYS-DEF-03`) | **Integrated & Verified** | `test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle` |
| Phase 4 temporal bootstrap | `agents/hermes/phase4_bootstrap.py` | `phase4_cli.py`, `marcus.py`, `phase3_loop.py` | CLI-only (`SYS-DEF-03`) | **Integrated & Verified** | `test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle` |
| Phase 4 portfolio research | `agents/hermes/phase4_portfolio_research.py` | `phase4_cli.py`, `marcus.py`, `runtime.py` | CLI-only (`SYS-DEF-03`) | **Integrated & Verified** | `test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle` |
| Phase 4 portfolio risk analytics | `agents/hermes/phase4_risk.py` | `phase4_cli.py`, `marcus.py`, `runtime.py`, `phase3_loop.py` | CLI-only (`SYS-DEF-03`) | **Integrated & Verified** | `test_sys_def_03_and_e2e_phase4_runtime_and_paper_lifecycle` |
