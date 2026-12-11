# MARCUS Phase 9.2 — NSE MCP Server Due Diligence

**Date:** 2026-12-11  
**Status:** Completed  
**Decision:** Dual-mode integration — **Authorized External MCP (`zerodha/kite-mcp-server`, read-only) when credentialed** + **Internal MCP-Compatible Adapter (`nse_mcp_adapter.py`) over delayed public Yahoo Finance + NSE IST calendar as default fallback**.

---

## 1. Candidate Servers Evaluated

| Candidate | Ownership / Repo | Source / Data Feed | Auth / Credentials | License / Redistribution | Security & Anti-Bot Assessment | Verdict |
| --- | --- | --- | --- | --- | --- | --- |
| **Zerodha Kite MCP Server** | `zerodha/kite-mcp-server` (Official) | Zerodha Kite Connect API (authorized NSE/BSE broker feed) | `KITE_API_KEY`, `KITE_API_SECRET`, user OAuth session | Governed by Zerodha Kite Connect API terms (personal/registered app usage; no unauthorized redistribution) | Official vendor API; exposes both read and order-placement tools — **order tools MUST be blocked in MARCUS** | **APPROVED (when user configures credentials, read-only toolset only)** |
| **`nse-mcp`** | `manitgupta/nse-mcp` / `jugaad-py` (Community) | NSE public website endpoints (`nseindia.com`) | None (unofficial cookie session) | Community MIT code; NSE website ToS restricts automated scraping | Relies on unofficial NSE web endpoints & cookie simulation; prone to 403/anti-bot blocks | **REJECTED as uncredentialed default** |
| **`indian-market-mcp`** | `afthabvp/indian-market-mcp` (Community) | Scrapes NSE/BSE/MCX public pages & third-party sites | None / optional broker | Unclear exchange data redistribution rights | Broad surface area including broker hooks; unverified third-party dependencies | **REJECTED** |
| **`tapetide-mcp`** | `Tapetide-hq/nse-bse-indian-stock-market-data-mcp` (Community) | Third-party/public NSE-BSE endpoints | Hosted OAuth / API | Commercial/hosted terms | External hosted dependency & broad unverified tool surface | **REJECTED** |
| **`nse-bse-mcp`** | `bshada/nse-bse-mcp` (Community) | NSE/BSE public web scraping | None | Community code; NSE website ToS | Relies on unofficial scraping | **REJECTED** |

---

## 2. Compliance & Safety Determination

1. **No Anti-Bot Bypass:** MARCUS will not scrape `nseindia.com` or spoof browser cookies/headers to bypass NSE anti-bot protections.
2. **Read-Only Enforcement:** Even when connecting to an authorized external MCP server such as `zerodha/kite-mcp-server`, MARCUS's `nse_mcp_registry.py` enforces a strict read-only allowlist and blocks any order-placement, modification, cancellation, or account-mutation tool (`place_order`, `modify_order`, `cancel_order`, etc.).
3. **Truthful Internal Adapter Fallback:** Because no zero-credential official NSE MCP server exists, MARCUS provides an **internal MCP-compatible adapter** (`agents/hermes/nse_mcp_adapter.py`) backed by MARCUS's existing delayed public Yahoo Finance provider (`trader-data/data.py`) and NSE 2026 IST market calendar (`trader-nse-scanner/nse_market.py`).
4. **Explicit Disclosure:** The internal adapter explicitly reports `provider="nse_mcp_internal_adapter"`, `source="yahoo_finance_delayed"`, `data_status="DELAYED"` (or `"HISTORICAL"` / `"STALE"`), and `is_official_nse=False`. Unsupported capabilities (e.g., live F&O option chains, real-time OI, live NSE corporate announcements) are truthfully reported as unavailable by the configured provider rather than fabricated.
