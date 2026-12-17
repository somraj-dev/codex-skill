#!/usr/bin/env python3
"""MARCUS Codex-Inspired Minimal Terminal UI.

Python 3.8+ standard-library only.
Provides the clean, full-screen-aware Codex-inspired idle startup screen,
processing indicator, conversation-style response formatting, approval prompt,
and shortcut guidance with Windows PowerShell 5.1 / ANSI / ASCII fallbacks.
"""

import os
import shutil
import sys

MARCUS_VERSION = "10.0.0"

# Distinctive monochrome MARCUS geometric emblem + wordmark (ASCII-safe)
MARCUS_LOGO_ASCII = [
    "          .::========::.          ",
    "       .:==--        --==:.       ",
    "     .==:   /\\      /\\   :==.     ",
    "    .=:    /  \\    /  \\    :=.    ",
    "    =:    / /\\ \\  / /\\ \\    :=    ",
    "    =:   / /  \\ \\/ /  \\ \\   :=    ",
    "    .=: /_/    \\__/    \\_\\ :=.    ",
    "     .==:                :==.     ",
    "       .:==--        --==:.       ",
    "          '::========::'          ",
    "                                  ",
    "     M  A  R  C  U  S             ",
]


def get_terminal_dimensions(default_cols=80, default_rows=24):
    """Return (columns, rows) safely for any terminal or redirected stream."""
    try:
        sz = shutil.get_terminal_size((default_cols, default_rows))
        return max(40, int(sz.columns)), max(12, int(sz.lines))
    except Exception:
        return default_cols, default_rows


def supports_unicode(stream=None):
    """Return True if the output stream encoding supports UTF-8 box/symbol glyphs."""
    st = stream or sys.stdout
    enc = getattr(st, "encoding", None) or ""
    return "utf" in enc.lower()


def format_cwd(cwd=None):
    """Shorten user home prefix to ~ for clean top-left display."""
    path = os.path.abspath(cwd or os.getcwd())
    home = os.path.expanduser("~")
    if home and path.lower().startswith(home.lower()):
        rel = path[len(home):]
        if not rel or rel.startswith(os.sep):
            return "~" + rel
    return path


def _dim(pal, text):
    if pal and getattr(pal, "use_color", False):
        if hasattr(pal, "dim"):
            return pal.dim(text)
        return "\033[2m{0}\033[0m".format(text)
    return str(text)


def _center_line(line, cols):
    pad = max(0, (int(cols) - len(line)) // 2)
    return (" " * pad) + line


def render_top_branding(cwd=None, version=MARCUS_VERSION, pal=None):
    """Render minimal upper-left MARCUS identity and working directory."""
    ver_txt = "(v{0})".format(version)
    cwd_txt = format_cwd(cwd)
    if pal and getattr(pal, "use_color", False):
        prefix = pal.bold(pal.cyan(">_ MARCUS"))
        ver_styled = _dim(pal, ver_txt)
        cwd_styled = _dim(pal, "   " + cwd_txt)
        return [
            "{0} {1}".format(prefix, ver_styled),
            cwd_styled,
        ]
    return [
        ">_ MARCUS {0}".format(ver_txt),
        "   {0}".format(cwd_txt),
    ]


def render_centered_logo(cols=80, pal=None):
    """Render monochrome centered MARCUS ASCII emblem and wordmark."""
    lines = []
    for idx, raw in enumerate(MARCUS_LOGO_ASCII):
        centered = _center_line(raw, cols)
        if pal and getattr(pal, "use_color", False):
            if idx == len(MARCUS_LOGO_ASCII) - 1:
                lines.append(pal.bold(pal.cyan(centered)))
            else:
                lines.append(_dim(pal, centered))
        else:
            lines.append(centered)
    return lines


def render_idle_screen(
    cwd=None,
    version=MARCUS_VERSION,
    pal=None,
    cols=None,
    rows=None,
    clear_screen=False,
):
    """Render the Codex-inspired minimal idle startup screen."""
    t_cols, t_rows = get_terminal_dimensions()
    c = int(cols) if cols is not None else t_cols
    r = int(rows) if rows is not None else t_rows

    header = render_top_branding(cwd=cwd, version=version, pal=pal)
    logo = render_centered_logo(cols=c, pal=pal) if r >= 18 else [_center_line("M A R C U S", c)]

    if pal and getattr(pal, "use_color", False):
        prompt_hint = "{0} {1}".format(pal.cyan(">"), _dim(pal, "Ask MARCUS anything"))
        shortcut_hint = _dim(pal, "  ? for shortcuts")
    else:
        prompt_hint = "> Ask MARCUS anything"
        shortcut_hint = "  ? for shortcuts"

    footer = [prompt_hint, "", shortcut_hint]

    used = len(header) + len(logo) + len(footer)
    remaining = max(2, r - used - 1)
    top_pad = max(1, remaining // 2)
    bot_pad = max(1, remaining - top_pad)

    out_lines = []
    if clear_screen and pal and getattr(pal, "use_color", False):
        out_lines.append("\033[2J\033[H")
    out_lines.extend(header)
    out_lines.extend([""] * top_pad)
    out_lines.extend(logo)
    out_lines.extend([""] * bot_pad)
    out_lines.extend(footer)
    return "\n".join(out_lines)


def render_processing_state(query, steps=None, pal=None):
    """Render concise activity indicator and specialist-agent progress lines."""
    lines = []
    q_txt = str(query or "").strip()
    if pal and getattr(pal, "use_color", False):
        lines.append(pal.bold(pal.cyan("MARCUS is analyzing...")) + " " + _dim(pal, q_txt[:60]))
    else:
        lines.append("MARCUS is analyzing... " + q_txt[:60])

    default_steps = steps or [
        ("Research Agent", "Gathering market data & context"),
        ("Quant Agent", "Evaluating quantitative signals"),
        ("Risk Agent", "Checking risk & safety invariants"),
    ]
    for agent_name, action in default_steps:
        badge = "[{0}]".format(agent_name)
        if pal and getattr(pal, "use_color", False):
            lines.append("  {0} {1}".format(pal.cyan(badge), _dim(pal, action)))
        else:
            lines.append("  {0} {1}".format(badge, action))
    return "\n".join(lines)


def render_response_state(output_text, pal=None):
    """Format a clean conversation-style response block."""
    body = str(output_text or "").rstrip()
    if not body:
        return ""
    return "\n" + body + "\n"


def render_approval_state(action_title, details=None, risk_summary=None, pal=None):
    """Render an explicit user-approval gate without bypassing safety checks."""
    lines = []
    hdr = "APPROVAL REQUIRED: {0}".format(action_title)
    if pal and getattr(pal, "use_color", False):
        lines.append(pal.bold(pal.yellow(hdr)))
    else:
        lines.append(hdr)
    if details:
        for k, v in (details.items() if isinstance(details, dict) else []):
            lines.append("  {0}: {1}".format(k, v))
    if risk_summary:
        lines.append("  Risk Check: {0}".format(risk_summary))
    lines.append("  Type 'yes' to approve, or anything else to cancel (PAPER_SIM_ONLY).")
    return "\n".join(lines)


def render_shortcuts_help(pal=None):
    """Render concise keyboard & command shortcuts when '?' is entered."""
    rows = [
        ("Enter", "Submit natural-language query or /command"),
        ("Tab", "Autocomplete /commands, skills, and agents (when readline is active)"),
        ("Ctrl+C", "Save session safely and exit"),
        ("/status", "Show system, mode, and policy status"),
        ("/health", "Run unified health diagnostics"),
        ("/connections", "Show Hermes, Codex, and MCP connector status"),
        ("/market-data", "Show market-data providers and freshness"),
        ("/broker", "Show paper-only broker & safety status"),
        ("/agents", "List specialist agents and capabilities"),
        ("/skills", "List executable trading skills"),
        ("/commands", "List all 99 registered slash commands"),
        ("/help", "Show full MARCUS help"),
        ("/exit", "Save session and exit"),
    ]
    lines = ["SHORTCUTS & ESSENTIAL COMMANDS"]
    for key, desc in rows:
        k_pad = key.ljust(16)
        if pal and getattr(pal, "use_color", False):
            lines.append("  {0} {1}".format(pal.cyan(k_pad), desc))
        else:
            lines.append("  {0} {1}".format(k_pad, desc))
    return "\n".join(lines)
