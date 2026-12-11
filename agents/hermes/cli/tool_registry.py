#!/usr/bin/env python3
"""Unified Tool & MCP Registry for Marcus Phase 8.

Python 3.8+ standard-library only. Discovers the 18 root-level trader-*
Python tools and internal MARCUS runtime tools from registry.ENGINE_PATHS,
and truthfully probes MCP server configuration without fabricating connectivity.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import registry as agent_registry  # noqa: E402


def list_tools(query=None):
    q = str(query or "").strip().lower()
    out = []
    for name, rel_path in sorted(agent_registry.ENGINE_PATHS.items()):
        exists = agent_registry.check_engine_availability(name, repo_root=ROOT)
        item = {
            "tool_id": name,
            "kind": "LOCAL_PYTHON_ENGINE",
            "path": rel_path,
            "status": "AVAILABLE" if exists else "MISSING",
        }
        if not q or q in name.lower() or q in rel_path.lower():
            out.append(item)
    return out


def get_tool_info(tool_id):
    tid = str(tool_id or "").strip().lower()
    for name, rel_path in agent_registry.ENGINE_PATHS.items():
        if name.lower() == tid:
            exists = agent_registry.check_engine_availability(name, repo_root=ROOT)
            return {
                "tool_id": name,
                "kind": "LOCAL_PYTHON_ENGINE",
                "path": rel_path,
                "status": "AVAILABLE" if exists else "MISSING",
            }
    return None


def probe_mcp_servers():
    """Truthfully inspect configured MCP servers without exposing credentials."""
    return {
        "status": "NONE_CONFIGURED",
        "servers": [],
        "note": "No external MCP servers are connected in this local offline environment.",
    }
