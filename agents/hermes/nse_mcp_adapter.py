#!/usr/bin/env python3
"""NSE MCP Adapter for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Connects to an authorized external NSE MCP server when configured
(e.g., via MARCUS_NSE_MCP_CMD / zerodha kite-mcp-server), or falls back to
an internal MCP-compatible adapter over MARCUS's permitted delayed Yahoo
Finance + NSE IST calendar modules.

Explicitly discloses that the internal adapter is NOT an official NSE service.
"""

import os
import shlex
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
NSE_DIR = os.path.join(ROOT, "trader-nse-scanner")
for p in (HERE, NSE_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

from nse_mcp_client import NSEMCPClient, NSEMCPClientError, StdioMCPTransport  # noqa: E402
from nse_mcp_models import (  # noqa: E402
    normalize_indian_quote,
    utc_iso,
    validate_bars_series,
)

NSE_DEFAULT_INDICES = ("^NSEI", "^NSEBANK", "^CNXIT")
NSE_SECTOR_PROXIES = {
    "IT": ("TCS.NS", "INFY.NS", "WIPRO.NS"),
    "BANKING": ("HDFCBANK.NS", "ICICIBANK.NS", "SBIN.NS"),
    "ENERGY": ("RELIANCE.NS",),
    "AUTO": ("MARUTI.NS", "TATAMOTORS.NS"),
    "PHARMA": ("SUNPHARMA.NS",),
}

INTERNAL_ADAPTER_TOOLS = [
    {
        "name": "nse_get_quote",
        "description": "Get delayed NSE equity or index quote normalized to Indian market schema.",
        "inputSchema": {"type": "object", "properties": {"symbol": {"type": "string"}}, "required": ["symbol"]},
    },
    {
        "name": "nse_get_indices",
        "description": "Get NIFTY 50, Bank NIFTY, and NIFTY IT delayed index quotes.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "nse_get_history",
        "description": "Get historical OHLCV bars for an NSE symbol with validation.",
        "inputSchema": {
            "type": "object",
            "properties": {"symbol": {"type": "string"}, "range": {"type": "string"}, "interval": {"type": "string"}},
            "required": ["symbol"],
        },
    },
    {
        "name": "nse_get_sectors",
        "description": "Get NSE sector performance proxy summary using constituent delayed quotes.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "nse_get_instruments",
        "description": "List known NSE equity & index instruments supported by the adapter.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "nse_market_status",
        "description": "Get NSE trading session status and 2026 holiday calendar (IST).",
        "inputSchema": {"type": "object", "properties": {}},
    },
]


def _normalize_nse_symbol(symbol):
    s = str(symbol or "").strip().upper()
    aliases = {
        "NIFTY": "^NSEI",
        "NIFTY50": "^NSEI",
        "NIFTY 50": "^NSEI",
        "BANKNIFTY": "^NSEBANK",
        "BANK NIFTY": "^NSEBANK",
        "NIFTYIT": "^CNXIT",
    }
    if s in aliases:
        return aliases[s]
    if s.startswith("^") or s.endswith(".NS") or s.endswith(".BO"):
        return s
    return s + ".NS"


class InternalNSEAdapterTransport(object):
    """In-process MCP-compatible transport backed by YahooFinanceProvider & nse_market."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir
        self._yahoo = None

    def _get_yahoo(self):
        if self._yahoo is None:
            import market_data
            self._yahoo = market_data.YahooFinanceProvider()
        return self._yahoo

    def connect(self, timeout=10.0):
        return {"ok": True}

    def disconnect(self):
        return {"ok": True}

    def request(self, method, params, timeout=10.0):
        if method == "tools/list":
            return {"jsonrpc": "2.0", "result": {"tools": list(INTERNAL_ADAPTER_TOOLS)}}
        if method != "tools/call":
            return {"jsonrpc": "2.0", "error": {"code": "METHOD_NOT_FOUND", "message": "Unsupported method: {0}".format(method)}}

        name = (params or {}).get("name")
        args = (params or {}).get("arguments") or {}
        if name == "nse_market_status":
            try:
                import nse_market
                st = nse_market.market_status()
            except Exception as exc:
                st = {"is_open": False, "state": "UNKNOWN", "error": str(exc)}
            return {"jsonrpc": "2.0", "result": {"market_status": st, "provider": "nse_mcp_internal_adapter", "is_official_nse": False}}

        if name == "nse_get_instruments":
            instruments = []
            for sec, syms in NSE_SECTOR_PROXIES.items():
                for sym in syms:
                    instruments.append({"symbol": sym, "exchange": "NSE", "instrument_type": "EQUITY", "sector": sec, "currency": "INR"})
            for idx in NSE_DEFAULT_INDICES:
                instruments.append({"symbol": idx, "exchange": "NSE", "instrument_type": "INDEX", "sector": "INDEX", "currency": "INR"})
            return {"jsonrpc": "2.0", "result": {"instruments": instruments, "provider": "nse_mcp_internal_adapter", "is_official_nse": False}}

        yh = self._get_yahoo()
        if name == "nse_get_quote":
            raw_sym = args.get("symbol", "")
            nsym = _normalize_nse_symbol(raw_sym)
            q = yh.get_quote(nsym)
            if not q.get("ok"):
                return {"jsonrpc": "2.0", "error": {"code": "PROVIDER_ERROR", "message": q.get("error") or "Quote unavailable"}}
            norm = normalize_indian_quote(
                symbol=nsym,
                price=q.get("price"),
                provider="nse_mcp_internal_adapter",
                source="yahoo_finance_delayed",
                exchange="NSE",
                instrument_type="INDEX" if nsym.startswith("^") else "EQUITY",
                timestamp=q.get("timestamp"),
                open_px=q.get("open"),
                high_px=q.get("high"),
                low_px=q.get("low"),
                close_px=q.get("close"),
                volume=q.get("volume"),
                currency="INR",
                delay_note="Delayed public Yahoo Finance feed via internal MCP-compatible adapter (not official NSE)",
                data_status=q.get("data_status", "DELAYED"),
            )
            norm["is_official_nse"] = False
            norm["change_pct"] = q.get("change_pct")
            return {"jsonrpc": "2.0", "result": norm}

        if name == "nse_get_indices":
            out = []
            for idx in NSE_DEFAULT_INDICES:
                q = yh.get_quote(idx)
                if q.get("ok"):
                    norm = normalize_indian_quote(
                        symbol=idx,
                        price=q.get("price"),
                        provider="nse_mcp_internal_adapter",
                        source="yahoo_finance_delayed",
                        exchange="NSE",
                        instrument_type="INDEX",
                        timestamp=q.get("timestamp"),
                        currency="INR",
                        delay_note="Delayed public Yahoo Finance feed (not official NSE)",
                        data_status=q.get("data_status", "DELAYED"),
                    )
                    norm["change_pct"] = q.get("change_pct")
                    out.append(norm)
                else:
                    out.append({"ok": False, "symbol": idx, "data_status": "DISCONNECTED", "error": q.get("error")})
            return {"jsonrpc": "2.0", "result": {"indices": out, "is_official_nse": False}}

        if name == "nse_get_history":
            nsym = _normalize_nse_symbol(args.get("symbol", ""))
            rng = args.get("range", "3mo")
            iv = args.get("interval", "1d")
            res = yh.get_historical_data(nsym, range_str=rng, interval=iv)
            if not res.get("ok"):
                return {"jsonrpc": "2.0", "error": {"code": "PROVIDER_ERROR", "message": res.get("error") or "History unavailable"}}
            val = validate_bars_series(res.get("bars") or [])
            return {
                "jsonrpc": "2.0",
                "result": {
                    "ok": True,
                    "symbol": nsym,
                    "exchange": "NSE",
                    "provider": "nse_mcp_internal_adapter",
                    "source": "yahoo_finance_delayed",
                    "is_official_nse": False,
                    "data_status": "HISTORICAL",
                    "validation": {k: v for k, v in val.items() if k != "clean_bars"},
                    "bars": val["clean_bars"],
                },
            }

        if name == "nse_get_sectors":
            sectors = []
            for sec_name, syms in NSE_SECTOR_PROXIES.items():
                chgs = []
                for s in syms:
                    q = yh.get_quote(s)
                    if q.get("ok") and q.get("change_pct") is not None:
                        chgs.append(float(q["change_pct"]))
                avg = round(sum(chgs) / len(chgs), 3) if chgs else None
                sectors.append({"sector": sec_name, "constituents": list(syms), "avg_change_pct": avg, "sampled": len(chgs)})
            return {"jsonrpc": "2.0", "result": {"sectors": sectors, "provider": "nse_mcp_internal_adapter", "is_official_nse": False, "data_status": "DELAYED"}}

        return {"jsonrpc": "2.0", "error": {"code": "UNSUPPORTED", "message": "Tool '{0}' not supported".format(name)}}


class NSEMCPAdapter(object):
    """High-level NSE MCP Adapter with external MCP or internal permitted fallback."""

    def __init__(self, base_dir="trader", transport=None, timeout=10.0):
        self.base_dir = base_dir
        ext_cmd = os.environ.get("MARCUS_NSE_MCP_CMD", "").strip()
        if transport is not None:
            self.mode = "custom_transport"
            self.is_official_nse = False
            self.provider_id = "nse_mcp_custom"
            self._transport = transport
        elif ext_cmd:
            parts = shlex.split(ext_cmd)
            self.mode = "external_mcp"
            self.is_official_nse = False
            self.provider_id = "nse_mcp_external"
            self._transport = StdioMCPTransport(parts[0], parts[1:])
        else:
            self.mode = "internal_adapter"
            self.is_official_nse = False
            self.provider_id = "nse_mcp_internal_adapter"
            self._transport = InternalNSEAdapterTransport(base_dir=base_dir)
        self.client = NSEMCPClient(transport=self._transport, timeout=timeout)

    def connect(self):
        return self.client.connect()

    def disconnect(self):
        return self.client.disconnect()

    def list_tools(self):
        if not self.client.connected:
            self.connect()
        return self.client.registry.list_tools()

    def list_blocked_tools(self):
        return self.client.registry.list_blocked()

    def _unsupported(self, capability):
        return {
            "ok": False,
            "status": "UNSUPPORTED_BY_PROVIDER",
            "capability": capability,
            "provider": self.provider_id,
            "mode": self.mode,
            "is_official_nse": self.is_official_nse,
            "error": "Capability '{0}' is not supported by {1} (never fabricated).".format(capability, self.provider_id),
            "checked_at": utc_iso(),
        }

    def get_quote(self, symbol):
        res = self.client.call_tool("nse_get_quote", {"symbol": symbol})
        if not res.get("ok"):
            return {"ok": False, "symbol": symbol, "data_status": "DISCONNECTED", "error": res.get("error"), "provider": self.provider_id}
        return res["result"]

    def get_indices(self):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_indices"):
            return self._unsupported("nse_get_indices")
        res = self.client.call_tool("nse_get_indices", {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_history(self, symbol, range_str="3mo", interval="1d"):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_history"):
            return self._unsupported("nse_get_history")
        res = self.client.call_tool("nse_get_history", {"symbol": symbol, "range": range_str, "interval": interval})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_sectors(self):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_sectors"):
            return self._unsupported("nse_get_sectors")
        res = self.client.call_tool("nse_get_sectors", {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_instruments(self):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_instruments"):
            return self._unsupported("nse_get_instruments")
        res = self.client.call_tool("nse_get_instruments", {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_market_status(self):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_market_status"):
            return self._unsupported("nse_market_status")
        res = self.client.call_tool("nse_market_status", {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_breadth(self):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_breadth"):
            return self._unsupported("nse_get_breadth")
        res = self.client.call_tool("nse_get_breadth", {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_announcements(self, symbol=None):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_announcements"):
            return self._unsupported("nse_get_announcements")
        res = self.client.call_tool("nse_get_announcements", {"symbol": symbol} if symbol else {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_corporate_actions(self, symbol=None):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_corporate_actions"):
            return self._unsupported("nse_get_corporate_actions")
        res = self.client.call_tool("nse_get_corporate_actions", {"symbol": symbol} if symbol else {})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}

    def get_option_chain(self, symbol="NIFTY"):
        if not self.client.connected:
            self.connect()
        if not self.client.registry.supports("nse_get_option_chain"):
            return self._unsupported("nse_get_option_chain")
        res = self.client.call_tool("nse_get_option_chain", {"symbol": symbol})
        return res["result"] if res.get("ok") else {"ok": False, "error": res.get("error")}
