# Migration Audit: Claude Code Skills -> OpenAI Codex CLI

**Upstream Repository:** `https://github.com/Jakeschincariol/day-trader-skill` (commit `3d0f4ef`, MIT License, Copyright (c) 2026 Jake Schincariol)
**Target Project:** **Somraj Day Trader — Codex CLI Edition** (`https://github.com/somraj-dev/somraj-day-trader`)
**Audit Date:** 2026-11-29

---

## 1. Repository Inventory (Pre-Migration Baseline)

The upstream repository contains **11 skill directories**, a Claude plugin manifest directory, documentation, license, and an offline `unittest` suite with real-data fixtures:

| Path | Role | Notes |
| --- | --- | --- |
| `.claude-plugin/plugin.json` | Claude Code plugin manifest | Namespaced plugin metadata pointing `"skills": "./"` |
| `.claude-plugin/marketplace.json` | Claude Code marketplace manifest | Claude marketplace schema (`anthropic.com/claude-code/marketplace.schema.json`) |
| `LICENSE` | MIT License | Copyright (c) 2026 Jake Schincariol (must be preserved) |
| `README.md` | Project documentation | Claude-centric install (`/plugin marketplace add`, `~/.claude/skills/`) |
| `trader-scanner/scan.py`, `SKILL.md` | Chart scanner (universe, daily, ORB) | 1,083 lines Python; Nasdaq Trader + Yahoo Finance |
| `trader-news/news.py`, `SKILL.md` | Breaking news & SEC 8-K monitor | 546 lines Python; Yahoo RSS/chart + SEC EDGAR Atom |
| `trader-alerts/alerts.py`, `SKILL.md`, `alerts.example.json` | NYSE clock, quotes, price/time alerts | 787 lines Python; Yahoo chart + Stooq CSV |
| `trader-analyst/facts.py`, `SKILL.md`, `metrics.example.json` | SEC XBRL financial facts & 8-K/10-Q | 548 lines Python; SEC EDGAR XBRL API |
| `trader-entry/entry.py`, `SKILL.md` | Intraday bar-by-bar entry signal timer | 960 lines Python; Yahoo 1m/5m bars |
| `trader-exit/exit.py`, `SKILL.md` | Pre-trade stop/target exit planner | 735 lines Python; Decimal pricing + ATR option |
| `trader-timemachine/timemachine.py`, `SKILL.md` | 10,000-path Monte Carlo + historical replay | 956 lines Python; deterministic seeded simulation |
| `trader-budget/size.py`, `SKILL.md`, `config.example.json`, `targets.example.json` | Position sizing & 13F weights allocator | 881 lines Python; Alpaca bracket order payload generator |
| `trader-risk/check.py`, `SKILL.md` | Pre-trade risk gate (PASS/BLOCK + fingerprint) | 819 lines Python; enforces loss, size, window, PDT, cash |
| `trader-pelosi/ptr.py`, `SKILL.md` | House Clerk PTR congressional disclosure tracker | 566 lines Python; ZIP/XML/PDF parsing (`pdftotext` optional) |
| `trader-broker/ticket.py`, `SKILL.md`, `claude_desktop_config.example.json` | Order ticket approval, logging, flatten builder | 720 lines Python; never calls broker API directly |
| `tests/*.py` & `tests/fixtures/` | Offline test suite | 315 `unittest` cases across 12 test files |

---

## 2. Python Scripts & Dependencies Audit

- **Dependencies:** All 11 Python scripts use **Python 3.8+ standard library only** (`urllib.request`, `json`, `csv`, `gzip`, `xml.etree.ElementTree`, `zipfile`, `decimal`, `hashlib`, `argparse`, `datetime`, `re`, `random`, `statistics`). Zero third-party `pip` packages are required at runtime.
- **Python 3.8 Compatibility:** `tests/test_repo.py` enforces compatibility with Python 3.8+ (no `zoneinfo`, no PEP 585 `list[...]`/`dict[...]`/`tuple[...]` annotations, no `match` statements, no `.removeprefix()`/`.removesuffix()`).
- **Timezone & Windows Compatibility:**
  - All 11 scripts compute US/Eastern DST transitions directly in code (`eastern_offset`) without relying on OS tzdata or `zoneinfo`.
  - All `open()` calls across all 11 scripts explicitly pass `encoding="utf-8"`.
  - **Gap:** All CLI examples in `SKILL.md` and `README.md` use `python3` and Unix shell syntax (`cp -r`, `brew install poppler`, `~/Library/Application Support/Claude/`). On Windows PowerShell, `python` is standard and `python3` may not resolve or may open Microsoft Store stub.
  - **Gap:** `trader-pelosi/ptr.py` uses optional `pdftotext` (Poppler). Error/help text suggested `brew install poppler` (macOS-only) and `"Claude can open it"`.
- **Network Endpoints & User-Agent Strings:**
  - Yahoo Finance (`query2.finance.yahoo.com` / `query1.finance.yahoo.com`), Yahoo RSS (`feeds.finance.yahoo.com`), Nasdaq Trader (`nasdaqtrader.com/dynamic/SymDir/`), Stooq (`stooq.com`), SEC EDGAR (`www.sec.gov`, `data.sec.gov`), US House Clerk (`disclosures-clerk.house.gov`).
  - Seven scripts (`alerts.py`, `entry.py`, `exit.py`, `news.py`, `ptr.py`, `scan.py`, `timemachine.py`) hardcode `UA` with `day-trader-skill/2.0; +https://github.com/Jakeschincariol/day-trader-skill`.
  - SEC tools (`facts.py`, `news.py`) require a user-supplied `SEC_USER_AGENT` env var or `sec_user_agent` in `trader/config.json`.

---

## 3. Claude-Specific References, Commands & Assumptions Found

1. **Plugin & Directory Layout:**
   - `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` are Claude Code plugin manifests.
   - Skills are placed at root folders `trader-*/SKILL.md` rather than Codex CLI's `.agents/skills/<skill-name>/SKILL.md`.
2. **Frontmatter & Skill Variables:**
   - All 11 `SKILL.md` files use `argument-hint` (Claude Code slash-command hint).
   - All 11 `SKILL.md` files reference `${CLAUDE_SKILL_DIR}` to invoke scripts and `/trader-*` slash commands for cross-skill handoffs.
3. **Claude-Specific Runtime Features:**
   - `/loop 15m /trader-news`, `/loop 1h`, and Claude scheduled tasks (`trader-news`, `trader-entry`, `trader-alerts`, `trader-pelosi`).
   - Claude Desktop / Claude Code permission UI instructions: `Customize > Connectors > tool permissions`, `"Needs approval"`, `"Allow once / Deny"` card, `.claude/settings.json` `"permissions": {"ask": [...]}`.
   - `trader-broker/claude_desktop_config.example.json` configures `alpaca-mcp-server` using Claude Desktop's JSON format (`mcpServers`).
   - `trader-broker/ticket.py` prints `"Claude will call place_stock_order"`, `"Claude drafts this with the Interactive Brokers connector"`, `"Claude's own card then asks again: Allow once places it, Deny stops it."`, and `"Claude's card shows Allow once / Deny"`.
   - `trader-pelosi/ptr.py` prints `"(Claude can open it)"` when `pdftotext` is unavailable.
   - `trader-broker/SKILL.md` references Claude's hosted connector directory (`claude.ai/directory/interactive-brokers`).

---

## 4. MCP Integrations Audit

- **Alpaca MCP Server (`alpacahq/alpaca-mcp-server`):** Documented via `trader-broker/claude_desktop_config.example.json` using `uvx alpaca-mcp-server` with `ALPACA_API_KEY`, `ALPACA_SECRET_KEY`, `ALPACA_PAPER_TRADE="true"`, `ALPACA_TOOLSETS="account,trading,stock-data"`. Must be migrated to Codex CLI TOML format (`[mcp_servers.alpaca]` in `.codex/config.toml` / `mcp/` examples) with environment-variable guidance and explicit approval gates.
- **Interactive Brokers (IBKR):** Referenced as a remote MCP server (`https://api.ibkr.com/v1/api/mcp`) via Claude's connector directory. In Codex CLI, remote HTTP MCP servers require explicit `[mcp_servers.ibkr]` configuration and IBKR account authentication/OAuth support; must be documented accurately as an external prerequisite without fabricating credentials or unsupported flows.
- **TradingView MCP:** **Does NOT exist** in the upstream repository. No TradingView scripts, MCP configs, or API calls are present anywhere in the codebase. Per migration rules, requirements for optional TradingView MCP integration (market data, chart analysis, indicators, watchlists) will be documented in `mcp/README.md` without fabricating a fake server.

---

## 5. Missing Configuration, Gaps & Safety Audit

1. **Missing `.gitignore`:** No `.gitignore` exists in the repo. Runtime artifacts under `trader/` (`trader/config.json`, `trader/portfolio.json`, `trader/orders.json`, `trader/state/*.json`, `trader/state/ptr-pdfs/`), Python bytecode (`__pycache__/`, `*.pyc`), `.env` files, and local Codex overrides could accidentally be committed.
2. **Missing `AGENTS.md` and `.codex/config.toml`:** Codex CLI relies on root `AGENTS.md` for project instructions and `.codex/config.toml` for sandbox, approval policy, and MCP configuration.
3. **Backtesting Transaction Costs & Slippage:** `trader-timemachine/timemachine.py` replays 5-minute bars accurately against a deterministic seed (`seed=19`), but does not currently support optional slippage (bps) or commission parameters. Adding optional `--slippage-bps` and `--commission` flags (defaulting to `0` so deterministic defaults remain unchanged) brings backtesting in line with trading safety requirements.
4. **Symbol & Order Validation:** `trader-risk/check.py`, `trader-budget/size.py`, `trader-exit/exit.py`, and `trader-broker/ticket.py` enforce symbol regex (`^[A-Z]{1,5}([.\-][A-Z]{1,2})?$`), bracket validation, stop-loss placement, reward:risk checks, `paper: true` default, and strict word-for-word `"yes"` confirmation with order fingerprinting. Output messaging in `ticket.py` needs to reflect Codex CLI rather than Claude Desktop.
5. **Baseline Test Suite:** Running `python -m unittest discover -s tests -v` prior to edits passes **315 / 315** tests in 16.23s. `tests/test_repo.py`, `tests/test_entry.py`, `tests/test_exit.py`, `tests/test_broker.py`, `tests/test_alerts.py`, and `tests/test_timemachine.py` contain upstream Claude/branding assertions that must be updated alongside the migration, plus new tests added for Codex migration and safety coverage.

---

## 6. Migration Plan Summary

1. Migrate all 11 skills into `.agents/skills/<skill-name>/SKILL.md` with Codex-compatible YAML frontmatter, relative script paths, Windows PowerShell + cross-platform commands, error handling, I/O contracts, and mandatory trading safety gates.
2. Preserve all 11 Python scripts in `trader-*/` with minimal, targeted Codex & safety updates (`ticket.py`, `ptr.py`, user-agent branding, optional `--slippage-bps` / `--commission` in `timemachine.py`).
3. Remove obsolete Claude-only manifests/configs (`.claude-plugin/`, `trader-broker/claude_desktop_config.example.json`, root `trader-*/SKILL.md`) once `.agents/skills/` and `mcp/` are in place.
4. Add root `AGENTS.md`, `.codex/config.toml` (validated with `codex --strict-config`), `mcp/README.md`, `mcp/codex_mcp_example.toml`, and `.gitignore`.
5. Update `README.md` to **Somraj Day Trader — Codex CLI Edition** (`https://github.com/somraj-dev/somraj-day-trader`), preserving MIT `LICENSE` and Jake Schincariol's original authorship credit.
6. Update and expand `tests/` to cover all migration and safety requirements, run the full suite, and publish `docs/TEST_REPORT.md`.
