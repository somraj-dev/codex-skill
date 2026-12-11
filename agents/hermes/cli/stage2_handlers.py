#!/usr/bin/env python3
"""Unified /skills and /agents command handlers for Marcus Phase 6A Stage 2.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Reuses skills.builtins, registry.py, and bus.load_permissions without
duplicating trading logic or bypassing permissions.yaml.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import bus  # noqa: E402
import registry as agent_registry  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402
from skills.discovery import build_unified_skill_registry, validate_skill  # noqa: E402


def _load_permissions_safe(permissions_path):
    if not permissions_path or not os.path.isfile(permissions_path):
        return None
    try:
        return bus.load_permissions(permissions_path)
    except Exception:
        return None


def handle_skills(args, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None, skill_reg=None):
    """Unified /skills handler: list, search <query>, info <skill>, run <skill>, status, validate <skill>."""
    reg = skill_reg if skill_reg is not None else build_unified_skill_registry()
    tokens = list(args or [])
    sub = tokens[0].lower() if tokens else "list"

    if sub == "list":
        skills = reg.list_skills()
        if not skills:
            return {"skills": []}, "No skills registered."
        rows = []
        for s in skills:
            av = s.effective_availability(reg.repo_root)
            av_disp = pal.status_badge(av) if (pal and hasattr(pal, "status_badge")) else av
            rows.append([s.skill_id, s.category, s.version, av_disp, s.description])
        txt = render_table(["SKILL ID", "CATEGORY", "VER", "STATUS", "DESCRIPTION"], rows, ["left", "left", "left", "left", "left"])
        return {"skills": [s.to_dict(reg.repo_root) for s in skills]}, txt

    if sub == "search":
        query = " ".join(tokens[1:]).strip()
        hits = reg.search(query)
        if not hits:
            return {"query": query, "results": []}, "No skills matching '{0}'.".format(query)
        rows = [[s.skill_id, s.category, s.effective_availability(reg.repo_root), s.description] for s in hits]
        txt = render_table(["SKILL ID", "CATEGORY", "STATUS", "DESCRIPTION"], rows, ["left", "left", "left", "left"])
        return {"query": query, "results": [s.to_dict(reg.repo_root) for s in hits]}, txt

    if sub == "info":
        if len(tokens) < 2:
            return {"error": "missing_skill_id"}, "Usage: /skills info <skill_id>"
        sid = tokens[1]
        sp = reg.get(sid)
        if sp is None:
            return {"error": "not_found", "skill_id": sid}, "Unknown skill: {0}".format(sid)
        d = sp.to_dict(reg.repo_root)
        pairs = [
            ("SKILL ID", d["skill_id"]),
            ("NAME", d["name"]),
            ("VERSION", d["version"]),
            ("CATEGORY", d["category"]),
            ("AVAILABILITY", d["availability"]),
            ("TRUST LEVEL", d["trust_level"]),
            ("REQUIRED INPUTS", ", ".join(d["required_inputs"]) or "None"),
            ("DEPENDENCIES", ", ".join(d["dependencies"]) or "None"),
            ("PERMISSIONS", ", ".join(d["required_permissions"]) or "None"),
            ("HANDLER", d["handler_name"] or "None"),
            ("DESCRIPTION", d["description"]),
        ]
        return d, render_kv_block("SKILL INFO: {0}".format(d["skill_id"]), pairs)

    if sub == "run":
        if len(tokens) < 2:
            return {"error": "missing_skill_id"}, "Usage: /skills run <skill_id> [--input <path.json>]"
        sid = tokens[1]
        inputs = {"base_dir": base_dir}
        if "--input" in tokens:
            idx = tokens.index("--input")
            if idx + 1 >= len(tokens):
                return {"error": "missing_input_path"}, "Usage: /skills run <skill_id> --input <path.json>"
            in_path = tokens[idx + 1]
            if not os.path.isfile(in_path):
                return {"error": "input_not_found", "path": in_path}, "Input JSON not found: {0}".format(in_path)
            with open(in_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                inputs.update(loaded)
        perms = _load_permissions_safe(permissions_path)
        res = reg.run(sid, inputs=inputs, permissions_dict=perms)
        try:
            log_path = os.path.join(base_dir, "state", "skill_executions.jsonl")
            os.makedirs(os.path.dirname(log_path), exist_ok=True)
            with open(log_path, "a", encoding="utf-8") as lfh:
                lfh.write(json.dumps({"skill_id": sid, "ok": bool(res.get("ok")), "status": res.get("status")}) + "\n")
        except Exception:
            pass
        if not res.get("ok"):
            return res, "Skill '{0}' {1}: {2}".format(sid, res.get("status"), res.get("reason"))
        return res, "Skill '{0}' executed cleanly.\n{1}".format(sid, json.dumps(res["output"], indent=2)[:1200])

    if sub == "status":
        skills = reg.list_skills()
        counts = {}
        for s in skills:
            av = s.effective_availability(reg.repo_root)
            counts[av] = counts.get(av, 0) + 1
        rows = [[k, str(v)] for k, v in sorted(counts.items())]
        return {"total": len(skills), "counts": counts}, render_table(["SKILL STATUS", "COUNT"], rows, ["left", "right"])

    if sub == "validate":
        if len(tokens) < 2:
            return {"error": "missing_skill_id"}, "Usage: /skills validate <skill_id|all>"
        if tokens[1].lower() == "all":
            results = [validate_skill(s.skill_id, reg) for s in reg.list_skills()]
            ok_cnt = sum(1 for r in results if r.get("ok"))
            rows = [[r["skill_id"], r["availability"], "OK" if r["ok"] else "ISSUE", ", ".join(r["issues"]) or "None"] for r in results]
            return {"total": len(results), "valid": ok_cnt, "results": results}, render_table(["SKILL ID", "AVAILABILITY", "VALID", "ISSUES"], rows, ["left", "left", "left", "left"])
        v = validate_skill(tokens[1], reg)
        return v, "Skill '{0}' validation: ok={1}, availability={2}, issues={3}".format(v["skill_id"], v["ok"], v["availability"], v["issues"] or "None")

    return {"error": "unknown_subcommand", "subcommand": sub}, "Usage: /skills [list|search <q>|info <id>|run <id>|status|validate <id>]"


def handle_agents(args, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    """Unified /agents handler: list, status, info <agent>, run <agent>, capabilities, activity."""
    tokens = list(args or [])
    sub = tokens[0].lower() if tokens else "status"

    if sub in ("list", "status", "capabilities"):
        agents_list = agent_registry.list_agents(permissions_path=permissions_path)
        rows = []
        for a in agents_list:
            av = a.get("availability", "UNKNOWN")
            av_disp = pal.status_badge(av) if (pal and hasattr(pal, "status_badge")) else av
            caps = ", ".join(a.get("supported_capabilities") or []) if sub == "capabilities" else str(len(a.get("supported_capabilities") or []))
            rows.append([a["agent_id"], a["role"], av_disp, a["permission_level"], caps])
        hdr = ["AGENT ID", "ROLE", "AVAILABILITY", "PERMISSION", "CAPABILITIES"]
        return {"agents": agents_list}, render_table(hdr, rows, ["left", "left", "left", "left", "left"])

    if sub == "info":
        if len(tokens) < 2:
            return {"error": "missing_agent_id"}, "Usage: /agents info <agent_id>"
        aid = tokens[1]
        try:
            d = agent_registry.get_agent_descriptor(aid, permissions_path=permissions_path)
        except KeyError:
            return {"error": "not_found", "agent_id": aid}, "Unknown agent: {0}".format(aid)
        pairs = [
            ("AGENT ID", d["agent_id"]),
            ("NAME", d["name"]),
            ("ROLE", d["role"]),
            ("AVAILABILITY", d["availability"]),
            ("PERMISSION LEVEL", d["permission_level"]),
            ("REQUIRED ENGINES", ", ".join(d["required_engines"])),
            ("MISSING ENGINES", ", ".join(d["missing_engines"]) or "None"),
            ("CAPABILITIES", ", ".join(d["supported_capabilities"])),
            ("DESCRIPTION", d["description"]),
        ]
        return d, render_kv_block("AGENT INFO: {0}".format(aid), pairs)

    if sub == "run":
        if len(tokens) < 2:
            return {"error": "missing_agent_id"}, "Usage: /agents run <agent_id>"
        aid = tokens[1]
        try:
            d = agent_registry.get_agent_descriptor(aid, permissions_path=permissions_path)
        except KeyError:
            return {"error": "not_found", "agent_id": aid}, "Unknown agent: {0}".format(aid)
        if d["availability"] != "AVAILABLE":
            return {"ok": False, "agent_id": aid, "status": d["availability"]}, "Agent '{0}' is {1}.".format(aid, d["availability"])
        return {
            "ok": False,
            "agent_id": aid,
            "status": "REQUIRES_OBJECTIVE",
            "reason": "Direct single-agent execution requires an objective payload; use `objective run` or `research`.",
        }, "Agent '{0}' is AVAILABLE. Use `objective run --objective \"...\"` to execute full multi-agent workflow.".format(aid)

    if sub == "tasks":
        q_path = os.path.join(base_dir, "state", "tasks.json")
        tasks = (bus._read_queue(q_path).get("tasks") or []) if os.path.isfile(q_path) else []
        if not tasks:
            return {"tasks": []}, "No agent tasks recorded in task bus."
        rows = [[t.get("task_id"), t.get("task_type"), t.get("status"), str(t.get("assigned_to", "-"))] for t in tasks[-15:]]
        return {"tasks": tasks}, render_table(["TASK ID", "TYPE", "STATUS", "OWNER"], rows, ["left", "left", "left", "left"])

    return {"error": "unknown_subcommand", "subcommand": sub}, "Usage: /agents [list|status|capabilities|info <id>|run <id>|activity|tasks]"
