#!/usr/bin/env python3
"""Context-aware help system for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. Generates all help text directly from
the authoritative CommandRegistry so help never drifts from registered commands.
"""

from cli.rendering import render_kv_block, render_table


def format_commands_table(registry, category=None, pal=None):
    """Render all registered commands grouped or filtered by category."""
    specs = registry.list_commands(category=category)
    if not specs:
        return "No commands found for category: {0}".format(category)
    rows = []
    for sp in specs:
        av = pal.status_badge(sp.availability) if pal else sp.availability
        al = ", ".join(sp.aliases) if sp.aliases else "-"
        rows.append([sp.name, sp.category, al, av, sp.description])
    hdr = ["COMMAND", "CATEGORY", "ALIASES", "STATUS", "DESCRIPTION"]
    title = "MARCUS REGISTERED COMMANDS ({0})".format(len(specs))
    if pal:
        title = pal.bold(title)
    return title + "\n" + render_table(hdr, rows, ["left", "left", "left", "left", "left"])


def format_command_help(registry, command_name, pal=None):
    """Render detailed help for a single command or alias."""
    spec = registry.resolve(command_name)
    if spec is None:
        return None
    pairs = [
        ("NAME", spec.name),
        ("CATEGORY", spec.category),
        ("USAGE", spec.usage),
        ("ALIASES", ", ".join(spec.aliases) if spec.aliases else "None"),
        ("AVAILABILITY", spec.availability),
        ("PERMISSIONS", ", ".join(spec.required_permissions) if spec.required_permissions else "None"),
        ("DESCRIPTION", spec.help_text),
    ]
    out = [render_kv_block("COMMAND HELP: {0}".format(spec.name), pairs)]
    if spec.subcommands:
        sub_rows = [[k, str((v or {}).get("desc", ""))] for k, v in sorted(spec.subcommands.items())]
        out.append("")
        out.append("SUBCOMMANDS")
        out.append(render_table(["SUBCOMMAND", "DESCRIPTION"], sub_rows, ["left", "left"]))
    if spec.arg_schema:
        arg_rows = [
            [k, str(v.get("type", "any")), "yes" if v.get("required") else "no"]
            for k, v in spec.arg_schema.items()
        ]
        out.append("")
        out.append("ARGUMENTS")
        out.append(render_table(["ARG", "TYPE", "REQUIRED"], arg_rows, ["left", "left", "left"]))
    return "\n".join(out)


def format_help(registry, topic=None, pal=None):
    """Render general help or command/category-specific help."""
    if topic:
        cmd_help = format_command_help(registry, topic, pal=pal)
        if cmd_help is not None:
            return cmd_help
        if any(c.lower() == str(topic).strip().lower() for c in registry.categories()):
            return format_commands_table(registry, category=topic, pal=pal)
        return "No help entry found for '{0}'. Type /commands to list all commands.".format(topic)

    cats = registry.categories()
    lines = [
        pal.bold("MARCUS QUANT TERMINAL — HELP") if pal else "MARCUS QUANT TERMINAL — HELP",
        "Type /help <command> for detailed usage, or /commands for the full table.",
        "",
    ]
    for cat in cats:
        specs = registry.list_commands(category=cat)
        names = ", ".join(s.name for s in specs)
        lines.append("  {0:<22} : {1}".format(cat, names))
    lines.append("")
    lines.append("Natural-language queries are routed safely without live execution.")
    return "\n".join(lines)
