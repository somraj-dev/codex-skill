#!/usr/bin/env python3
"""Central Natural-Language Query Router for Marcus Phase 6A Stage 3.

Python 3.8+ standard-library only. Hermes-optional.
Reuses Stage 1 CommandRegistry, Stage 2 SkillRegistry, intent_classifier,
and agent_orchestrator. Never invents market data or bypasses permissions.yaml.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import bus  # noqa: E402
from cli import agent_orchestrator as orch  # noqa: E402
from cli import stage2_handlers as s2_handlers  # noqa: E402
from cli.command_registry import build_default_registry  # noqa: E402
from cli.help_system import format_help  # noqa: E402
from cli.intent_classifier import classify_intent  # noqa: E402
from cli.rendering import render_kv_block, render_table  # noqa: E402
from skills.discovery import build_unified_skill_registry  # noqa: E402


_INTENT_TO_SKILL = {
    "MARKET_REGIME": "market-regime-analysis",
    "ASSET_ANALYSIS": "technical-analysis",
    "VOLATILITY_ANALYSIS": "volatility-analysis",
    "CORRELATION_ANALYSIS": "pairs-trading",
    "BACKTEST": "backtest-analysis",
    "WALK_FORWARD": "walk-forward-validation",
    "MONTE_CARLO": "monte-carlo-validation",
    "BOOTSTRAP": "monte-carlo-validation",
    "PORTFOLIO_OPTIMIZATION": "portfolio-optimization",
    "PORTFOLIO_RISK": "portfolio-risk-analysis",
    "DRAWDOWN_ANALYSIS": "drawdown-analysis",
    "MARKET_SCANNER": "market-scanning",
    "STATISTICAL_ANALYSIS": "statistical-arbitrage",
}

_STATE_CHANGING_INTENTS = {
    "PAPER_ORDER_SUBMISSION",
    "PAPER_ORDER_CANCELLATION",
    "STRATEGY_CREATION",
}


def _load_perms(permissions_path):
    if not permissions_path or not os.path.isfile(permissions_path):
        return None
    try:
        return bus.load_permissions(permissions_path)
    except Exception:
        return None


def _check_permissions(required_perms, permissions_path):
    perms_doc = _load_perms(permissions_path)
    if not isinstance(perms_doc, dict):
        return False, ["permissions_unavailable"]
    raw = perms_doc.get("permissions") if "permissions" in perms_doc else perms_doc
    if not isinstance(raw, dict):
        return False, ["permissions_malformed"]
    if raw.get("live_trading") is True or raw.get("autonomous_order_execution") is True or raw.get("modify_risk_limits") is True:
        return False, ["safety_invariant_violation"]
    missing = [p for p in required_perms if not bool(raw.get(p, False))]
    return (len(missing) == 0), missing


def build_execution_plan(classification, permissions_path="agents/hermes/permissions.yaml"):
    """Construct a structured 8-part Plan Mode object without executing state changes."""
    workflow = classification["proposed_workflow"]
    selected, unavail = orch.select_agents_for_workflow(workflow, permissions_path=permissions_path)
    skill_id = _INTENT_TO_SKILL.get(classification["intent"])
    return {
        "mode": "PLAN",
        "objective": classification["query"],
        "intent": classification["intent"],
        "confidence": classification["confidence"],
        "required_data": classification["entities"].get("symbols") or ["session_or_portfolio_state"],
        "selected_skills": [skill_id] if skill_id else [],
        "selected_agents": [a["agent_id"] for a in selected],
        "unavailable_agents": unavail,
        "execution_sequence": [
            "1. Validate permissions.yaml invariants and required permissions.",
            "2. Load verified offline/delayed data with explicit provenance.",
            "3. Execute read-only analytical skill/agent workflow ({0}).".format(workflow),
            "4. Enforce trader-risk/check.py SHA-256 + explicit 'yes' for any paper order.",
        ],
        "validation_methodology": "Out-of-sample walk-forward, bootstrap robustness, and SHA-256 risk gate.",
        "expected_outputs": ["Structured terminal report", "Data provenance", "Audit trail"],
        "known_limitations": [
            "No live trading (live_trading: false).",
            "External LLMs/Hermes are optional; offline workflows require local data fixtures.",
        ],
    }


_CONCEPT_KB = {
    "statistical arbitrage": (
        "Statistical arbitrage (stat-arb) exploits mean-reverting price relationships between "
        "cointegrated or correlated securities (e.g., pairs trading via OLS hedge ratios, "
        "Engle-Granger cointegration, and rolling z-scores). In MARCUS, single-pair analysis "
        "is available via `pairs-trading` (`trader-quant/quant.py`), while multi-factor "
        "stat-arb portfolio execution is currently marked UNAVAILABLE."
    ),
    "quantitative trading": (
        "Quantitative trading uses systematic, rules-based mathematical and statistical models "
        "to identify, validate, size, and risk-manage trades. MARCUS provides deterministic "
        "engines for market regime detection, backtesting, walk-forward validation, block "
        "bootstrap, portfolio risk, and paper-only execution."
    ),
}


def _answer_conversation(cls, base_dir="trader"):
    intent = cls["intent"]
    q_lower = cls["query"].lower()
    if intent == "GREETING":
        return {
            "ok": True,
            "status": "CONVERSATIONAL",
            "classification": cls,
            "output": (
                "Hello! I am MARCUS, your quantitative trading and research terminal (paper-only mode).\n"
                "Ask a question (e.g., `/ask What is statistical arbitrage?`), run `/skills`, "
                "`/agents`, `/market`, or request research like `Research momentum strategies for NSE equities`."
            ),
        }
    if intent == "QUANT_EDUCATION":
        for key, desc in _CONCEPT_KB.items():
            if key in q_lower:
                return {
                    "ok": True,
                    "status": "LOCAL_KNOWLEDGE_FALLBACK",
                    "classification": cls,
                    "output": "{0}\n[Source: LOCAL_KNOWLEDGE_FALLBACK — no external LLM connected]".format(desc),
                }
        return {
            "ok": True,
            "status": "NO_LLM_CONFIGURED",
            "classification": cls,
            "output": (
                "Conversational AI model is not connected (LOCAL_DETERMINISTIC mode).\n"
                "Configure Codex or Hermes CLI for open-ended LLM explanations, or use deterministic "
                "MARCUS commands (`/skills`, `/market`, `/backtest`, `/risk`)."
            ),
        }
    return {
        "ok": True,
        "status": "CONVERSATIONAL",
        "classification": cls,
        "output": (
            "MARCUS understood your message in deterministic terminal mode (no external LLM connected).\n"
            "Try `/help`, `/skills`, `/agents`, `/market`, or specify a symbol/strategy for quantitative analysis."
        ),
    }


def route_query(
    text,
    context=None,
    mode="PLAN",
    approved=False,
    base_dir="trader",
    permissions_path="agents/hermes/permissions.yaml",
    cmd_registry=None,
    skill_registry=None,
    offline_map=None,
    pal=None,
):
    """Route a natural-language query through classification, permission check, and execution."""
    cmd_reg = cmd_registry if cmd_registry is not None else build_default_registry()
    sk_reg = skill_registry if skill_registry is not None else build_unified_skill_registry()

    cls = classify_intent(text, context=context)
    intent = cls["intent"]

    # 0. Conversational greetings, education, and general queries
    if intent in ("GREETING", "QUANT_EDUCATION", "GENERAL_QUERY"):
        if intent == "GENERAL_QUERY" and str(mode or "EXECUTION").upper() == "EXECUTION":
            from cli import phase9_2_handlers as p92
            routed = p92.route_phase9_2_nl(text, base_dir=base_dir, permissions_path=permissions_path)
            if routed is not None:
                payload, txt = routed
                return {"ok": True, "status": "EXECUTED_PHASE9_2_NL", "classification": cls, "data": payload, "output": txt}
        return _answer_conversation(cls, base_dir=base_dir)

    # 1. Blocked / Unsupported
    if intent == "UNSUPPORTED_REQUEST" or cls["availability"] in ("BLOCKED", "UNAVAILABLE"):
        return {
            "ok": False,
            "status": cls["availability"],
            "classification": cls,
            "output": "Request cannot proceed ({0}): {1}".format(cls["availability"], cls.get("reason") or "Unavailable capability."),
        }

    # 2. Missing mandatory parameters -> concise clarification (never guess)
    if intent == "CLARIFICATION_REQUIRED" or cls["missing_parameters"]:
        miss = ", ".join(cls["missing_parameters"]) or "clearer objective"
        return {
            "ok": False,
            "status": "CLARIFICATION_REQUIRED",
            "classification": cls,
            "output": "Clarification needed: please specify {0}.".format(miss),
        }

    # 3. Permission validation
    ok_perm, missing_perms = _check_permissions(cls["required_permissions"], permissions_path)
    if not ok_perm:
        return {
            "ok": False,
            "status": "PERMISSION_DENIED",
            "classification": cls,
            "output": "Permission denied: missing or unsafe {0}.".format(", ".join(missing_perms)),
        }

    # 4. Skill availability check if mapped to a skill
    mapped_skill = _INTENT_TO_SKILL.get(intent)
    if mapped_skill:
        sp = sk_reg.get(mapped_skill)
        if sp is None or sp.effective_availability(sk_reg.repo_root) == "UNAVAILABLE":
            return {
                "ok": False,
                "status": "UNAVAILABLE",
                "classification": cls,
                "skill": mapped_skill,
                "output": "Skill '{0}' is UNAVAILABLE and cannot be executed.".format(mapped_skill),
            }

    # 5. Plan mode or unapproved state-changing action -> return structured plan only
    mode_up = str(mode or "EXECUTION").upper()
    if mode_up == "PLAN" or (intent in _STATE_CHANGING_INTENTS and not approved):
        plan = build_execution_plan(cls, permissions_path=permissions_path)
        pairs = [
            ("INTENT", "{0} (conf={1})".format(plan["intent"], plan["confidence"])),
            ("REQUIRED DATA", ", ".join(str(x) for x in plan["required_data"])),
            ("SKILLS", ", ".join(plan["selected_skills"]) or "None"),
            ("AGENTS", ", ".join(plan["selected_agents"]) or "None"),
            ("LIMITATIONS", "; ".join(plan["known_limitations"])),
        ]
        return {
            "ok": True,
            "status": "PLAN_ONLY",
            "classification": cls,
            "plan": plan,
            "output": render_kv_block("MARCUS EXECUTION PLAN (NO STATE CHANGED)", pairs),
        }

    # 6. Direct discovery / help routes via Stage 1 & Stage 2 handlers
    if intent == "SKILL_DISCOVERY":
        data, txt = s2_handlers.handle_skills(["list"], base_dir=base_dir, permissions_path=permissions_path, pal=pal, skill_reg=sk_reg)
        return {"ok": True, "status": "EXECUTED", "classification": cls, "data": data, "output": txt}
    if intent == "AGENT_DISCOVERY":
        data, txt = s2_handlers.handle_agents(["list"], base_dir=base_dir, permissions_path=permissions_path, pal=pal)
        return {"ok": True, "status": "EXECUTED", "classification": cls, "data": data, "output": txt}
    if intent == "HELP_REQUEST":
        txt = format_help(cmd_reg, pal=pal)
        return {"ok": True, "status": "EXECUTED", "classification": cls, "output": txt}

    # 6.5 Phase 10 integrated NL workflows (when no explicit offline_map overrides legacy stage3 tests)
    if offline_map is None:
        from cli import phase9_2_handlers as p92
        routed10 = p92.route_phase9_2_nl(text, base_dir=base_dir, permissions_path=permissions_path)
        if routed10 is not None:
            payload, txt = routed10
            return {"ok": True, "status": "EXECUTED_PHASE10_NL", "classification": cls, "data": payload, "output": txt}

    # 7. Multi-agent workflow execution
    res = orch.run_workflow(
        cls["proposed_workflow"],
        cls["entities"],
        base_dir=base_dir,
        permissions_path=permissions_path,
        offline_map=offline_map,
    )
    if not res.get("ok"):
        return {
            "ok": False,
            "status": res.get("status", "FAILED"),
            "classification": cls,
            "workflow_result": res,
            "output": "Workflow {0} returned {1}: {2}".format(
                cls["proposed_workflow"], res.get("status"), res.get("reason", "See details.")
            ),
        }

    rows = [
        ["Intent", "{0} ({1})".format(intent, cls["confidence"])],
        ["Workflow", cls["proposed_workflow"]],
        ["Agents", ", ".join(res.get("agents") or [])],
        ["Status", res.get("status")],
    ]
    if res.get("symbol"):
        rows.append(["Symbol", res["symbol"]])
    if res.get("provenance") and isinstance(res["provenance"], dict):
        prov = res["provenance"]
        rows.append(["Data Source", "{0} ({1})".format(prov.get("data_class"), prov.get("provider"))])
    if res.get("regime"):
        rows.append(["Regime", str(res["regime"].get("current_regime"))])
    if res.get("quant_signal"):
        rows.append(["Quant Signal", str(res["quant_signal"].get("direction"))])
    if res.get("phase4_risk") and isinstance(res["phase4_risk"], dict):
        conc = (res["phase4_risk"].get("concentration") or {})
        if conc:
            rows.append(["HHI", str(conc.get("hhi"))])

    return {
        "ok": True,
        "status": "EXECUTED",
        "classification": cls,
        "workflow_result": res,
        "output": render_table(["FIELD", "VALUE"], rows, ["left", "left"]),
    }
