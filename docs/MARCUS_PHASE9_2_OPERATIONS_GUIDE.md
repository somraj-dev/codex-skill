# MARCUS Phase 9.2 — Operations Guide

## New & Extended Commands
- **Research Memory:** `/memory`, `/memory search <query>`, `/memory show <id>`, `/memory recent`, `/memory stats`
- **Multi-Agent Research:** `/agents`, `/agents status`, `/tasks`, `/tasks show <id>`, `/research <objective>`, `/research status <id>`, `/research history`
- **NSE MCP Connector:** `/nse`, `/nse status`, `/nse indices`, `/nse quote <SYM>`, `/nse history <SYM>`, `/nse sectors`, `/nse instruments`, `/nse providers` (plus truthful `UNSUPPORTED_BY_PROVIDER` for `/nse breadth`, `/nse announcements`, `/nse corporate-actions`, `/nse fno`, `/nse option-chain` when using the internal delayed adapter)
- **Market Intelligence:** `/monitor`, `/monitor start`, `/monitor stop`, `/alerts`, `/alerts recent`, `/alerts configure`
- **Strategy Discovery:** `/discover [objective]`, `/strategies`, `/strategies show <id>`, `/experiments`, `/experiments show <id>`
- **Portfolio & Risk:** `/portfolio`, `/portfolio risk`, `/portfolio exposure`, `/portfolio correlation`, `/portfolio stress`, `/risk report`
- **Observability:** `/intelligence`, `/health [agents|mcp|providers|memory|engines]`, `/diagnostics`, `/logs`

## Optional External NSE MCP Configuration
To connect an authorized external stdio MCP server (e.g., `zerodha/kite-mcp-server` with `KITE_API_KEY` set in env):
```powershell
$env:MARCUS_NSE_MCP_CMD = "npx @zerodha/kite-mcp-server"
```
Without `MARCUS_NSE_MCP_CMD`, MARCUS uses `nse_mcp_internal_adapter` (delayed public Yahoo Finance + NSE IST calendar, read-only).
