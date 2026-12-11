# MARCUS — FEATURE INVENTORY (PHASES 1–5)

| ID | Phase | Feature | Source Files | Integration / Consumers | Status |
|---|---|---|---|---|---|
| F-00 | Orig | 18 Root Trading Engines | `trader-*/*.py` | 8 wired in `runtime.py`; 1 (`nse.scan`) in `bus.py`; 9 standalone Codex skills | `PARTIALLY VERIFIED` |
| F-01 | P1 | Quant Terminal REPL & Session Recovery | `agents/hermes/marcus.py`, `session.py` | Central user entrypoint | `VERIFIED` |
| F-02 | P1 | Natural-Language Intent Router | `agents/hermes/nl_router.py` | Called by `marcus.py` shell | `VERIFIED` |
| F-03 | P1 | Portfolio/Journal/Risk Intelligence Views | `agents/hermes/intelligence.py` | Called by `marcus.py`, `runtime.py` | `VERIFIED` |
| F-04 | P2 | Policy-Guarded File-Locked Task Bus | `agents/hermes/bus.py`, `runner.py` | Used by `runtime.py`, `phase3_loop.py`, `marcus.py` | `VERIFIED` |
| F-05 | P2 | Agent Registry & 7 Logical Agent Roles | `agents/hermes/registry.py`, `runtime.py` | Orchestrated by `runtime.py` | `VERIFIED` |
| F-06 | P2 | Codex & Hermes External CLI Bridge | `agents/hermes/integrations.py`, `hermes_bridge.py` | Probed by `marcus.py system` (Codex `CONNECTED`, Hermes `AVAILABLE`) | `PARTIALLY VERIFIED` |
| F-07 | P2 | Persistent Memory & Artifact Lineage | `agents/hermes/memory.py` | Used by `runtime.py`, `marcus.py` | `VERIFIED` |
| F-08 | P3 | Autonomous Strategy Discovery & Generation | `agents/hermes/phase3_discovery.py` | Used by `phase3_loop.py`, `marcus.py` | `VERIFIED` |
| F-09 | P3 | Walk-Forward & Parameter Optimization | `agents/hermes/phase3_validation.py` | Used by `phase3_loop.py`, `phase3_robustness.py` | `VERIFIED` |
| F-10 | P3 | Robustness Gates & Tournament Selection | `agents/hermes/phase3_robustness.py` | Used by `phase3_loop.py` | `VERIFIED` |
| F-11 | P3 | Paper-Candidate Store & Research Loop | `agents/hermes/phase3_memory.py`, `phase3_loop.py` | Used by `marcus.py` | `VERIFIED` |
| F-12 | P4 | Temporal Block Bootstrap (MBB/CBB/SB) | `agents/hermes/phase4_bootstrap.py` | Used by `phase4_portfolio_research.py`, `phase4_risk.py`, `phase4_cli.py` | `VERIFIED` |
| F-13 | P4 | Multi-Asset Portfolio Research | `agents/hermes/phase4_portfolio_research.py` | Used by `phase4_regime.py`, `phase4_risk.py`, `phase4_cli.py` | `VERIFIED` |
| F-14 | P4 | Causal Market Regime Intelligence | `agents/hermes/phase4_regime.py` | Used by `phase4_risk.py`, `phase4_cli.py` | `VERIFIED` |
| F-15 | P4 | Portfolio Risk & Scenario Research | `agents/hermes/phase4_risk.py` | Used by `phase4_cli.py` | `VERIFIED` |
| F-16 | P4 | Phase 4 CLI Commands | `agents/hermes/phase4_cli.py`, `marcus.py` | Invoked via `marcus.py` CLI & `/<cmd>` shell | `VERIFIED` |
| F-17 | P5 | Isolated Paper Fill & Ledger Simulator | `agents/hermes/paper_sim.py` | Used by `runtime.py`, `orchestrator.py` (long-only market fills; no short entries/partial fills/working-order progression) | `PARTIALLY VERIFIED` |
| F-18 | P5 | Pre-Freeze Autonomous Orchestrator | `agents/hermes/orchestrator.py` | Used by `monitor_loop.py`; not wired into `marcus.py` | `STANDALONE` |
| F-19 | P5 | Scheduled Monitor Loop & Telemetry | `agents/hermes/monitor_loop.py` | Standalone CLI; not wired into `marcus.py` | `STANDALONE` |

**Counts Summary:** 20 inventoried features (1 original group + 19 Phase 1–5 features): **15 `VERIFIED`**, **3 `PARTIALLY VERIFIED`** (`F-00`, `F-06`, `F-17`), **2 `STANDALONE`** (`F-18`, `F-19`), **0 `BROKEN`**, **0 `PLACEHOLDER`**, **0 `NOT IMPLEMENTED`**, **0 `NOT VERIFIED`**.
