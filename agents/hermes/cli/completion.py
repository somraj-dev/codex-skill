#!/usr/bin/env python3
"""Autocomplete and command-suggestion engine for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. Derives slash-command, alias, and nested
subcommand completions from the authoritative CommandRegistry, plus dynamic
completions for symbols, strategies, skills, and agents.
"""

import difflib


class CompletionEngine(object):
    """Stateless/configurable completion and suggestion provider."""

    def __init__(self, registry, symbols_provider=None, strategies_provider=None, skills_provider=None, agents_provider=None):
        self.registry = registry
        self.symbols_provider = symbols_provider
        self.strategies_provider = strategies_provider
        self.skills_provider = skills_provider
        self.agents_provider = agents_provider

    def complete(self, line_prefix):
        """Return sorted completion candidates for the current input prefix."""
        raw = str(line_prefix or "")
        stripped = raw.lstrip()
        if not stripped:
            return sorted(s.name for s in self.registry.list_commands())

        ends_with_space = raw.endswith(" ")
        parts = stripped.split()

        # 1. Completing the leading slash command or alias
        if len(parts) == 1 and not ends_with_space:
            tok = parts[0].lower()
            if tok.startswith("/"):
                return sorted(n for n in self.registry.all_names_and_aliases() if n.startswith(tok))
            return []

        # 2. Completing nested subcommands or context-aware arguments
        spec = self.registry.resolve(parts[0])
        if spec is None:
            return []

        arg_prefix = "" if ends_with_space else parts[-1].lower()
        sub_candidates = sorted(spec.subcommands.keys()) if spec.subcommands else []

        # If we're at position 1 (after command), offer subcommands + context args
        pos = len(parts) if ends_with_space else len(parts) - 1
        candidates = []
        if pos == 1 and sub_candidates:
            candidates.extend(sub_candidates)

        # Dynamic argument completions based on command / subcommand
        cmd_name = spec.name
        sub_name = parts[1].lower() if len(parts) >= 2 and parts[1].lower() in (spec.subcommands or {}) else None

        if cmd_name == "/skills" and sub_name in ("info", "run") and pos >= 2 and self.skills_provider:
            candidates.extend(self.skills_provider())
        elif cmd_name == "/agents" and sub_name in ("info", "run") and pos >= 2 and self.agents_provider:
            candidates.extend(self.agents_provider())
        elif cmd_name in ("/strategy", "/strategies", "/backtest", "/walkforward", "/optimizer", "/compare") and self.strategies_provider:
            candidates.extend(self.strategies_provider())
        elif cmd_name in ("/quote", "/chart", "/analyze", "/news", "/regime", "/volatility") and self.symbols_provider:
            candidates.extend(self.symbols_provider())

        # Filter by current argument prefix (case-insensitive, preserve candidate case)
        seen = set()
        out = []
        for c in candidates:
            cs = str(c)
            if cs.lower().startswith(arg_prefix) and cs not in seen:
                seen.add(cs)
                out.append(cs)
        return sorted(out)

    def suggest_unknown(self, unknown_cmd, limit=3):
        """Suggest closest valid commands/aliases for an unknown slash command."""
        tok = str(unknown_cmd or "").strip().lower()
        if not tok.startswith("/"):
            tok = "/" + tok
        pool = self.registry.all_names_and_aliases()
        matches = difflib.get_close_matches(tok, pool, n=limit, cutoff=0.45)
        if not matches:
            prefix = tok[:3]
            matches = [p for p in pool if p.startswith(prefix)][:limit]
        return matches
