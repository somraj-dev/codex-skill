#!/usr/bin/env python3
"""Observability, Health Probes & Structured Logging for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Health status is strictly based on actual probes — never merely module imports.
Redacts credentials from all logs and diagnostic output.
"""

import json
import os
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import engine_registry  # noqa: E402
import integrations  # noqa: E402
import llm_runtime  # noqa: E402
import market_data  # noqa: E402
from nse_mcp_adapter import NSEMCPAdapter  # noqa: E402
from nse_mcp_health import probe_nse_mcp_health  # noqa: E402
from nse_mcp_models import redact_secrets  # noqa: E402
from research_memory import ResearchMemoryStore  # noqa: E402
from research_orchestrator import ResearchOrchestrator  # noqa: E402

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


class ObservabilityLogger(object):
    """Structured JSONL logger with secret redaction."""

    def __init__(self, base_dir="trader"):
        self.log_path = os.path.join(base_dir, "state", "marcus_phase9_2_logs.jsonl")

    def log(self, component, event, status="OK", duration_ms=0, failure_class=None, details=None):
        os.makedirs(os.path.dirname(self.log_path), exist_ok=True)
        rec = {
            "timestamp": _utc_iso(),
            "component": str(component),
            "event": redact_secrets(event),
            "status": str(status),
            "duration_ms": int(duration_ms),
            "failure_class": failure_class,
            "details": json.loads(redact_secrets(json.dumps(details or {}, default=str))),
        }
        with open(self.log_path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec

    def recent_logs(self, limit=25):
        if not os.path.isfile(self.log_path):
            return []
        rows = []
        with open(self.log_path, "r", encoding="utf-8") as fh:
            for line in fh:
                s = line.strip()
                if s:
                    try:
                        rows.append(json.loads(s))
                    except Exception:
                        continue
        return list(reversed(rows[-max(1, int(limit)):]))


def probe_all_health(base_dir="trader", permissions_path="agents/hermes/permissions.yaml", live_probe=False):
    """Run actual health probes across agents, MCP, providers, memory, and engines."""
    t0 = time.time()
    orch = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
    agents = orch.get_agent_statuses()

    mcp_adapter = NSEMCPAdapter(base_dir=base_dir)
    mcp_hc = probe_nse_mcp_health(mcp_adapter, live_probe=live_probe)

    mkt_reg = market_data.ProviderRegistry(base_dir=base_dir)
    prov_hc = mkt_reg.health_summary(live_probe=live_probe)

    mem = ResearchMemoryStore(base_dir=base_dir)
    try:
        mem_stats = mem.stats()
        mem_ok = True
    except Exception as exc:
        mem_stats = {"error": redact_secrets(str(exc))}
        mem_ok = False

    engines = engine_registry.list_engines(verify_cli=False)
    eng_ok_cnt = sum(1 for e in engines if e.get("exists"))

    hermes_st = integrations.probe_hermes_status()
    codex_st = integrations.probe_codex_status()
    llm_st = llm_runtime.probe_llm_providers() if live_probe else {"connected": False, "mode": "UNPROBED_FAST"}

    return {
        "checked_at": _utc_iso(),
        "duration_ms": int((time.time() - t0) * 1000),
        "overall_status": "OPERATIONAL" if (mem_ok and eng_ok_cnt == len(engines) and mcp_hc.get("ok")) else "DEGRADED",
        "agents": {"total": len(agents), "items": agents},
        "mcp": mcp_hc,
        "providers": prov_hc,
        "memory": {"ok": mem_ok, "stats": mem_stats},
        "engines": {"verified": eng_ok_cnt, "total": len(engines)},
        "integrations": {"hermes": hermes_st, "codex": codex_st, "llm": llm_st},
    }
