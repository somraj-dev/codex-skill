# MARCUS — PHASE STATUS REGISTER

| Phase | Title | Status | Basis |
|---|---|---|---|
| Phase 1 | Quant Terminal Shell, Session, NL Router | `ACCEPTED` | `marcus.py`, `session.py`, `nl_router.py`, `intelligence.py`; 8/8 shell tests pass. |
| Phase 2 | Multi-Agent Runtime, Bus, Codex/Hermes Bridge | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `MARCUS_PHASE2_FREEZE.md`; Codex `CONNECTED`, Hermes `AVAILABLE` (`doctor` 5s timeout). |
| Phase 3 | Autonomous Strategy Research & Candidate Store | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `MARCUS_PHASE3_FREEZE.md`; i.i.d. bootstrap and single-symbol OHLCV limitations documented. |
| Phase 4 | Portfolio, Temporal Bootstrap, Regime, Risk & CLI | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `MARCUS_PHASE4_FREEZE.md`; 67 Phase 4 tests + cross-component checks pass; 6 residual LOW findings preserved. |
| Phase 5 | Autonomous Paper Trading & Monitoring | `CONDITIONALLY ACCEPTED` | `paper_sim.py` handles long-only market paper fills with SHA-256 risk enforcement, but lacks short entry accounting, working-order limit progression, partial fills, and `marcus.py` CLI wiring for `monitor_loop.py`. |
