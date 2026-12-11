# MARCUS — FULL SYSTEM FORENSIC AUDIT

**Audit Type:** Independent End-to-End Forensic Technical Audit  
**Scope:** Phases 1–5 (`trader-*` engines, `agents/hermes/*`, `docs/*`, `tests/*`)  
**Mode:** Strictly Read-Only Investigation & Verification  
**Overall System Verdict:** `CONDITIONALLY ACCEPTED`

---

## 1. Executive Summary

MARCUS contains a strong, well-tested core of **18 standalone trading engines** (`trader-*`), a **Phase 1–2 multi-agent runtime & terminal shell** (`marcus.py`, `runtime.py`, `bus.py`, `session.py`, `nl_router.py`), a **Phase 3 autonomous strategy research pipeline** (`phase3_*.py`), and a **Phase 4 quantitative portfolio/regime/risk/CLI suite** (`phase4_*.py`). All **516 unique repository tests** (484 main + 32 NSE scanner) pass with zero failures.

However, end-to-end forensic tracing reveals **real integration boundaries and Phase 5 gaps** that prevent an unconditional `ACCEPTED` verdict:
1. **Phase 5 (`autonomous paper trading`) is not a completed formal phase:** There is no Phase 5 specification or freeze doc; `paper_sim.py` (labeled Phase 3) and `monitor_loop.py` (labeled Phase 5 in pre-freeze commit `9f96dcc`) exist, but `paper_sim.py` lacks short-side entry handling, partial-fill simulation, and working-order limit fill progression in `step_positions()`. `monitor_loop.py` and `orchestrator.py` are standalone scripts not wired into `marcus.py`.
2. **Phase 4 intelligence is not consumed by Phase 2/3 runtime or paper execution:** `phase4_bootstrap.py`, `phase4_portfolio_research.py`, `phase4_regime.py`, and `phase4_risk.py` integrate cleanly with each other and with `marcus.py` CLI (`phase4_cli.py`), but `runtime.py` and `phase3_loop.py` still use `phase3_robustness._bootstrap_trades` (i.i.d.) and single-symbol `trader-regime`/`trader-portfolio` rather than Phase 4 engines.
3. **10 of 18 root-level engines remain standalone skills:** `runtime.py` invokes 8 engines (`trader-data`, `trader-quant`, `trader-regime`, `trader-backtest`, `trader-budget`, `trader-risk`, `trader-portfolio`, `trader-journal` via `paper_sim`), while `trader-scanner`, `trader-news`, `trader-entry`, `trader-exit`, `trader-timemachine`, `trader-broker`, `trader-alerts`, `trader-analyst`, `trader-pelosi`, and `trader-nse-scanner` (allowlisted in `bus.py` only) are not orchestrated by `runtime.py`.

---

## 2. Phase-by-Phase Verdict

| Phase | Scope | Independent Verdict | Key Basis |
|---|---|---|---|
| Phase 1 | Terminal REPL, session recovery, NL router, intelligence views | `ACCEPTED` | `marcus.py`, `session.py`, `nl_router.py`, `intelligence.py`; 8/8 shell tests pass. |
| Phase 2 | Multi-agent runtime, task bus, Codex/Hermes bridge, registry | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `runtime.py`, `bus.py`, `registry.py`, `integrations.py`; Codex `CONNECTED`, Hermes `AVAILABLE` (`hermes doctor` timed out at 5s). |
| Phase 3 | Autonomous discovery, validation, walk-forward, robustness, candidate store | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `phase3_*.py`; i.i.d. bootstrap and single-symbol OHLCV limitations remain documented. |
| Phase 4 | Temporal bootstrap, portfolio research, causal regime, risk, CLI | `ACCEPTED WITH DOCUMENTED LIMITATIONS` | `phase4_*.py`; 67 focused tests + cross-component checks pass; 6 residual LOW findings preserved. |
| Phase 5 | Autonomous paper trading & continuous monitoring | `CONDITIONALLY ACCEPTED` | `paper_sim.py` + `monitor_loop.py` work for long-only market paper fills, but lack short entries, partial fills, working-order progression, and `marcus.py` CLI wiring. |

---

## 3. Architecture, Integration & Safety Assessment

- **Safety Boundaries (VERIFIED):** `agents/hermes/permissions.yaml` enforces `live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`. `trader-risk/check.py` remains the authoritative SHA-256 order-level gate, and `paper_sim.py` refuses execution if `config.json` has `paper: false` or if `risk.json` lacks a matching PASS fingerprint.
- **Test Baseline (VERIFIED):** 484 main tests (`58.462s`, exit `0`) + 32 NSE scanner tests (`0.009s`, exit `0`) = **516 unique passing tests**.
