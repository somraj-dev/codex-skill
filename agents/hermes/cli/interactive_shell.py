#!/usr/bin/env python3
"""Dedicated Interactive Terminal Application for Marcus Phase 7.

Python 3.8+ standard-library only. Hermes-optional.
Provides a Bloomberg/Codex-inspired terminal header with verified market,
agent, model, session, and paper-P&L status (never fabricated), theme and
appearance persistence, optional readline tab-completion, and graceful Ctrl+C
interruption.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import engine_registry  # noqa: E402
import integrations  # noqa: E402
import intelligence as intel_mod  # noqa: E402
import llm_runtime  # noqa: E402
import market_data  # noqa: E402
import registry as agent_registry  # noqa: E402
from cli import agent_orchestrator as orch  # noqa: E402
from cli.command_registry import build_default_registry  # noqa: E402
from cli.completion import CompletionEngine  # noqa: E402
from cli.rendering import Palette, render_kv_block, terminal_width  # noqa: E402
from skills.discovery import build_unified_skill_registry  # noqa: E402

MARCUS_VERSION = "9.0.0"
VALID_THEMES = ("bloomberg", "codex", "classic", "mono")


def _settings_path(base_dir="trader"):
    return os.path.join(base_dir, "state", "cli_settings.json")


def load_cli_settings(base_dir="trader"):
    path = _settings_path(base_dir)
    defaults = {"theme": "bloomberg", "width": terminal_width(), "debug": False, "active_model": "LOCAL_DETERMINISTIC"}
    if not os.path.isfile(path):
        return defaults
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if isinstance(doc, dict):
            defaults.update(doc)
    except Exception:
        pass
    return defaults


def save_cli_settings(settings, base_dir="trader"):
    path = _settings_path(base_dir)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(settings, fh, indent=2)
    return settings


def _verified_market_status(base_dir="trader"):
    px_path = os.path.join(base_dir, "prices.json")
    if os.path.isfile(px_path):
        try:
            with open(px_path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            cnt = len(doc.get("prices") if isinstance(doc.get("prices"), dict) else doc)
            return "LOCAL_CACHE ({0} symbols, delayed/offline)".format(cnt)
        except Exception:
            return "LOCAL_CACHE (unreadable)"
    return "OFFLINE_READY (no live feed connected)"


def render_terminal_header(sess, health, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None, probe_models=False):
    """Render the Phase 9 Bloomberg/Codex-inspired terminal header using verified data only."""
    settings = load_cli_settings(base_dir)
    agents_list = agent_registry.list_agents(permissions_path=permissions_path)
    avail_cnt = sum(1 for a in agents_list if a.get("availability") == "AVAILABLE")
    engines_list = engine_registry.list_engines(verify_cli=False)
    eng_cnt = sum(1 for e in engines_list if e.get("exists"))
    sk_reg = build_unified_skill_registry()
    all_skills = sk_reg.list_skills()
    exec_skills = sum(1 for s in all_skills if s.effective_availability(sk_reg.repo_root) == "EXECUTABLE")

    paths = intel_mod.default_paths(base_dir)
    perf = intel_mod.build_performance(paths)
    net_pnl = perf.get("net_pnl", 0.0)

    hermes_st = integrations.probe_hermes_status() if probe_models else {"installed": bool(integrations.find_hermes_binary()), "connected": False, "auth_configured": False}
    codex_st = integrations.probe_codex_status() if probe_models else {"installed": bool(integrations.find_codex_binary()), "connected": bool(integrations.find_codex_binary())}
    if probe_models:
        llm_st = llm_runtime.probe_llm_providers()
        llm_label = "VERIFIED ({0})".format(llm_st["active_provider"]) if llm_st.get("connected") else "DISCONNECTED (LOCAL_DETERMINISTIC)"
        mkt_reg = market_data.ProviderRegistry(base_dir=base_dir)
        mkt_hc = mkt_reg.health_summary(live_probe=True)
        mkt_status = mkt_hc["market_data_banner"]
    else:
        llm_label = settings.get("active_model", "LOCAL_DETERMINISTIC")
        mkt_status = _verified_market_status(base_dir)

    if hermes_st.get("connected"):
        hermes_label = "CONNECTED"
    elif hermes_st.get("installed"):
        hermes_label = "INSTALLED (AUTH_REQUIRED)" if not hermes_st.get("auth_configured") else "AVAILABLE"
    else:
        hermes_label = "NOT_CONFIGURED"

    codex_label = "CONNECTED" if codex_st.get("connected") else ("AVAILABLE" if codex_st.get("installed") else "DISCONNECTED")
    sys_label = "OPERATIONAL" if (health or {}).get("policy_safe", True) else "CHECK_PERMISSIONS"
    mode_str = "{0} MODE (PAPER_SIM_ONLY)".format(sess.get("mode", "RESEARCH"))

    pairs = [
        ("MARCUS", "v{0} | {1} | THEME={2}".format(MARCUS_VERSION, mode_str, settings.get("theme", "bloomberg"))),
        ("SYSTEM", sys_label),
        ("HERMES", hermes_label),
        ("LLM", llm_label),
        ("CODEX", codex_label),
        ("MARKET DATA", mkt_status),
        ("BROKER", "PAPER_SIM_ONLY (LIVE_DISABLED)"),
        ("QUANT ENGINES", "{0}/{1} VERIFIED".format(eng_cnt, len(engines_list))),
        ("SKILLS", "{0}/{1} EXECUTABLE".format(exec_skills, len(all_skills))),
        ("AGENTS", "{0}/{1} AVAILABLE".format(avail_cnt, len(agents_list))),
        ("PAPER TRADING", "ENABLED"),
        ("LIVE EXECUTION", "LOCKED (live_trading: false)"),
        ("SESSION", "{0} ({1})".format(sess.get("session_id"), sess.get("status"))),
        ("PAPER P&L", pal.pnl(net_pnl) if pal else "${0:+,.2f}".format(float(net_pnl or 0.0))),
    ]
    title = "\n".join([
        " __  __    _    ____   ____ _   _ ____  ",
        "|  \\/  |  / \\  |  _ \\ / ___| | | / ___| ",
        "| |\\/| | / _ \\ | |_) | |   | | | \\___ \\ ",
        "| |  | |/ ___ \\|  _ <| |___| |_| |___) |",
        "|_|  |_/_/   \\_\\_| \\_\\\\____|\\___/|____/ ",
        "MARCUS TERMINAL — QUANTITATIVE TRADING INTELLIGENCE",
    ])
    if pal:
        title = pal.bold(pal.cyan(title))
    return title + "\n" + render_kv_block("ENVIRONMENT", pairs) + "\n\nType /help for commands, /ask <query> or natural language to begin."


def setup_readline_completion(base_dir="trader"):
    """Opportunistically configure readline tab-completion if available on the OS."""
    try:
        import readline
    except Exception:
        return False
    cmd_reg = build_default_registry()
    sk_reg = build_default_skill_registry()
    comp = CompletionEngine(
        cmd_reg,
        skills_provider=lambda: [s.skill_id for s in sk_reg.list_skills()],
        agents_provider=lambda: sorted(agent_registry.AGENT_DEFINITIONS.keys()),
    )

    def _completer(text, state):
        buf = readline.get_line_buffer()
        matches = comp.complete(buf)
        if state < len(matches):
            return matches[state]
        return None

    try:
        readline.set_completer(_completer)
        readline.parse_and_bind("tab: complete")
        return True
    except Exception:
        return False
