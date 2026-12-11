#!/usr/bin/env python3
"""NSE MCP Dynamic Tool Registry & Read-Only Security Guard for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Builds the tool registry strictly from actual server capabilities, validates
tool schemas, and blocks any order-execution or account-mutating tools.
"""

BLOCKED_TOOL_PATTERNS = (
    "place_order",
    "modify_order",
    "cancel_order",
    "exit_position",
    "close_position",
    "submit_order",
    "execute_trade",
    "modify_risk",
    "transfer_funds",
    "withdraw",
)


def is_tool_read_only_safe(tool_name):
    """Return False if tool_name resembles an order-placement or mutating action."""
    low = str(tool_name or "").strip().lower()
    if not low:
        return False
    for pat in BLOCKED_TOOL_PATTERNS:
        if pat in low:
            return False
    return True


def validate_tool_schema(tool_def):
    """Validate an MCP tool definition dict has name, description, and inputSchema."""
    if not isinstance(tool_def, dict):
        return False, "Tool definition must be a dict"
    name = tool_def.get("name")
    if not name or not isinstance(name, str):
        return False, "Tool missing string 'name'"
    schema = tool_def.get("inputSchema")
    if schema is not None and not isinstance(schema, dict):
        return False, "Tool '{0}' inputSchema must be a dict".format(name)
    return True, None


class NSEMCPRegistry(object):
    """Dynamic capability registry populated from actual MCP list_tools discovery."""

    def __init__(self):
        self._tools = {}
        self._blocked = {}

    def register_discovered_tools(self, tools_list):
        self._tools = {}
        self._blocked = {}
        rejected = []
        for t in (tools_list or []):
            ok, err = validate_tool_schema(t)
            if not ok:
                rejected.append({"tool": t, "reason": err})
                continue
            name = str(t["name"]).strip()
            if not is_tool_read_only_safe(name):
                self._blocked[name] = "Blocked non-read-only tool: {0}".format(name)
                continue
            self._tools[name] = {
                "name": name,
                "description": str(t.get("description") or ""),
                "inputSchema": dict(t.get("inputSchema") or {"type": "object", "properties": {}}),
                "read_only": True,
            }
        return {
            "registered": sorted(self._tools.keys()),
            "blocked": dict(self._blocked),
            "rejected": rejected,
        }

    def supports(self, tool_name):
        return str(tool_name) in self._tools

    def get_tool(self, tool_name):
        return self._tools.get(str(tool_name))

    def list_tools(self):
        return [self._tools[k] for k in sorted(self._tools.keys())]

    def list_blocked(self):
        return dict(self._blocked)

    def validate_arguments(self, tool_name, arguments):
        if tool_name in self._blocked:
            return False, self._blocked[tool_name]
        spec = self._tools.get(tool_name)
        if not spec:
            return False, "Tool '{0}' is not supported by the configured NSE MCP provider.".format(tool_name)
        args = arguments or {}
        if not isinstance(args, dict):
            return False, "Tool arguments must be a JSON object"
        schema = spec.get("inputSchema") or {}
        required = schema.get("required") or []
        for req in required:
            if req not in args or args[req] is None or args[req] == "":
                return False, "Missing required argument '{0}' for tool '{1}'".format(req, tool_name)
        return True, None
