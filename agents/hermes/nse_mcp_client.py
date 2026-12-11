#!/usr/bin/env python3
"""NSE MCP Client with Bounded Retries, Timeouts & Error Normalization.

Python 3.8+ standard-library only.
Supports both external stdio JSON-RPC 2.0 MCP servers (when configured) and
in-process MCP-compatible adapters. Enforces read-only tool permissions,
response validation, and credential redaction.
"""

import json
import subprocess
import time

from nse_mcp_models import redact_secrets, sanitize_untrusted_payload, utc_iso
from nse_mcp_registry import NSEMCPRegistry, is_tool_read_only_safe


class NSEMCPClientError(RuntimeError):
    """Normalized NSE MCP client error."""

    def __init__(self, code, message):
        super(NSEMCPClientError, self).__init__(redact_secrets(message))
        self.code = code
        self.message = redact_secrets(message)


class NSEMCPClient(object):
    """Transport-agnostic MCP client with discovery, retries, and safety checks."""

    def __init__(self, transport=None, timeout=10.0, max_retries=2, backoff_seconds=0.5):
        self.transport = transport
        self.timeout = float(timeout)
        self.max_retries = int(max_retries)
        self.backoff_seconds = float(backoff_seconds)
        self.connected = False
        self.registry = NSEMCPRegistry()
        self.last_error = None
        self.connected_at = None
        self.call_log = []

    def connect(self):
        if self.transport is None:
            self.connected = False
            self.last_error = "No MCP transport configured"
            return {"ok": False, "status": "DISCONNECTED", "error": self.last_error}
        try:
            if hasattr(self.transport, "connect"):
                res = self.transport.connect(timeout=self.timeout)
                if isinstance(res, dict) and not res.get("ok", True):
                    self.connected = False
                    self.last_error = redact_secrets(res.get("error") or "Connection failed")
                    return {"ok": False, "status": "DISCONNECTED", "error": self.last_error}
            tools = self._call_with_retry("tools/list", {})
            reg_res = self.registry.register_discovered_tools(tools.get("tools") if isinstance(tools, dict) else tools)
            self.connected = True
            self.connected_at = utc_iso()
            self.last_error = None
            return {
                "ok": True,
                "status": "CONNECTED",
                "connected_at": self.connected_at,
                "tools": reg_res["registered"],
                "blocked_tools": reg_res["blocked"],
            }
        except Exception as exc:
            self.connected = False
            self.last_error = redact_secrets(str(exc))
            return {"ok": False, "status": "DISCONNECTED", "error": self.last_error}

    def disconnect(self):
        if self.transport and hasattr(self.transport, "disconnect"):
            try:
                self.transport.disconnect()
            except Exception:
                pass
        self.connected = False
        return {"ok": True, "status": "DISCONNECTED"}

    def _call_with_retry(self, method, params):
        last_exc = None
        for attempt in range(self.max_retries + 1):
            try:
                raw = self.transport.request(method, params, timeout=self.timeout)
                if not isinstance(raw, dict):
                    raise NSEMCPClientError("INVALID_RESPONSE", "MCP response must be a JSON object")
                if raw.get("error"):
                    err = raw["error"]
                    msg = err.get("message") if isinstance(err, dict) else str(err)
                    code = err.get("code", "MCP_ERROR") if isinstance(err, dict) else "MCP_ERROR"
                    raise NSEMCPClientError(str(code), str(msg))
                return raw.get("result", raw)
            except NSEMCPClientError as exc:
                last_exc = exc
                # Do not retry permission/auth/invalid-symbol errors
                if exc.code in ("PERMISSION_DENIED", "AUTH_FAILED", "INVALID_SYMBOL", "UNSUPPORTED"):
                    raise
            except Exception as exc:
                last_exc = NSEMCPClientError("TRANSPORT_ERROR", str(exc))
            if attempt < self.max_retries:
                time.sleep(self.backoff_seconds * (2 ** attempt))
        raise last_exc

    def call_tool(self, tool_name, arguments=None):
        if not is_tool_read_only_safe(tool_name):
            return {"ok": False, "status": "PERMISSION_DENIED", "error": "Tool '{0}' is blocked by read-only policy.".format(tool_name)}
        if not self.connected:
            conn = self.connect()
            if not conn.get("ok"):
                return {"ok": False, "status": "DISCONNECTED", "error": conn.get("error")}
        ok, err = self.registry.validate_arguments(tool_name, arguments)
        if not ok:
            return {"ok": False, "status": "UNSUPPORTED" if "not supported" in err else "INVALID_ARGUMENTS", "error": err}
        t0 = time.time()
        try:
            res = self._call_with_retry("tools/call", {"name": tool_name, "arguments": arguments or {}})
            clean = sanitize_untrusted_payload(res)
            self.call_log.append({
                "tool": tool_name,
                "ok": True,
                "duration_ms": int((time.time() - t0) * 1000),
                "timestamp": utc_iso(),
            })
            return {"ok": True, "result": clean}
        except NSEMCPClientError as exc:
            self.last_error = exc.message
            self.call_log.append({
                "tool": tool_name,
                "ok": False,
                "code": exc.code,
                "error": exc.message,
                "duration_ms": int((time.time() - t0) * 1000),
                "timestamp": utc_iso(),
            })
            return {"ok": False, "status": exc.code, "error": exc.message}


class StdioMCPTransport(object):
    """JSON-RPC 2.0 over stdio subprocess transport for external MCP servers."""

    def __init__(self, command, args=None, env=None):
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self._proc = None
        self._req_id = 0

    def connect(self, timeout=10.0):
        import os
        merged_env = dict(os.environ)
        merged_env.update(self.env)
        self._proc = subprocess.Popen(
            [self.command] + self.args,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=merged_env,
        )
        return {"ok": True}

    def disconnect(self):
        if self._proc is not None:
            try:
                self._proc.terminate()
            except Exception:
                pass
            self._proc = None

    def request(self, method, params, timeout=10.0):
        if self._proc is None or self._proc.poll() is not None:
            raise NSEMCPClientError("DISCONNECTED", "MCP stdio process is not running")
        self._req_id += 1
        payload = {"jsonrpc": "2.0", "id": self._req_id, "method": method, "params": params or {}}
        self._proc.stdin.write(json.dumps(payload) + "\n")
        self._proc.stdin.flush()
        line = self._proc.stdout.readline()
        if not line:
            raise NSEMCPClientError("DISCONNECTED", "Empty response from MCP server")
        return json.loads(line)
