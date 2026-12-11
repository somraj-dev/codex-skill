#!/usr/bin/env python3
"""Dynamic Codex-format Skill Discovery & Execution Runtime for Marcus Phase 8.

Python 3.8+ standard-library only. Scans <REPO_ROOT>/.agents/skills/*/SKILL.md,
parses YAML frontmatter, locates the backing trader-* Python engine, validates
dependencies and permissions, and builds a unified SkillRegistry alongside the
16 native quantitative skills.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
ROOT = os.path.dirname(os.path.dirname(HERMES_DIR))
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

from skills.builtins import build_default_skill_registry  # noqa: E402
from skills.registry import SkillSpec  # noqa: E402

_ENGINE_SCRIPTS = {
    "trader-alerts": os.path.join("trader-alerts", "alerts.py"),
    "trader-analyst": os.path.join("trader-analyst", "facts.py"),
    "trader-backtest": os.path.join("trader-backtest", "backtest.py"),
    "trader-broker": os.path.join("trader-broker", "ticket.py"),
    "trader-budget": os.path.join("trader-budget", "size.py"),
    "trader-data": os.path.join("trader-data", "data.py"),
    "trader-entry": os.path.join("trader-entry", "entry.py"),
    "trader-exit": os.path.join("trader-exit", "exit.py"),
    "trader-journal": os.path.join("trader-journal", "journal.py"),
    "trader-news": os.path.join("trader-news", "news.py"),
    "trader-nse-scanner": os.path.join("trader-nse-scanner", "nse_orb.py"),
    "trader-pelosi": os.path.join("trader-pelosi", "ptr.py"),
    "trader-portfolio": os.path.join("trader-portfolio", "portfolio.py"),
    "trader-quant": os.path.join("trader-quant", "quant.py"),
    "trader-regime": os.path.join("trader-regime", "regime.py"),
    "trader-risk": os.path.join("trader-risk", "check.py"),
    "trader-scanner": os.path.join("trader-scanner", "scan.py"),
    "trader-timemachine": os.path.join("trader-timemachine", "timemachine.py"),
}


def _parse_frontmatter(text):
    """Minimal stdlib YAML frontmatter parser for SKILL.md."""
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        return {}, text
    meta = {}
    end_idx = 1
    while end_idx < len(lines) and lines[end_idx].strip() != "---":
        line = lines[end_idx]
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
        end_idx += 1
    body = "\n".join(lines[end_idx + 1:]) if end_idx < len(lines) else ""
    return meta, body


def _make_codex_engine_handler(skill_name, rel_script, repo_root):
    script_abs = os.path.join(repo_root, rel_script)

    def _run_codex_skill(inputs):
        cli_args = list(inputs.get("args") or ["--help"])
        # Safety: never permit live order execution via skill wrapper
        if skill_name == "trader-broker" and any(a in ("approve", "result") for a in cli_args):
            return {"ok": False, "status": "CONFIRMATION_REQUIRED", "reason": "Broker approval/result must be invoked interactively via trader-broker/ticket.py."}
        env = dict(os.environ)
        env.setdefault("PYTHONIOENCODING", "utf-8:replace")
        proc = subprocess.run(
            [sys.executable, script_abs] + cli_args,
            cwd=repo_root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=30,
            check=False,
        )
        return {
            "skill": skill_name,
            "script": rel_script,
            "args": cli_args,
            "returncode": proc.returncode,
            "stdout": (proc.stdout or "").strip(),
            "stderr": (proc.stderr or "").strip(),
        }

    _run_codex_skill.__name__ = "run_{0}".format(skill_name.replace("-", "_"))
    return _run_codex_skill


def discover_codex_skills(repo_root=ROOT):
    """Discover all .agents/skills/*/SKILL.md definitions and map their backing scripts."""
    skills_dir = os.path.join(repo_root, ".agents", "skills")
    if not os.path.isdir(skills_dir):
        return []
    discovered = []
    for entry in sorted(os.listdir(skills_dir)):
        sdir = os.path.join(skills_dir, entry)
        sfile = os.path.join(sdir, "SKILL.md")
        if not os.path.isdir(sdir) or not os.path.isfile(sfile):
            continue
        with open(sfile, "r", encoding="utf-8") as fh:
            raw = fh.read()
        meta, _body = _parse_frontmatter(raw)
        name = meta.get("name") or entry
        desc = meta.get("description") or "Codex trading skill ({0})".format(name)
        rel_script = _ENGINE_SCRIPTS.get(entry)
        if not rel_script:
            m = re.search(r"([a-z0-9\-]+/[a-z0-9_]+\.py)", raw)
            rel_script = m.group(1) if m else None
        deps = [rel_script] if rel_script else []
        avail = "EXECUTABLE" if (rel_script and os.path.isfile(os.path.join(repo_root, rel_script))) else "UNAVAILABLE"
        handler = _make_codex_engine_handler(name, rel_script, repo_root) if avail == "EXECUTABLE" else None
        req_perms = ["read_market_data"]
        if entry in ("trader-backtest", "trader-timemachine"):
            req_perms = ["run_backtests"]
        elif entry in ("trader-journal",):
            req_perms = ["write_journal_and_logs"]
        discovered.append(
            SkillSpec(
                skill_id=name.lower(),
                name=name,
                description=desc[:160],
                category="Codex Trading Skills (.agents/skills)",
                version="1.0.0",
                required_inputs=[],
                dependencies=deps,
                required_permissions=req_perms,
                availability=avail,
                handler=handler,
                docs_ref=os.path.relpath(sfile, repo_root),
                test_ref="test_marcus_phase8_e2e",
            )
        )
    return discovered


def validate_skill(skill_id, registry):
    """Validate a skill's metadata, dependencies, handler, and availability."""
    sp = registry.get(skill_id)
    if sp is None:
        return {"ok": False, "skill_id": skill_id, "status": "NOT_FOUND", "issues": ["Skill not registered"]}
    issues = []
    eff = sp.effective_availability(registry.repo_root)
    if eff == "UNAVAILABLE":
        issues.append("Skill is UNAVAILABLE (missing handler or dependency)")
    if sp.trust_level == "UNTRUSTED_THIRD_PARTY":
        issues.append("Untrusted third-party skill")
    if registry.repo_root:
        for dep in sp.dependencies:
            if not os.path.exists(os.path.join(registry.repo_root, dep)):
                issues.append("Missing dependency: {0}".format(dep))
    return {
        "ok": len(issues) == 0,
        "skill_id": sp.skill_id,
        "availability": eff,
        "dependencies": list(sp.dependencies),
        "required_permissions": list(sp.required_permissions),
        "issues": issues,
    }


def build_unified_skill_registry(repo_root=ROOT):
    """Combine the 16 native Python quantitative skills with all discovered .agents/skills/."""
    reg = build_default_skill_registry(repo_root=repo_root)
    for sp in discover_codex_skills(repo_root=repo_root):
        if reg.get(sp.skill_id) is None:
            reg.register(sp)
    return reg
