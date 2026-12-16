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


HEALTH_STATUSES = ("HEALTHY", "DEGRADED", "UNAVAILABLE", "NOT_CONFIGURED", "UNKNOWN")


def _make_health_item(component, status, evidence, explanation, checked_at=None):
    st = str(status).upper()
    if st not in HEALTH_STATUSES:
        st = "UNKNOWN"
    return {
        "component": str(component),
        "status": st,
        "timestamp": checked_at or _utc_iso(),
        "evidence": evidence if isinstance(evidence, dict) else {"detail": evidence},
        "explanation": str(explanation),
    }


def _check_atomic_write_and_lock(state_dir):
    try:
        os.makedirs(state_dir, exist_ok=True)
        probe_tmp = os.path.join(state_dir, ".health_atomic_probe.{0}.tmp".format(os.getpid()))
        probe_dst = os.path.join(state_dir, ".health_atomic_probe.{0}.json".format(os.getpid()))
        with open(probe_tmp, "w", encoding="utf-8") as fh:
            fh.write('{"probe":true}\n')
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(probe_tmp, probe_dst)
        if os.path.isfile(probe_dst):
            os.remove(probe_dst)
        return True, None
    except Exception as exc:
        return False, redact_secrets(str(exc))


def _count_skills(repo_root=None):
    root = repo_root or os.path.abspath(os.path.join(HERE, "..", ".."))
    skills_dir = os.path.join(root, ".agents", "skills")
    if not os.path.isdir(skills_dir):
        return 0, 0, []
    found = []
    valid = 0
    for name in sorted(os.listdir(skills_dir)):
        sdir = os.path.join(skills_dir, name)
        sfile = os.path.join(sdir, "SKILL.md")
        if os.path.isdir(sdir) and os.path.isfile(sfile):
            found.append(name)
            try:
                with open(sfile, "r", encoding="utf-8") as fh:
                    if fh.read(64).strip():
                        valid += 1
            except Exception:
                pass
    return len(found), valid, found


def _inspect_json_store(path):
    if not os.path.isfile(path):
        return {"exists": False, "readable": True, "count": 0, "data": None}
    try:
        with open(path, "r", encoding="utf-8") as fh:
            data = json.load(fh)
        count = len(data) if isinstance(data, (list, dict)) else 0
        return {"exists": True, "readable": True, "count": count, "data": data}
    except Exception as exc:
        return {"exists": True, "readable": False, "count": 0, "error": redact_secrets(str(exc)), "data": None}


def assess_system_health(
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    live_probe=False,
    full=False,
):
    """Deterministic Stage 6 unified system health assessment.

    Returns HEALTHY, DEGRADED, UNAVAILABLE, NOT_CONFIGURED, or UNKNOWN per
    subsystem with timestamps, evidence, and explanations. Never reports UNKNOWN
    as HEALTHY and never confuses module imports with operational health.
    """
    t0 = time.time()
    checked_at = _utc_iso()
    components = {}

    # 1. Core system
    required_mods = (
        "task_lifecycle",
        "hermes_supervisor",
        "market_data",
        "market_data_validation",
        "alert_manager",
        "market_monitor",
        "strategy_registry",
        "strategy_experiment",
        "strategy_evaluation",
        "research_pipeline",
        "paper_sim",
        "observability",
    )
    mod_errors = {}
    for m in required_mods:
        try:
            __import__(m)
        except Exception as exc:
            mod_errors[m] = redact_secrets(str(exc))

    perm_exists = os.path.isfile(permissions_path)
    state_dir = os.path.join(base_dir, "state")
    atomic_ok, atomic_err = _check_atomic_write_and_lock(state_dir)
    if not mod_errors and perm_exists and atomic_ok:
        core_status = "HEALTHY"
        core_expl = "Python runtime, 12 core modules, permissions file, and atomic state storage verified."
    elif mod_errors or not perm_exists:
        core_status = "UNAVAILABLE"
        core_expl = "Core module import or permissions configuration failure."
    else:
        core_status = "DEGRADED"
        core_expl = "State directory atomic write probe failed: {0}".format(atomic_err)

    components["core_system"] = _make_health_item(
        "core_system",
        core_status,
        {
            "python_version": sys.version.split()[0],
            "modules_checked": len(required_mods),
            "module_errors": mod_errors,
            "permissions_exists": perm_exists,
            "state_dir": state_dir,
            "atomic_write_ok": atomic_ok,
            "atomic_write_error": atomic_err,
        },
        core_expl,
        checked_at=checked_at,
    )

    # 2. Quantitative engines (18)
    engines = engine_registry.list_engines(verify_cli=bool(full))
    eng_total = len(engines)
    eng_exists = sum(1 for e in engines if e.get("exists"))
    eng_cli_ok = sum(1 for e in engines if e.get("cli_ok")) if full else None
    if eng_total == 0:
        eng_status = "UNAVAILABLE"
        eng_expl = "No quantitative engines registered."
    elif eng_exists == eng_total and (not full or eng_cli_ok == eng_total):
        eng_status = "HEALTHY"
        eng_expl = "All {0} registered quantitative engines exist{1}.".format(
            eng_total, " and passed CLI --help checks" if full else ""
        )
    else:
        eng_status = "DEGRADED"
        eng_expl = "{0}/{1} quantitative engines verified on disk.".format(eng_exists, eng_total)

    components["quantitative_engines"] = _make_health_item(
        "quantitative_engines",
        eng_status,
        {
            "total": eng_total,
            "exists_count": eng_exists,
            "cli_verified_count": eng_cli_ok,
            "full_check": bool(full),
        },
        eng_expl,
        checked_at=checked_at,
    )

    # 3. Agents (9) & Skills (34)
    orch = ResearchOrchestrator(base_dir=base_dir, permissions_path=permissions_path)
    agents = orch.get_agent_statuses()
    hermes_st = integrations.probe_hermes_status()
    codex_st = integrations.probe_codex_status()
    llm_st = llm_runtime.probe_llm_providers() if live_probe else {"connected": False, "mode": "UNPROBED_FAST"}
    skills_total, skills_valid, skill_names = _count_skills()

    hermes_state = str(hermes_st.get("state") or ("CONNECTED" if hermes_st.get("connected") else "UNAUTHENTICATED")).upper()
    codex_connected = bool(codex_st.get("connected"))
    if len(agents) >= 9 and skills_total >= 18 and skills_valid == skills_total and codex_connected:
        if hermes_st.get("connected"):
            ag_status = "HEALTHY"
            ag_expl = "9/9 specialist agents registered, {0} repo skills valid, Codex and Hermes connected.".format(skills_total)
        else:
            ag_status = "DEGRADED"
            ag_expl = (
                "9/9 specialist agents registered and {0}/{1} repo skills valid; "
                "Codex CLI connected, but Hermes CLI is {2}."
            ).format(skills_valid, skills_total, hermes_state)
    elif len(agents) == 0 or skills_total == 0:
        ag_status = "UNAVAILABLE"
        ag_expl = "Specialist agent registry or skills directory missing."
    else:
        ag_status = "DEGRADED"
        ag_expl = "Agents={0}, valid_skills={1}/{2}, codex_connected={3}, hermes={4}.".format(
            len(agents), skills_valid, skills_total, codex_connected, hermes_state
        )

    components["agents_and_skills"] = _make_health_item(
        "agents_and_skills",
        ag_status,
        {
            "registered_agents": len(agents),
            "skills_total": skills_total,
            "skills_valid": skills_valid,
            "hermes": {"installed": bool(hermes_st.get("installed", True)), "state": hermes_state, "connected": bool(hermes_st.get("connected"))},
            "codex": {"installed": bool(codex_st.get("installed", True)), "connected": codex_connected, "version": codex_st.get("version")},
            "llm_probe": llm_st,
            "sample_skills": skill_names[:10] if full else [],
        },
        ag_expl,
        checked_at=checked_at,
    )

    # 4. Market data & NSE MCP
    mcp_adapter = NSEMCPAdapter(base_dir=base_dir)
    mcp_hc = probe_nse_mcp_health(mcp_adapter, live_probe=live_probe)
    mkt_reg = market_data.ProviderRegistry(base_dir=base_dir)
    prov_hc = mkt_reg.health_summary(live_probe=live_probe)
    providers_map = prov_hc.get("providers") if isinstance(prov_hc.get("providers"), dict) else {}
    not_configured = [k for k, v in providers_map.items() if isinstance(v, dict) and str(v.get("status", "")).upper() == "NOT_CONFIGURED"]
    connected_provs = [k for k, v in providers_map.items() if isinstance(v, dict) and str(v.get("status", "")).upper() in ("CONNECTED", "DELAYED")]

    if not mcp_hc.get("ok") and not connected_provs:
        md_status = "UNAVAILABLE"
        md_expl = "No market-data provider or NSE adapter is operational."
    elif mcp_hc.get("ok") and connected_provs:
        md_status = "DEGRADED" if not_configured else "HEALTHY"
        md_expl = (
            "Connected providers={0} (delayed/internal adapter); unconfigured={1}. "
            "NSE MCP mode={2}, is_official_nse={3}."
        ).format(
            connected_provs,
            not_configured,
            mcp_hc.get("mode", "internal_adapter"),
            bool(mcp_hc.get("is_official_nse", False)),
        )
    else:
        md_status = "DEGRADED"
        md_expl = "Partial market-data availability; check provider connectivity and NSE MCP health."

    components["market_data"] = _make_health_item(
        "market_data",
        md_status,
        {
            "nse_mcp": mcp_hc,
            "providers_summary": prov_hc,
            "connected_providers": connected_provs,
            "not_configured_providers": not_configured,
        },
        md_expl,
        checked_at=checked_at,
    )

    # 5. Research pipeline & persistence
    task_store = _inspect_json_store(os.path.join(state_dir, "supervisor_tasks_v10.json"))
    pipe_store = _inspect_json_store(os.path.join(state_dir, "research_pipelines.json"))
    exp_store = _inspect_json_store(os.path.join(state_dir, "strategy_experiments.json"))
    mem = ResearchMemoryStore(base_dir=base_dir)
    try:
        mem_stats = mem.stats()
        mem_ok = True
    except Exception as exc:
        mem_stats = {"error": redact_secrets(str(exc))}
        mem_ok = False

    corrupt_stores = [
        name for name, st in (
            ("supervisor_tasks", task_store),
            ("research_pipelines", pipe_store),
            ("strategy_experiments", exp_store),
        )
        if st.get("exists") and not st.get("readable")
    ]

    pipe_counts = {"active": 0, "completed": 0, "failed": 0, "cancelled": 0}
    last_success_pipe = None
    if isinstance(pipe_store.get("data"), dict):
        pipes = pipe_store["data"].get("pipelines") or pipe_store["data"]
        if isinstance(pipes, dict):
            for pid, p in pipes.items():
                if not isinstance(p, dict):
                    continue
                pst = str(p.get("status", "")).upper()
                if pst == "COMPLETED":
                    pipe_counts["completed"] += 1
                    last_success_pipe = pid
                elif pst == "FAILED":
                    pipe_counts["failed"] += 1
                elif pst == "CANCELLED":
                    pipe_counts["cancelled"] += 1
                else:
                    pipe_counts["active"] += 1

    if corrupt_stores or not mem_ok:
        rp_status = "DEGRADED"
        rp_expl = "Corrupt or unreadable research persistence stores: {0}".format(corrupt_stores or ["research_memory"])
    else:
        rp_status = "HEALTHY"
        rp_expl = "Research memory, task registry, experiment store, and pipeline persistence are healthy."

    components["research_pipeline"] = _make_health_item(
        "research_pipeline",
        rp_status,
        {
            "memory_ok": mem_ok,
            "memory_stats": mem_stats,
            "tasks_exists": task_store.get("exists"),
            "tasks_readable": task_store.get("readable"),
            "pipelines_exists": pipe_store.get("exists"),
            "pipeline_counts": pipe_counts,
            "last_successful_pipeline": last_success_pipe,
            "experiments_exists": exp_store.get("exists"),
            "corrupt_stores": corrupt_stores,
        },
        rp_expl,
        checked_at=checked_at,
    )

    # Overall status (never report UNKNOWN as HEALTHY)
    statuses = [c["status"] for c in components.values()]
    if "UNAVAILABLE" in statuses:
        overall = "UNAVAILABLE"
    elif "UNKNOWN" in statuses:
        overall = "UNKNOWN"
    elif "DEGRADED" in statuses:
        overall = "DEGRADED"
    else:
        overall = "HEALTHY"

    return {
        "checked_at": checked_at,
        "duration_ms": int((time.time() - t0) * 1000),
        "overall_status": overall,
        "full": bool(full),
        "live_probe": bool(live_probe),
        "components": components,
    }
