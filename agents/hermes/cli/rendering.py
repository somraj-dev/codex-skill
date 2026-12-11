#!/usr/bin/env python3
"""Terminal rendering utilities for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Provides ANSI color palette (with Windows 11 console support and NO_COLOR),
compact +---+---+ ASCII tables, key-value blocks, status badges, width-aware
wrapping, and progress indicators.
"""

import os
import shutil
import sys


def enable_windows_ansi():
    if os.name != "nt":
        return
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_ulong()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)
    except Exception:
        pass


class Palette(object):
    def __init__(self, use_color=True):
        self.use_color = bool(use_color) and not os.environ.get("NO_COLOR")
        if self.use_color:
            enable_windows_ansi()

    def _wrap(self, code, text):
        if not self.use_color:
            return str(text)
        return "\033[{0}m{1}\033[0m".format(code, text)

    def green(self, text):
        return self._wrap("32", text)

    def red(self, text):
        return self._wrap("31", text)

    def yellow(self, text):
        return self._wrap("33", text)

    def cyan(self, text):
        return self._wrap("36", text)

    def dim(self, text):
        return self._wrap("2", text)

    def bold(self, text):
        return self._wrap("1", text)

    def pnl(self, val, fmt="${0:+,.2f}"):
        if val is None:
            return "N/A"
        f = float(val)
        s = fmt.format(f)
        if f > 0:
            return self.green(s)
        if f < 0:
            return self.red(s)
        return s

    def status_badge(self, status):
        s = str(status or "").upper()
        if s in ("AVAILABLE", "OK", "PASS", "PASSED", "FILLED", "CONNECTED"):
            return self.green(s)
        if s in ("PARTIAL", "WORKING", "PARTIALLY_FILLED", "DELAYED", "EXTERNAL"):
            return self.yellow(s)
        if s in ("UNAVAILABLE", "NOT_IMPLEMENTED", "BLOCK", "REJECTED", "FAILED", "ERROR"):
            return self.red(s)
        return self.cyan(s)


def strip_ansi(text):
    out = []
    i = 0
    s = str(text)
    while i < len(s):
        if s[i] == "\033" and i + 1 < len(s) and s[i + 1] == "[":
            j = s.find("m", i + 2)
            if j != -1:
                i = j + 1
                continue
        out.append(s[i])
        i += 1
    return "".join(out)


def visible_len(text):
    return len(strip_ansi(text))


def pad_cell(text, width, align="left"):
    s = str(text)
    pad_n = max(0, width - visible_len(s))
    if align == "right":
        return (" " * pad_n) + s
    return s + (" " * pad_n)


def terminal_width(default=100):
    try:
        cols = shutil.get_terminal_size(fallback=(default, 24)).columns
        return max(40, int(cols))
    except Exception:
        return default


def render_table(headers, rows, alignments=None, totals_row=None):
    """Render a compact +---+---+ ASCII table."""
    if alignments is None:
        alignments = ["left"] * len(headers)
    all_rows = [headers] + list(rows)
    if totals_row is not None:
        all_rows.append(totals_row)

    widths = []
    for idx in range(len(headers)):
        w = max(visible_len(r[idx]) if idx < len(r) else 0 for r in all_rows)
        widths.append(w)

    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    lines = [sep]
    hdr_cells = [" " + pad_cell(headers[i], widths[i], alignments[i]) + " " for i in range(len(headers))]
    lines.append("|" + "|".join(hdr_cells) + "|")
    lines.append(sep)
    for r in rows:
        cells = [" " + pad_cell(r[i] if i < len(r) else "", widths[i], alignments[i]) + " " for i in range(len(headers))]
        lines.append("|" + "|".join(cells) + "|")
    if totals_row is not None:
        lines.append(sep)
        t_cells = [
            " " + pad_cell(totals_row[i] if i < len(totals_row) else "", widths[i], alignments[i]) + " "
            for i in range(len(headers))
        ]
        lines.append("|" + "|".join(t_cells) + "|")
    lines.append(sep)
    return "\n".join(lines)


def render_kv_block(title, pairs):
    lines = [title, "-" * len(title)]
    max_k = max((len(str(k)) for k, _ in pairs), default=10)
    for k, v in pairs:
        lines.append("{0:<{w}} = {1}".format(k, v, w=max_k))
    return "\n".join(lines)


def format_progress(label, step, total, pal=None):
    pct = int(round((float(step) / max(1, int(total))) * 100.0))
    msg = "[{0}/{1} {2}%] {3}".format(step, total, pct, label)
    return pal.cyan(msg) if pal else msg


def format_message(kind, text, pal=None):
    tag = str(kind or "INFO").upper()
    prefix = "[{0}]".format(tag)
    if pal:
        if tag == "SUCCESS":
            prefix = pal.green(prefix)
        elif tag == "WARNING":
            prefix = pal.yellow(prefix)
        elif tag == "ERROR":
            prefix = pal.red(prefix)
        else:
            prefix = pal.cyan(prefix)
    return "{0} {1}".format(prefix, text)
