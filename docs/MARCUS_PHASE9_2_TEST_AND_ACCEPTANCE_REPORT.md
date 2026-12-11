# MARCUS Phase 9.2 — Test and Acceptance Report

**Date:** 2026-12-11  
**Final Verdict:** **PHASE 9.2 ACCEPTED WITH DOCUMENTED LIMITATIONS**

---

## 1. Test Results by Category

| Suite / Category | Command | Result | Notes |
| --- | --- | --- | --- |
| **Phase 9.2 Suites (A, B, D, E, F)** | `python -m unittest discover -s tests -p "test_marcus_phase9_2_*.py" -v` | **11/11 PASS** (3.730s) | Covers research memory persistence/retrieval, 9-agent DAG orchestration + failure recovery, NSE MCP discovery/normalization/error handling, prompt-injection & read-only security, market monitoring, strategy discovery OOS, portfolio risk VaR/ES, research-to-paper pipeline, observability, and CLI/NL routing. |
| **Phase 9.1 Suites** | `python -m unittest discover -s tests -p "test_marcus_phase9_1_*.py" -v` | **12/12 PASS** (10.303s) | All Phase 9.1 checks intact. |
| **Repository & Python 3.8+ Compatibility** | `python -m unittest discover -s tests -p "test_repo.py" -v` | **9/9 PASS** (0.210s) | Python 3.8+ AST/syntax compatibility verified. |
| **NSE Scanner Suite** | `$env:PYTHONPATH="trader-nse-scanner"; python -m unittest discover -s trader-nse-scanner/tests -q` | **32/32 PASS** (0.022s) | All NSE scanner tests pass. |
| **Full Main Test Suite** | `python -m unittest discover -s tests` | **545/547 PASS, 2 PRE-EXISTING FAIL** (136.887s) | Zero Phase 9.2 regressions. The 2 failures (`test_03_parser_slash_direct_nl_and_errors`, `test_05_autocomplete_and_unknown_suggestions` in `tests/test_marcus_phase6a_stage1.py`) predate Phase 9.2 (expect `/market` subcommands `['hours', 'overview']` instead of Phase 7's `['global', 'india', 'us']`). |

---

## 2. Documented Limitations

1. **NSE MCP External Server:** No zero-credential official NSE MCP server exists. MARCUS uses `nse_mcp_internal_adapter` (delayed public Yahoo Finance + NSE IST calendar, `is_official_nse: false`) unless the user configures an authorized external MCP server via `MARCUS_NSE_MCP_CMD` (e.g., `zerodha/kite-mcp-server` with `KITE_API_KEY`).
2. **Unsupported Delayed Capabilities:** Live NSE F&O option chains, live market breadth, and live NSE corporate announcements return `UNSUPPORTED_BY_PROVIDER` under the internal adapter rather than fabricating data.
3. **External LLM Auth:** External LLM reasoning requires `hermes setup`, `codex login`, or `OPENAI_API_KEY`/`OPENROUTER_API_KEY`; without them, MARCUS operates deterministically and discloses `LOCAL_DETERMINISTIC`.
