# Changelog

All notable changes to **Somraj Codex Trading Skills** (`https://github.com/somraj-dev/codex-skill`) are documented in this file.

## [2.0.0-codex] - 2026-11-29

### Added
- Migrated all 11 day-trading skills to official OpenAI Codex CLI layout under `.agents/skills/<skill-name>/SKILL.md` with `agents/openai.yaml` metadata.
- Added root `AGENTS.md`, project-scoped `.codex/config.toml` (`approval_policy = "on-request"`, `sandbox_mode = "workspace-write"`), and `.gitignore`.
- Added `mcp/README.md` and `mcp/codex_mcp_example.toml` for Alpaca paper MCP and IBKR MCP setup, plus documented TradingView integration prerequisites.
- Added `config/README.md`, `scripts/verify_codex_setup.py`, `requirements.txt`, `docs/MIGRATION_AUDIT.md`, `docs/TEST_REPORT.md`, and `docs/FINAL_MIGRATION_REPORT.md`.
- Added optional `--slippage-bps` and `--commission` transaction cost modeling to `trader-timemachine/timemachine.py`.
- Added `tests/test_codex_migration.py` validating stdlib-only imports, `--help` CLI execution, TOML configs, invalid symbol rejection, and order confirmation safeguards.

### Changed
- Rebranded project to **Somraj Codex Trading Skills** (`somraj-dev/codex-skill`) while preserving original MIT `LICENSE` and upstream attribution to Jake Schincariol (`Jakeschincariol/day-trader-skill`).
- Updated `ticket.py`, `ptr.py`, `entry.py`, `exit.py`, `news.py`, `scan.py`, `alerts.py`, and `timemachine.py` for Codex CLI `$trader-*` skill references, Windows PowerShell usage, and ticker validation in `exit.py`.

### Removed
- Removed obsolete Claude Code-specific manifests and configs (`.claude-plugin/`, `trader-broker/claude_desktop_config.example.json`, and root `trader-*/SKILL.md` files).

## [2.0.0] - Upstream Baseline
- Original 11 day-trading skills by Jake Schincariol (`https://github.com/Jakeschincariol/day-trader-skill`, commit `3d0f4ef`, MIT License).
