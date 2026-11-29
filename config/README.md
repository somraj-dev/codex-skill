# Configuration Templates — Somraj Codex Trading Skills

Runtime configuration lives in the gitignored `trader/` directory so personal
limits, account state, and user-agent strings are never committed to Git.

## Template Index (Canonical Locations)

| Purpose | Template Path | Runtime Destination |
| --- | --- | --- |
| Trading budget, risk limits & paper default | [`trader-budget/config.example.json`](../trader-budget/config.example.json) | `trader/config.json` |
| Portfolio weights example (13F top 5) | [`trader-budget/targets.example.json`](../trader-budget/targets.example.json) | Custom `--targets` JSON |
| Price, stop, target & flat-by alert rules | [`trader-alerts/alerts.example.json`](../trader-alerts/alerts.example.json) | `trader/alerts.json` |
| SEC EDGAR XBRL metrics output example | [`trader-analyst/metrics.example.json`](../trader-analyst/metrics.example.json) | `trader/metrics.json` |
| Codex CLI project sandbox & approval | [`.codex/config.toml`](../.codex/config.toml) | Loaded automatically by `codex` |
| Broker MCP server template (Alpaca / IBKR) | [`mcp/codex_mcp_example.toml`](../mcp/codex_mcp_example.toml) | `%USERPROFILE%\.codex\config.toml` |

## Quick Initialization (Windows PowerShell)

```powershell
New-Item -ItemType Directory -Force trader | Out-Null
Copy-Item trader-budget/config.example.json trader/config.json
$env:SEC_USER_AGENT = "Your Name you@example.com"
```

Always keep `"paper": true` in `trader/config.json` until you have thoroughly
validated behavior on a paper account. Never put API keys or broker secrets in
`trader/config.json` or any committed file.
