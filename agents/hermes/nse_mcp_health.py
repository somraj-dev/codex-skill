#!/usr/bin/env python3
"""NSE MCP Health & Freshness Probe for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Never reports healthy merely because a module imported; performs actual
connection, tool discovery, and optional data freshness probes.
"""

import time

from nse_mcp_models import utc_iso


def probe_nse_mcp_health(adapter, live_probe=False):
    """Run truthful health check against an NSEMCPAdapter instance."""
    t0 = time.time()
    conn = adapter.connect()
    tools = adapter.list_tools()
    blocked = adapter.list_blocked_tools()
    probe_result = None
    freshness = "UNKNOWN"
    if live_probe and conn.get("ok"):
        q = adapter.get_quote("NIFTY")
        probe_result = {
            "symbol": "NIFTY",
            "ok": bool(q.get("ok")),
            "data_status": q.get("data_status"),
            "delay_seconds": q.get("delay_seconds"),
            "error": q.get("error"),
        }
        freshness = q.get("data_status", "UNKNOWN")

    latency_ms = int((time.time() - t0) * 1000)
    return {
        "component": "nse_mcp",
        "ok": bool(conn.get("ok")),
        "status": "CONNECTED" if conn.get("ok") else "DISCONNECTED",
        "mode": adapter.mode,
        "is_official_nse": adapter.is_official_nse,
        "provider": adapter.provider_id,
        "tools_count": len(tools),
        "tools": [t["name"] for t in tools],
        "blocked_tools": blocked,
        "freshness": freshness,
        "probe_result": probe_result,
        "latency_ms": latency_ms,
        "checked_at": utc_iso(),
        "error": conn.get("error"),
    }
