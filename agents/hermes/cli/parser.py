#!/usr/bin/env python3
"""Input parser for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Parses slash commands, direct subcommands, quoted arguments (Windows-safe),
and natural-language queries against the authoritative CommandRegistry.
"""

import os
import shlex


class ParsedInput(object):
    """Normalized representation of a user input line."""

    def __init__(
        self,
        raw,
        kind,
        command_spec=None,
        subcommand=None,
        subcommand_meta=None,
        args=None,
        tokens=None,
        error=None,
    ):
        self.raw = str(raw or "")
        self.kind = kind  # empty | slash | direct_cli | natural_language | unknown_slash | parse_error
        self.command_spec = command_spec
        self.subcommand = subcommand
        self.subcommand_meta = subcommand_meta
        self.args = list(args or [])
        self.tokens = list(tokens or [])
        self.error = error


def tokenize_line(raw):
    """Tokenize a terminal line, preserving Windows unquoted backslashes safely."""
    text = str(raw or "").strip()
    if not text:
        return []
    # posix=False preserves Windows backslashes, then strip matching outer quotes.
    try:
        tokens = shlex.split(text, posix=(os.name != "nt"))
    except ValueError as exc:
        raise ValueError("Parse error: {0}".format(exc))
    if os.name == "nt":
        cleaned = []
        for t in tokens:
            if len(t) >= 2 and ((t[0] == '"' and t[-1] == '"') or (t[0] == "'" and t[-1] == "'")):
                cleaned.append(t[1:-1])
            else:
                cleaned.append(t)
        return cleaned
    return tokens


def parse_input(raw, registry, direct_cli_names=None):
    """Parse raw input using the authoritative CommandRegistry."""
    text = str(raw or "").strip()
    if not text:
        return ParsedInput(raw=text, kind="empty")

    try:
        tokens = tokenize_line(text)
    except ValueError as exc:
        return ParsedInput(raw=text, kind="parse_error", error=str(exc))

    if not tokens:
        return ParsedInput(raw=text, kind="empty")

    first = tokens[0]
    if first.startswith("/"):
        spec, sub_name, sub_meta, rest = registry.resolve_nested(tokens)
        if spec is None:
            return ParsedInput(raw=text, kind="unknown_slash", tokens=tokens, args=tokens[1:])
        return ParsedInput(
            raw=text,
            kind="slash",
            command_spec=spec,
            subcommand=sub_name,
            subcommand_meta=sub_meta,
            args=rest,
            tokens=tokens,
        )

    direct_set = set(str(x).lower() for x in (direct_cli_names or ()))
    if first.lower() in direct_set or registry.resolve("/" + first.lower()) is not None:
        spec, sub_name, sub_meta, rest = registry.resolve_nested(["/" + first.lower()] + tokens[1:])
        return ParsedInput(
            raw=text,
            kind="direct_cli",
            command_spec=spec,
            subcommand=sub_name,
            subcommand_meta=sub_meta,
            args=rest if spec is not None else tokens[1:],
            tokens=tokens,
        )

    return ParsedInput(raw=text, kind="natural_language", tokens=tokens, args=tokens)
