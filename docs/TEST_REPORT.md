# Test Report — Somraj Day Trader (Codex CLI Edition)

**Date:** 2026-11-29
**Environment:** Windows (PowerShell), Python 3.14.3, OpenAI Codex CLI (`codex-cli 0.172.0`)
**Command:** `python -m unittest discover -s tests -v`
**Result:** **322 / 322 tests passed (0 failures, 0 errors, 0 skipped)** in `20.856s` (offline fixtures + mocked network transports)

---

## 1. Per-Module Test Breakdown

| Test Module | Tests Passed | Coverage Area |
| --- | --- | --- |
| `tests/test_alerts.py` | 30 | NYSE 2026-2027 calendar, DST, delayed quotes (Yahoo/Stooq), alert evaluation & re-arm |
| `tests/test_analyst.py` | 13 | SEC EDGAR XBRL facts, Q4 derivation, YoY growth, 8-K exhibits, lag/one-off flags |
| `tests/test_broker.py` | 18 | Codex MCP TOML config, SHA-256 fingerprinting, strict `"yes"` gate, flatten, FIFO lots |
| `tests/test_budget.py` | 31 | Position sizing across 4 caps, bracket order payload, 13F weights allocation |
| `tests/test_codex_migration.py` | 8 | Stdlib-only AST check, all 11 `--help` executions, `.codex/config.toml` & MCP TOML, `.gitignore`, invalid symbols, live/risk/yes safeguards, offline market error |
| `tests/test_entry.py` | 39 | 1m/5m completed-bar ORB & level triggers, volume filter, early close, `SKILL.md` alignment |
| `tests/test_exit.py` | 14 | `or-mid`/`or-low`/`price`/`pct`/`atr` stops, Decimal rounding, 0.05% spread check, `SKILL.md` alignment |
| `tests/test_news.py` | 17 | Yahoo RSS parsing, SEC 8-K Atom feed, dedup state, move % flagging |
| `tests/test_pelosi.py` | 16 | House Clerk ZIP/XML index, PTR PDF text parsing, options/owner/delay calculation |
| `tests/test_repo.py` | 9 | `.agents/skills/` frontmatter + `openai.yaml` + script path resolution, root Codex structure, safety rules, `AGENTS.md`, `README.md`/`LICENSE` attribution, Python 3.8 compatibility |
| `tests/test_risk.py` | 43 | Symbol/asset/format checks, max loss, daily loss, R:R, entry window, PDT guard, exit allowance |
| `tests/test_scanner.py` | 36 | Nasdaq Trader universe filters, daily setups, 2-stage ORB scan, backoff/fallback |
| `tests/test_timemachine.py` | 48 | 10,000-path seeded Monte Carlo, historical ORB replay, fan chart, `--slippage-bps` & `--commission` transaction costs |
| **Total** | **322** | **All 11 skills + Codex migration + safety safeguards** |

---

## 2. Additional CLI & Configuration Validations

- **Codex CLI Strict Config Validation:** `codex --strict-config --help` exited `0`; Python `tomllib.load` parsed `.codex/config.toml` and `mcp/codex_mcp_example.toml` cleanly.
- **Zero External Dependencies:** AST inspection across all 11 Python engines verified every `import` belongs to `sys.stdlib_module_names`.
- **Subprocess Execution (`--help`):** All 11 scripts (`scan.py`, `news.py`, `alerts.py`, `facts.py`, `entry.py`, `exit.py`, `timemachine.py`, `size.py`, `check.py`, `ptr.py`, `ticket.py`) exited `0` via `subprocess.run([sys.executable, path, "--help"])`.
- **Secret Scan:** Regex scan across `.py`, `.md`, `.toml`, `.yaml`, and `.json` files found `0` committed API keys or tokens.

---

## 3. External Integration Prerequisites (Not Executed Offline)

Live end-to-end execution against external servers depends on user environment setup:
- **SEC EDGAR (`$trader-news`, `$trader-analyst`):** Requires `SEC_USER_AGENT` env var or `"sec_user_agent"` in `trader/config.json`.
- **Alpaca MCP (`$trader-broker`):** Requires `uv`/`uvx`, `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, and copying `[mcp_servers.alpaca]` from `mcp/codex_mcp_example.toml` to `%USERPROFILE%\.codex\config.toml`.
- **Interactive Brokers MCP:** Requires IBKR account + `codex mcp login ibkr`.
- **TradingView MCP:** Not included upstream; optional third-party prerequisites documented in `mcp/README.md`.
- **Poppler `pdftotext` (`$trader-pelosi`):** Optional on Windows (`winget install oschwartz10612.Poppler`); PDFs are saved locally even without it.
