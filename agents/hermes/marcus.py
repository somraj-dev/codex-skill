#!/usr/bin/env python3
"""
Marcus Phase 3 — Terminal-Native Performance & Strategy Intelligence CLI.

Strictly read-only. Never executes orders, modifies risk limits, or writes state.
Supports compact ASCII +---+---+ tables, ANSI color coding, and --json output.
"""

import argparse
import json
import os
import shlex
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(os.path.dirname(_HERE))
_DEFAULT_BASE_DIR = os.path.join(_REPO_ROOT, "trader")
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import bus  # noqa: E402
import integrations  # noqa: E402
import memory  # noqa: E402
import nl_router  # noqa: E402
import phase3_discovery as p3_disc  # noqa: E402
import phase3_loop as p3_loop  # noqa: E402
import phase3_memory as p3_mem  # noqa: E402
import phase3_robustness as p3_rob  # noqa: E402
import phase3_validation as p3_val  # noqa: E402
import phase4_cli as p4_cli  # noqa: E402
import registry  # noqa: E402
import runtime  # noqa: E402
import session as session_mod  # noqa: E402
from cli import stage2_handlers as s2_handlers  # noqa: E402
from cli import stage3_handlers as s3_handlers  # noqa: E402
from cli import session_manager as s3_sm  # noqa: E402
from cli import query_router as s3_qr  # noqa: E402
from cli import codex_ui  # noqa: E402
from cli import interactive_shell as p7_shell  # noqa: E402
from cli import phase7_handlers as p7_handlers  # noqa: E402
from intelligence import (  # noqa: E402
    build_agents_activity,
    build_backtest_report,
    build_journal_view,
    build_performance,
    build_portfolio_view,
    build_report,
    build_risk_report,
    build_strategies_performance,
    build_stress_test_report,
    build_trades_summary,
    default_paths,
)


def _enable_windows_ansi():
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


class _Palette(object):
    def __init__(self, use_color=True):
        self.use_color = bool(use_color) and not os.environ.get("NO_COLOR")
        if self.use_color:
            _enable_windows_ansi()

    def _wrap(self, code, text):
        if not self.use_color:
            return str(text)
        return "\033[{0}m{1}\033[0m".format(code, text)

    def green(self, text):
        return self._wrap("32", text)

    def red(self, text):
        return self._wrap("31", text)

    def dim(self, text):
        return self._wrap("2", text)

    def yellow(self, text):
        return self._wrap("33", text)

    def cyan(self, text):
        return self._wrap("36", text)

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


def _strip_ansi(text):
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


def _vlen(text):
    return len(_strip_ansi(text))


def _pad(text, width, align="left"):
    s = str(text)
    pad_n = max(0, width - _vlen(s))
    if align == "right":
        return (" " * pad_n) + s
    return s + (" " * pad_n)


def render_table(headers, rows, alignments=None, totals_row=None):
    """Render a compact +---+---+ ASCII table matching terminal style."""
    if alignments is None:
        alignments = ["left"] * len(headers)
    all_rows = [headers] + list(rows)
    if totals_row is not None:
        all_rows.append(totals_row)

    widths = []
    for idx in range(len(headers)):
        w = max(_vlen(r[idx]) if idx < len(r) else 0 for r in all_rows)
        widths.append(w)

    sep = "+" + "+".join("-" * (w + 2) for w in widths) + "+"
    lines = [sep]
    hdr_cells = [" " + _pad(headers[i], widths[i], alignments[i]) + " " for i in range(len(headers))]
    lines.append("|" + "|".join(hdr_cells) + "|")
    lines.append(sep)
    for r in rows:
        cells = [" " + _pad(r[i] if i < len(r) else "", widths[i], alignments[i]) + " " for i in range(len(headers))]
        lines.append("|" + "|".join(cells) + "|")
    if totals_row is not None:
        lines.append(sep)
        t_cells = [
            " " + _pad(totals_row[i] if i < len(totals_row) else "", widths[i], alignments[i]) + " "
            for i in range(len(headers))
        ]
        lines.append("|" + "|".join(t_cells) + "|")
    lines.append(sep)
    return "\n".join(lines)


def _fmt_money(val):
    if val is None:
        return "N/A"
    return "${0:,.2f}".format(float(val))


def _fmt_num(val, suffix=""):
    if val is None:
        return "N/A"
    return "{0}{1}".format(val, suffix)


def _fmt_kv_block(title, pairs):
    lines = [title, "-" * len(title)]
    max_k = max((len(k) for k, _ in pairs), default=10)
    for k, v in pairs:
        lines.append("{0:<{w}} = {1}".format(k, v, w=max_k))
    return "\n".join(lines)


def format_report(data, pal):
    lines = [
        pal.bold("MARCUS CONSOLIDATED REPORT [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0} | PERIOD: {1}".format(data["as_of"], data["period"]),
        "",
    ]
    rows = [
        ["Executed Trades (Total)", str(data["executed_trades_total"])],
        ["Closed / Open Trades", "{0} / {1}".format(data["closed_trades"], data["open_trades"])],
        ["Winning / Losing Trades", "{0} / {1}".format(pal.green(str(data["winning_trades"])), pal.red(str(data["losing_trades"])))],
        ["Realized P&L", pal.pnl(data["realized_pnl"])],
        ["Unrealized P&L", pal.pnl(data["unrealized_pnl"])],
        ["Net P&L", pal.pnl(data["net_pnl"])],
        ["Win Rate", _fmt_num(data["win_rate_pct"], "%")],
        ["Profit Factor", _fmt_num(data["profit_factor"])],
        [
            "Max Drawdown",
            pal.red("{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]))
            if data["max_drawdown_usd"] > 0
            else "{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]),
        ],
        ["Risk Violations", pal.yellow(str(data["risk_violations"])) if data["risk_violations"] else "0"],
        ["Strategies Evaluated", str(data["strategies_evaluated"])],
        ["Backtests Completed", str(data["backtests_completed"])],
        ["Stress Tests Completed", str(data["stress_tests_completed"])],
    ]
    lines.append(render_table(["METRIC", "VALUE"], rows, ["left", "right"]))
    ag = data["agent_activity"]
    lines.append("")
    lines.append(
        _fmt_kv_block(
            "AGENT & PORTFOLIO SUMMARY",
            [
                ("PORTFOLIO EQUITY", pal.yellow(_fmt_money(data["total_equity"]))),
                ("CASH BALANCE", pal.yellow(_fmt_money(data["cash"]))),
                ("HERMES TASKS", str(ag["hermes_tasks"])),
                ("CODEX TASKS", str(ag["codex_tasks"])),
                ("MARCUS TASKS", str(ag["marcus_tasks"])),
                ("FAILED TASKS", pal.red(str(ag["failed_tasks"])) if ag["failed_tasks"] else "0"),
                ("DUPLICATES IGNORED", str(data["duplicate_fills_ignored"])),
            ],
        )
    )
    return "\n".join(lines)


def format_performance(data, pal):
    lines = [
        pal.bold("MARCUS PERFORMANCE [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0} | PERIOD: {1}".format(data["as_of"], data["period"]),
        "",
        _fmt_kv_block(
            "P&L & METRICS",
            [
                ("REALIZED P&L", pal.pnl(data["realized_pnl"])),
                ("UNREALIZED P&L", pal.pnl(data["unrealized_pnl"])),
                ("NET P&L", pal.pnl(data["net_pnl"])),
                ("GROSS PROFIT", pal.green(_fmt_money(data["gross_profit"]))),
                ("GROSS LOSS", pal.red(_fmt_money(data["gross_loss"]))),
                ("WIN RATE", _fmt_num(data["win_rate_pct"], "%")),
                ("AVG WIN", pal.pnl(data["avg_win"])),
                ("AVG LOSS", pal.pnl(data["avg_loss"])),
                ("PROFIT FACTOR", _fmt_num(data["profit_factor"])),
                ("AVG HOLDING HRS", _fmt_num(data["avg_holding_hours"], "h")),
                (
                    "MAX DRAWDOWN",
                    pal.red("{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]))
                    if data["max_drawdown_usd"] > 0
                    else "{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]),
                ),
            ],
        ),
        "",
    ]
    ls = data["long_vs_short"]
    ls_rows = [
        ["LONG", str(ls["long"]["trades"]), pal.pnl(ls["long"]["net_pnl"])],
        ["SHORT", str(ls["short"]["trades"]), pal.pnl(ls["short"]["net_pnl"])],
    ]
    lines.append(render_table(["SIDE", "TRADES", "NET P&L"], ls_rows, ["left", "right", "right"]))

    if data["by_strategy"]:
        lines.append("")
        st_rows = [
            [k, str(v["trades"]), str(v["wins"]), str(v["losses"]), pal.pnl(v["net_pnl"])]
            for k, v in sorted(data["by_strategy"].items())
        ]
        lines.append(render_table(["STRATEGY", "TRADES", "WIN", "LOSS", "NET P&L"], st_rows, ["left", "right", "right", "right", "right"]))

    if data["by_agent"]:
        lines.append("")
        ag_rows = [
            [k, str(v["trades"]), str(v["wins"]), pal.pnl(v["net_pnl"])]
            for k, v in sorted(data["by_agent"].items())
        ]
        lines.append(render_table(["AGENT", "TRADES", "WIN", "NET P&L"], ag_rows, ["left", "right", "right", "right"]))

    if data["daily_pnl"]:
        lines.append("")
        d_rows = [[d["date"], pal.pnl(d["net_pnl"])] for d in data["daily_pnl"]]
        lines.append(render_table(["DATE", "NET P&L"], d_rows, ["left", "right"]))

    return "\n".join(lines)


def format_trades_summary(data, pal):
    lines = [
        pal.bold("MARCUS TRADES SUMMARY [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0} | AGENT: {1}".format(data["as_of"], data.get("agent_filter", "all")),
        "EXECUTED={0} | CLOSED={1} | OPEN={2} | WIN={3} | LOSS={4} | BE={5} | REJECTED={6}".format(
            data["executed_trades_total"],
            data["closed_count"],
            data["open_count"],
            data["winning_count"],
            data["losing_count"],
            data["breakeven_count"],
            pal.yellow(str(data["rejected_opportunities_count"])) if data["rejected_opportunities_count"] else "0",
        ),
        "",
    ]
    if data["closed_trades"]:
        c_rows = [
            [
                str(t["symbol"]),
                str(t["qty"]),
                _fmt_money(t["entry_price"]),
                _fmt_money(t["exit_price"]),
                pal.pnl(t["realized_pnl"]),
                _fmt_money(t["fees"]),
                _fmt_money(t["slippage_est"]),
                str(t["strategy"]),
                str(t["agent"]),
                str(t["timestamp"])[:19],
            ]
            for t in data["closed_trades"]
        ]
        lines.append("CLOSED TRADES")
        lines.append(
            render_table(
                ["SYMBOL", "QTY", "ENTRY", "EXIT", "REALIZED P&L", "FEES", "SLIPPAGE", "STRATEGY", "AGENT", "TIMESTAMP"],
                c_rows,
                ["left", "right", "right", "right", "right", "right", "right", "left", "left", "left"],
            )
        )
    else:
        lines.append("CLOSED TRADES: None")

    if data["open_positions"]:
        lines.append("")
        lines.append("OPEN POSITIONS")
        o_rows = [
            [
                str(p["symbol"]),
                str(p["qty"]),
                _fmt_money(p["avg_entry"]),
                _fmt_money(p.get("current_price", p.get("mark_price"))),
                _fmt_money(p["market_value"]),
                pal.pnl(p["unrealized_pnl"]),
                str(p.get("strategy", "paper_sim")),
                str(p.get("agent", "marcus")),
            ]
            for p in data["open_positions"]
        ]
        lines.append(
            render_table(
                ["SYMBOL", "QTY", "AVG ENTRY", "MARK", "MKT VALUE", "UNREALIZED", "STRATEGY", "AGENT"],
                o_rows,
                ["left", "right", "right", "right", "right", "right", "left", "left"],
            )
        )

    if data["rejected_opportunities"]:
        lines.append("")
        lines.append(pal.yellow("REJECTED OPPORTUNITIES (Excluded from executed trades)"))
        r_rows = [
            [str(r.get("symbol") or "N/A"), str(r.get("strategy") or "N/A"), str(r.get("reason") or "rejected"), str(r.get("timestamp") or "")[:19]]
            for r in data["rejected_opportunities"]
        ]
        lines.append(render_table(["SYMBOL", "STRATEGY", "REASON", "TIMESTAMP"], r_rows, ["left", "left", "left", "left"]))

    return "\n".join(lines)


def format_strategies_performance(data, pal):
    lines = [
        pal.bold("MARCUS STRATEGY LEADERBOARD"),
        "AS OF: {0}".format(data["as_of"]),
        "",
    ]
    if not data["leaderboard"]:
        lines.append("No strategy records found.")
        return "\n".join(lines)

    rows = []
    warnings_list = []
    for s in data["leaderboard"]:
        rows.append([
            str(s["strategy_id"]),
            str(s["version"]),
            str(s["trades"]),
            _fmt_num(s["win_rate_pct"], "%"),
            pal.pnl(s["net_pnl"]),
            _fmt_num(s["profit_factor"]),
            _fmt_money(s["max_drawdown_usd"]),
            _fmt_num(s["avg_rr"], "R"),
            str(s["backtest_status"]),
            str(s["oos_status"]),
            str(s["walk_forward_status"]),
            str(s["stress_test_status"]),
        ])
        if s["warnings"]:
            warnings_list.append("{0}: {1}".format(s["strategy_id"], ", ".join(s["warnings"])))

    lines.append(
        render_table(
            ["STRATEGY", "VER", "TRADES", "WIN%", "NET P&L", "PF", "MAX DD", "AVG RR", "BT", "OOS", "WF", "STRESS"],
            rows,
            ["left", "left", "right", "right", "right", "right", "right", "right", "left", "left", "left", "left"],
        )
    )
    if warnings_list:
        lines.append("")
        lines.append(pal.yellow("WARNINGS:"))
        for w in warnings_list:
            lines.append("  - " + pal.yellow(w))
    return "\n".join(lines)


def format_backtest_report(data, pal):
    lines = [
        pal.bold("MARCUS BACKTEST REPORT"),
        "AS OF: {0}".format(data["as_of"]),
        pal.yellow("NOTE: " + data["note"]),
        "TOTAL={0} | PASSED={1} | REJECTED={2}".format(
            data["total_backtests"],
            pal.green(str(data["passed_count"])),
            pal.red(str(data["rejected_count"])),
        ),
        "",
    ]
    if not data["backtests"]:
        lines.append("No backtest records found (N/A).")
        return "\n".join(lines)

    rows = []
    for b in data["backtests"]:
        rows.append([
            str(b.get("strategy", "N/A")),
            str(b.get("version", "N/A")),
            str(b.get("status", "N/A")),
            str(b.get("sample_size", "N/A")),
            str(b.get("in_sample_return_pct", "N/A")),
            str(b.get("oos_return_pct", "N/A")),
            str(b.get("walk_forward_status", "N/A")),
            str(b.get("slippage_bps", "N/A")),
            str(b.get("commission", "N/A")),
            str(b.get("rejection_reason") or "-"),
        ])
    lines.append(
        render_table(
            ["STRATEGY", "VER", "STATUS", "N", "IS%", "OOS%", "WF", "SLIP(bps)", "COMM", "REJECTION"],
            rows,
            ["left", "left", "left", "right", "right", "right", "left", "right", "right", "left"],
        )
    )
    return "\n".join(lines)


def format_risk_report(data, pal):
    lines = [
        pal.bold("MARCUS RISK REPORT [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0}".format(data["as_of"]),
        "",
        _fmt_kv_block(
            "EXPOSURE & DRAWDOWN",
            [
                ("PORTFOLIO EQUITY", pal.yellow(_fmt_money(data["portfolio_equity"]))),
                (
                    "MAX DRAWDOWN",
                    pal.red("{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]))
                    if data["max_drawdown_usd"] > 0
                    else "{0} ({1}%)".format(_fmt_money(data["max_drawdown_usd"]), data["max_drawdown_pct"]),
                ),
                ("GROSS EXPOSURE", pal.yellow("{0} ({1}%)".format(_fmt_money(data["gross_exposure_usd"]), data["gross_exposure_pct"]))),
                ("NET EXPOSURE", pal.yellow(_fmt_money(data["net_exposure_usd"]))),
                ("LONG / SHORT EXP", "{0} / {1}".format(_fmt_money(data["long_exposure_usd"]), _fmt_money(data["short_exposure_usd"]))),
                ("MAX LOSS STREAK", str(data["max_loss_streak"])),
                ("LARGEST LOSS", pal.red(_fmt_money(data["largest_losing_trade"])) if data["largest_losing_trade"] < 0 else "$0.00"),
                ("VAR (95%)", str(data["var_95_trade_usd"])),
                ("EXPECTED SHORTFALL", str(data["expected_shortfall_95_usd"])),
                ("RISK VIOLATIONS", pal.yellow(str(data["risk_limit_violations"])) if data["risk_limit_violations"] else "0"),
            ],
        ),
    ]
    if data["position_concentration"]:
        lines.append("")
        p_rows = [
            [str(p["symbol"]), "{0}%".format(p["weight_pct"]), str(p["risk_at_stop_usd"])]
            for p in data["position_concentration"]
        ]
        lines.append(render_table(["SYMBOL", "WEIGHT%", "RISK AT STOP ($)"], p_rows, ["left", "right", "right"]))
    return "\n".join(lines)


def format_stress_test_report(data, pal):
    a = data["assumptions"]
    mc = data["monte_carlo"]
    lines = [
        pal.bold("MARCUS STRESS-TEST REPORT"),
        "AS OF: {0}".format(data["as_of"]),
        pal.yellow("DISCLAIMER: " + data["disclaimer"]),
        "ASSUMPTIONS: seed={0} | simulations={1} | max_daily_loss=${2:.2f}".format(
            a["seed"], a["simulations"], a["max_daily_loss_usd"]
        ),
        "",
    ]
    s_rows = [
        [str(s["name"]), str(s["type"]), pal.pnl(s["impact_usd"])]
        for s in data["scenarios"]
    ]
    lines.append(render_table(["SCENARIO", "TYPE", "EST IMPACT ($)"], s_rows, ["left", "left", "right"]))
    lines.append("")
    lines.append(
        _fmt_kv_block(
            "MONTE CARLO ({0})".format(mc["type"]),
            [
                ("STATUS", str(mc["status"])),
                ("WORST SIM DRAWDOWN", _fmt_money(mc["worst_case_simulated_dd_usd"])),
                ("BREACH LIMIT PROB", _fmt_num(mc["breach_daily_limit_prob_pct"], "%")),
                ("SURVIVAL RATE", _fmt_num(mc["survival_rate_pct"], "%")),
            ],
        )
    )
    return "\n".join(lines)


def format_agents_activity(data, pal):
    lines = [
        pal.bold("MARCUS AGENTS ACTIVITY & TRACEABILITY"),
        "AS OF: {0}".format(data["as_of"]),
        "",
    ]
    rows = [
        ["Hermes Research Tasks", str(data["hermes_research_tasks"])],
        ["Hypotheses Discovered", str(data["hypotheses_discovered"])],
        ["Codex Tasks Assigned", str(data["codex_tasks_assigned"])],
        ["Strategies Evaluated", str(data["strategies_evaluated"])],
        ["Backtests Completed", str(data["backtests_completed"])],
        ["Strategies Rejected", str(data["strategies_rejected"])],
        ["Risk Approvals / Rejections", "{0} / {1}".format(data["risk_approvals"], data["risk_rejections"])],
        ["Paper Executions", str(data["paper_executions"])],
        ["Failed / Retried Tasks", "{0} / {1}".format(data["failed_tasks"], data["retried_tasks"])],
        ["Uptime Cycles (Telemetry)", str(data["uptime_cycles"])],
        ["Journal Entries", str(data["journal_entries"])],
    ]
    lines.append(render_table(["METRIC", "COUNT"], rows, ["left", "right"]))

    if data["recent_traces"]:
        lines.append("")
        t_rows = [
            [
                str(t.get("task_id") or ""),
                str(t.get("hypothesis_id") or "-"),
                str(t.get("task_type") or ""),
                str(t.get("owner") or ""),
                str(t.get("status") or ""),
                str(t.get("retries") or 0),
            ]
            for t in data["recent_traces"]
        ]
        lines.append(render_table(["TASK ID", "HYPOTHESIS", "TYPE", "OWNER", "STATUS", "RETRIES"], t_rows, ["left", "left", "left", "left", "left", "right"]))

    return "\n".join(lines)


def format_portfolio(data, pal):
    lines = [
        pal.bold("MARCUS PAPER PORTFOLIO [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0}".format(data["as_of"]),
        "",
        _fmt_kv_block(
            "ACCOUNT SUMMARY",
            [
                ("TOTAL EQUITY", pal.yellow(_fmt_money(data["total_equity"]))),
                ("CASH BALANCE", pal.yellow("{0} ({1}%)".format(_fmt_money(data["cash"]), data["cash_pct"]))),
                ("INVESTED VALUE", pal.yellow("{0} ({1}%)".format(_fmt_money(data["invested_value"]), data["invested_pct"]))),
                ("REALIZED P&L", pal.pnl(data["realized_pnl"])),
                ("UNREALIZED P&L", pal.pnl(data["unrealized_pnl"])),
                ("NET P&L", pal.pnl(data["net_pnl"])),
                ("OPEN POSITIONS", str(data["open_positions_count"])),
            ],
        ),
    ]
    if data["positions"]:
        lines.append("")
        p_rows = [
            [
                str(p["symbol"]),
                str(p["qty"]),
                _fmt_money(p["avg_entry"]),
                _fmt_money(p.get("current_price", p.get("mark_price"))),
                _fmt_money(p["market_value"]),
                pal.pnl(p["unrealized_pnl"]),
                str(p.get("strategy", "paper_sim")),
                str(p.get("agent", "marcus")),
            ]
            for p in data["positions"]
        ]
        lines.append(
            render_table(
                ["SYMBOL", "QTY", "AVG ENTRY", "PRICE", "MKT VALUE", "UNREALIZED", "STRATEGY", "AGENT"],
                p_rows,
                ["left", "right", "right", "right", "right", "right", "left", "left"],
            )
        )
    else:
        lines.append("")
        lines.append("OPEN POSITIONS: None")
    return "\n".join(lines)


def format_journal(data, pal):
    lines = [
        pal.bold("MARCUS TRADE JOURNAL [MODE: {0}]".format(data["account_mode"])),
        "AS OF: {0} | TOTAL ENTRIES: {1}".format(data["as_of"], data["total_entries"]),
        "",
    ]
    if data["by_stage"]:
        s_rows = [[k, str(v)] for k, v in sorted(data["by_stage"].items())]
        lines.append(render_table(["STAGE", "COUNT"], s_rows, ["left", "right"]))
        lines.append("")
    if data["recent_entries"]:
        e_rows = [
            [
                str(e["timestamp"])[:19],
                str(e["stage"]),
                str(e["symbol"]),
                str(e["strategy"]),
                str(e["status"]),
                str(e["detail"]),
            ]
            for e in data["recent_entries"]
        ]
        lines.append(
            render_table(
                ["TIMESTAMP", "STAGE", "SYMBOL", "STRATEGY", "STATUS", "DETAIL"],
                e_rows,
                ["left", "left", "left", "left", "left", "left"],
            )
        )
    else:
        lines.append("No journal entries found.")
    return "\n".join(lines)


_CLI_COMMANDS = (
    "report", "performance", "trades", "strategies",
    "backtest", "risk", "stress-test", "agents", "portfolio", "journal",
    "tasks", "memory", "objective", "lineage", "audit", "system",
    "research", "hypotheses", "strategy", "experiments", "optimize",
    "validate", "robustness", "tournament", "candidates", "strategy-history",
    "block-bootstrap", "portfolio-research", "regime-report", "portfolio-risk",
)


def format_phase3_store(title, records, cols, extractor, pal):
    lines = [pal.bold("{0} ({1})".format(title, len(records)))]
    if not records:
        lines.append("No records found.")
        return "\n".join(lines)
    rows = [extractor(r) for r in records[-20:]]
    lines.append(render_table(cols, rows))
    return "\n".join(lines)


def format_research_loop(data, pal):
    lines = [
        pal.bold("MARCUS PHASE 3 RESEARCH LOOP [{0}]".format(data.get("objective_id", "-"))),
        "Status: {0} | Hypotheses: {1} | Deferred: {2} | Risk Verdict: {3}".format(
            data.get("status"), data.get("hypotheses_count", 0),
            data.get("deferred_count", 0), data.get("risk_verdict", "N/A"),
        ),
    ]
    trn = data.get("tournament") or {}
    if trn.get("rankings"):
        lines.append("")
        lines.append(pal.bold("TOURNAMENT RANKINGS ({0})".format(trn.get("tournament_id"))))
        rows = [
            [r["strategy_id"], r["family"], r["verdict"], str(r["composite_score"]), str(r["oos_sharpe"]), str(r["max_drawdown_pct"]) + "%"]
            for r in trn["rankings"]
        ]
        lines.append(render_table(["STRATEGY", "FAMILY", "VERDICT", "SCORE", "OOS SHARPE", "MAX DD"], rows))
    if data.get("paper_candidate"):
        pc = data["paper_candidate"]
        lines.append("")
        lines.append(pal.green("QUALIFIED PAPER CANDIDATE: {0} ({1} {2})".format(pc["candidate_id"], pc["strategy_id"], pc["symbol"])))
    return "\n".join(lines)


def format_agents_registry(agents_list, show_capabilities=False, pal=None):
    lines = [pal.bold("MARCUS MULTI-AGENT RUNTIME")]
    if show_capabilities:
        rows = [
            [
                a["name"],
                a["availability"],
                ", ".join(a["supported_capabilities"]),
                ", ".join(a["required_engines"]),
                a["permission_level"],
            ]
            for a in agents_list
        ]
        lines.append(render_table(["AGENT", "STATE", "CAPABILITIES", "ENGINES", "PERMISSION"], rows))
    else:
        rows = [
            [
                a["name"],
                pal.green(a["availability"]) if a["availability"] == "AVAILABLE" else pal.red(a["availability"]),
                a["role"],
                ", ".join(a["missing_engines"]) if a["missing_engines"] else "none",
                a["version"],
            ]
            for a in agents_list
        ]
        lines.append(render_table(["AGENT", "AVAILABILITY", "ROLE", "MISSING ENGINES", "VERSION"], rows))
    return "\n".join(lines)


def format_tasks_view(data, pal):
    tasks = data.get("tasks") or []
    lines = [pal.bold("MARCUS TASK PIPELINE ({0} tasks)".format(len(tasks)))]
    if not tasks:
        lines.append("No tasks recorded.")
        return "\n".join(lines)
    rows = [
        [
            t.get("task_id", ""),
            t.get("task_type", ""),
            str(t.get("status") or bus.canonical_lifecycle_state(t.get("status"))),
            str(t.get("created_at") or "-")[:19],
            str(t.get("updated_at") or "-")[:19],
            str(t.get("failure_reason") or t.get("error_details") or "-")[:40],
        ]
        for t in tasks[-30:]
    ]
    lines.append(render_table(["TASK ID", "TYPE", "STATUS", "CREATED", "UPDATED", "FAILURE / DETAIL"], rows))
    return "\n".join(lines)


def format_memory_view(data, pal):
    results = data.get("results") or []
    lines = [pal.bold("MARCUS PERSISTENT MEMORY ({0} record(s))".format(len(results)))]
    if not results:
        lines.append("No matching memory records found.")
        return "\n".join(lines)
    rows = [
        [
            str(r.get("_category", data.get("category", "-"))),
            str(r.get("strategy_id") or r.get("hypothesis_id") or r.get("experiment_id") or r.get("task_id") or "-"),
            str(r.get("symbol") or "-"),
            str(r.get("strategy_name") or r.get("verdict") or r.get("status") or "-"),
            str(r.get("recorded_at", ""))[:19],
        ]
        for r in results[:30]
    ]
    lines.append(render_table(["CATEGORY", "ARTIFACT/TASK", "SYMBOL", "DETAIL", "RECORDED AT"], rows))
    return "\n".join(lines)


def format_objective_view(data, pal):
    if "objectives" in data:
        objs = data["objectives"]
        lines = [pal.bold("MARCUS OBJECTIVES ({0})".format(len(objs)))]
        if not objs:
            lines.append("No objectives recorded.")
            return "\n".join(lines)
        rows = [
            [
                o.get("artifact_id", "-"),
                str((o.get("payload") or {}).get("mode", "-")),
                str((o.get("payload") or {}).get("market", "-")),
                str((o.get("payload") or {}).get("objective", ""))[:50],
                str(o.get("created_at", ""))[:19],
            ]
            for o in objs[-20:]
        ]
        lines.append(render_table(["OBJECTIVE ID", "MODE", "MKT", "OBJECTIVE", "CREATED AT"], rows))
        return "\n".join(lines)

    lines = [
        pal.bold("MARCUS OBJECTIVE EXECUTION [{0}]".format(data.get("objective_id", "-"))),
        "Status: {0}".format(data.get("status")),
    ]
    if data.get("reason"):
        lines.append("Reason: {0}".format(data["reason"]))
    if data.get("tasks"):
        lines.append("")
        lines.append(format_tasks_view({"tasks": data["tasks"]}, pal))
    return "\n".join(lines)


def format_lineage_view(data, pal):
    if not data.get("found"):
        return pal.yellow("Lineage artifact not found: {0}".format(data.get("artifact_id")))
    lines = [pal.bold("MARCUS ARTIFACT LINEAGE: {0}".format(data["artifact_id"]))]
    rows = [
        [
            n["artifact_id"],
            n["artifact_type"].upper(),
            ",".join(n.get("parent_ids") or []) or "-",
            str(n.get("created_at", ""))[:19],
            json.dumps(n.get("payload") or {}, separators=(",", ":"))[:60],
        ]
        for n in data.get("chain") or []
    ]
    lines.append(render_table(["ARTIFACT ID", "TYPE", "PARENTS", "CREATED AT", "SUMMARY"], rows))
    return "\n".join(lines)


def format_audit_view(data, pal):
    events = data.get("events") or []
    lines = [pal.bold("MARCUS AUDIT LOG ({0} event(s))".format(len(events)))]
    if not events:
        lines.append("No audit events recorded.")
        return "\n".join(lines)
    rows = [
        [
            str(e.get("timestamp", ""))[:19],
            str(e.get("event_type", "")),
            str(e.get("actor", "")),
            str(e.get("task_id") or "-"),
            str(e.get("objective_id") or "-"),
        ]
        for e in events[-30:]
    ]
    lines.append(render_table(["TIMESTAMP", "EVENT", "ACTOR", "TASK ID", "OBJECTIVE"], rows))
    return "\n".join(lines)


def format_system_agents(data, pal):
    lines = [pal.bold("MARCUS SYSTEM & INTEGRATIONS")]
    ext_rows = [
        [
            e["integration"].upper(),
            e["state"],
            str(e.get("installed")),
            str(e.get("configured")),
            str(e.get("connected")),
            str(e.get("error") or "-"),
        ]
        for e in data.get("integrations") or []
    ]
    lines.append(render_table(["INTEGRATION", "STATE", "INSTALLED", "CONFIGURED", "CONNECTED", "DETAIL"], ext_rows))
    lines.append("")
    lines.append(format_agents_registry(data.get("agents") or [], show_capabilities=False, pal=pal))
    lines.append("")
    lines.append(_fmt_kv_block("EXECUTION POLICY", [
        ("Mode", "PAPER"),
        ("Live Trading", "LOCKED" if not data["policy"].get("live_trading") else "UNLOCKED"),
        ("Risk Engine", "ACTIVE" if data["policy_safe"] else "FAIL-CLOSED"),
        ("Approval Policy", "ENFORCED" if data["policy"].get("require_explicit_user_yes") else "DISABLED"),
    ]))
    return "\n".join(lines)


def format_shell_banner(sess, health, pal):
    bar = "=" * 58
    lines = [
        pal.bold(bar),
        pal.bold("                  MARCUS QUANT TERMINAL"),
        pal.bold(bar),
        "",
        "Version: 3.0",
        "Mode: {0}".format(pal.yellow(sess["mode"])),
        "Hermes: {0}".format(health["hermes"]),
        "Codex: {0}".format(health["codex"]),
        "Risk Engine: {0}".format(pal.green(health["risk_engine"]) if "ACTIVE" in health["risk_engine"] else pal.red(health["risk_engine"])),
        "Execution: {0}".format(pal.yellow(health["execution"])),
        "",
        "Session: {0}".format(sess["session_id"]),
    ]
    if sess.get("recovery_note"):
        lines.append(pal.yellow("Recovery: " + sess["recovery_note"]))
    lines.append("")
    lines.append("Type /help for available commands.")
    return "\n".join(lines)


def format_nl_plan(plan, pal):
    bar = "-" * 58
    lines = [
        pal.bold("MARCUS PLAN"),
        bar,
        "Objective: {0}".format(plan["objective"]),
    ]
    if plan.get("plan_steps"):
        lines.append("")
        lines.append("Required operations:")
        for idx, step in enumerate(plan["plan_steps"], 1):
            lines.append("  {0}. {1}".format(idx, step))
    if plan.get("subsystems"):
        lines.append("")
        lines.append("Subsystems:")
        for sub in plan["subsystems"]:
            mark = "x" if sub["available"] else " "
            lines.append("  [{0}] {1}".format(mark, sub["name"]))
    lines.append("")
    lines.append("Execution Mode: {0}".format(plan["execution_mode"]))
    lines.append(bar)
    return "\n".join(lines)


def _format_nl_result(res, pal):
    if not res.get("supported"):
        return "\n".join([
            pal.yellow(res.get("message") or "[UNSUPPORTED] This operation is not currently implemented."),
            "Reason: {0}".format(res.get("reason") or "Unsupported"),
        ])
    intent = res.get("intent")
    data = res.get("data")
    if intent == "best_strategies":
        return format_strategies_performance(data, pal)
    if intent == "backtest_strategies":
        return format_backtest_report(data, pal)
    if intent == "risk_adjusted_comparison":
        return format_strategies_performance(data["strategies"], pal) + "\n\n" + format_risk_report(data["risk"], pal)
    if intent == "monte_carlo_stress":
        return format_stress_test_report(data, pal)
    if intent == "performance":
        return format_performance(data, pal)
    if intent == "paper_trades":
        return format_trades_summary(data, pal)
    if intent == "portfolio_risk":
        return format_risk_report(data, pal)
    if intent == "agents_activity":
        return format_agents_activity(data, pal)
    if intent == "portfolio_overview":
        return format_portfolio(data, pal)
    if intent == "journal_view":
        return format_journal(data, pal)
    if intent == "analyze_losing_trades":
        lines = [
            pal.bold("MARCUS LOSING TRADES ANALYSIS [MODE: PAPER]"),
            "LOSING TRADES: {0} | TOTAL REALIZED LOSS: {1}".format(
                pal.red(str(data["losing_trades_count"])),
                pal.pnl(data["total_realized_loss"]),
            ),
        ]
        if data["losing_trades"]:
            rows = [
                [t["symbol"], str(t["qty"]), pal.pnl(t["realized_pnl"]), str(t["strategy"]), str(t["agent"]), str(t["timestamp"])[:19]]
                for t in data["losing_trades"]
            ]
            lines.append(render_table(["SYMBOL", "QTY", "REALIZED P&L", "STRATEGY", "AGENT", "TIMESTAMP"], rows, ["left", "right", "right", "left", "left", "left"]))
        else:
            lines.append("No losing closed paper trades recorded.")
        return "\n".join(lines)
    if intent == "multi_agent_objective":
        return format_objective_view(data, pal)
    if intent == "research_momentum":
        t = data["task"]
        bt = data["existing_backtests"]
        return "\n".join([
            pal.green(res["message"]),
            "Task Status: {0} | Assigned To: {1}".format(t["status"], t.get("assigned_to")),
            "Existing Backtests Recorded: {0}".format(bt["total_backtests"]),
        ])
    return json.dumps(data, indent=2)


def _dispatch_command(args, pal):
    paths = default_paths(args.base_dir)
    if args.command == "report":
        data = build_report(paths, period=args.period)
        return data, format_report(data, pal)
    if args.command == "performance":
        data = build_performance(paths, period=args.period, since=args.since)
        return data, format_performance(data, pal)
    if args.command == "trades":
        if getattr(args, "attribution", False):
            from paper_execution import PaperExecutionEngine
            eng = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=os.path.join(_HERE, "permissions.yaml"))
            attr = eng.attribution_report()
            return attr, "TRADE ATTRIBUTION: closed_trades={0} | realized_pnl={1} | total_costs={2}".format(
                attr["portfolio"]["closed_trades"], attr["portfolio"]["realized_pnl"], attr["portfolio"]["total_costs"]
            )
        data = build_trades_summary(paths, agent=args.agent)
        return data, format_trades_summary(data, pal)
    if args.command == "strategies":
        if getattr(args, "paper_performance", False):
            from paper_execution import PaperExecutionEngine
            eng = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=os.path.join(_HERE, "permissions.yaml"))
            attr = eng.attribution_report()
            return attr["strategies"], json.dumps(attr["strategies"], indent=2)
        data = build_strategies_performance(paths)
        return data, format_strategies_performance(data, pal)
    if args.command == "backtest":
        data = build_backtest_report(paths)
        return data, format_backtest_report(data, pal)
    if args.command == "risk":
        if getattr(args, "portfolio", False):
            from paper_execution import PaperExecutionEngine
            eng = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=os.path.join(_HERE, "permissions.yaml"))
            rk = eng.portfolio_risk()
            return rk, json.dumps(rk, indent=2)
        data = build_risk_report(paths)
        return data, format_risk_report(data, pal)
    if args.command == "stress-test":
        data = build_stress_test_report(paths, seed=args.seed, simulations=args.simulations)
        return data, format_stress_test_report(data, pal)
    if args.command == "agents":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        if getattr(args, "status", False) or getattr(args, "capabilities", False):
            agents_list = registry.list_agents(permissions_path=perms_path)
            return {"agents": agents_list}, format_agents_registry(
                agents_list, show_capabilities=bool(getattr(args, "capabilities", False)), pal=pal
            )
        data = build_agents_activity(paths)
        return data, format_agents_activity(data, pal)
    if args.command == "tasks":
        from task_lifecycle import PersistentTaskRegistry
        reg = PersistentTaskRegistry(base_dir=args.base_dir)
        status_filter = getattr(args, "status", None)
        if getattr(args, "running", False):
            status_filter = "RUNNING"
        sup_tasks = reg.list_tasks(status=status_filter, limit=50)
        if getattr(args, "failed", False):
            sup_tasks = [t for t in reg.list_tasks(limit=100) if t.get("status") in ("FAILED", "CANCELLED", "PARTIALLY_COMPLETED")]
        if not sup_tasks and os.path.isfile(paths["tasks"]):
            q_doc = bus._read_queue(paths["tasks"])
            legacy = list(q_doc.get("tasks") or [])
            if getattr(args, "running", False):
                legacy = [t for t in legacy if t.get("status") == "running"]
            elif getattr(args, "failed", False):
                legacy = [t for t in legacy if t.get("status") in ("failed", "rejected", "blocked", "timed_out")]
            elif status_filter:
                legacy = [t for t in legacy if str(t.get("status", "")).upper() == str(status_filter).upper()]
            sup_tasks = legacy
        data = {"tasks": sup_tasks, "source": "PersistentTaskRegistry"}
        return data, format_tasks_view(data, pal)
    if args.command == "memory":
        if getattr(args, "strategies", False):
            loaded = memory.load_memory_category("strategies", base_dir=args.base_dir)
            data = {"category": "strategies", "results": loaded["records"]}
        elif getattr(args, "experiments", False):
            loaded = memory.load_memory_category("experiments", base_dir=args.base_dir)
            data = {"category": "experiments", "results": loaded["records"]}
        else:
            data = memory.search_memory(query=getattr(args, "search", None), base_dir=args.base_dir)
        return data, format_memory_view(data, pal)
    if args.command == "objective":
        if getattr(args, "text", None):
            syms = [s.strip() for s in args.symbols.split(",") if s.strip()] if getattr(args, "symbols", None) else None
            if not syms:
                sym, mkt = nl_router._extract_symbol_hint(args.text)
                syms = [sym]
            else:
                mkt = args.market or "us"
            data = runtime.execute_objective_workflow(
                args.text,
                symbols=syms,
                market=args.market or mkt,
                mode=args.mode,
                offline_path=args.offline,
                base_dir=args.base_dir,
                permissions_path=os.path.join(_HERE, "permissions.yaml"),
                allow_paper_execution=(args.mode == "PAPER"),
            )
            return data, format_objective_view(data, pal)
        objs = memory.list_lineage_artifacts("objective", base_dir=args.base_dir)
        data = {"objectives": objs}
        return data, format_objective_view(data, pal)
    if args.command == "lineage":
        data = memory.trace_lineage(args.artifact_id, base_dir=args.base_dir)
        return data, format_lineage_view(data, pal)
    if args.command == "audit":
        audit_path = os.path.join(args.base_dir, "state", "audit.jsonl")
        events = bus.read_audit_events(audit_path=audit_path, limit=args.limit)
        data = {"events": events}
        return data, format_audit_view(data, pal)
    if args.command == "system":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        perms = bus.load_permissions(perms_path)
        agents_list = registry.list_agents(permissions_path=perms_path)
        ext = [
            integrations.probe_codex_status(timeout=5),
            integrations.probe_hermes_status(timeout=5),
        ]
        data = {
            "integrations": ext,
            "agents": agents_list,
            "policy": perms,
            "policy_safe": registry._policy_is_safe(perms_path),
        }
        return data, format_system_agents(data, pal)
    if args.command == "research":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        if getattr(args, "status", False):
            return p92.handle_phase9_2_command("/research", ["status"], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        if getattr(args, "history", False):
            return p92.handle_phase9_2_command("/research", ["history"], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        if getattr(args, "report", None):
            return p92.handle_phase9_2_command("/pipeline", ["report", args.report], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        syms = [s.strip() for s in args.symbols.split(",") if s.strip()]
        data = p3_loop.run_autonomous_research(
            args.objective or ("Research " + args.symbols),
            symbols=syms, market=args.market, offline_path=args.offline,
            max_evals=args.max_evals, base_dir=args.base_dir,
            permissions_path=os.path.join(_HERE, "permissions.yaml"),
        )
        return data, format_research_loop(data, pal)
    if args.command == "hypotheses":
        recs = p3_mem.load_records("hypotheses", base_dir=args.base_dir)["records"]
        data = {"hypotheses": recs}
        return data, format_phase3_store(
            "PHASE 3 HYPOTHESES", recs, ["ID", "SYMBOLS", "FAMILY", "REGIME", "STATUS"],
            lambda r: [r.get("hypothesis_id", ""), ",".join(r.get("symbols") or []), r.get("strategy_category", ""), r.get("market_regime", ""), r.get("research_status", "")],
            pal,
        )
    if args.command == "strategy":
        action = args.action
        if action == "inspect" and args.ids:
            st = p3_disc.inspect_strategy(args.ids[0], base_dir=args.base_dir)
            data = {"strategy": st}
            return data, json.dumps(st, indent=2) if st else "Strategy not found: {0}".format(args.ids[0])
        if action == "compare" and args.ids:
            rows = p3_disc.compare_strategies(args.ids, base_dir=args.base_dir)
            data = {"comparison": rows}
            return data, format_phase3_store(
                "STRATEGY COMPARISON", rows, ["ID", "VER", "FAMILY", "SHARPE", "RET%", "DD%", "ROBUSTNESS"],
                lambda r: [r["strategy_id"], str(r["version"]), str(r["family"]), str(r["sharpe_ratio"]), str(r["total_return_pct"]), str(r["max_drawdown_pct"]), str(r["robustness_verdict"])],
                pal,
            )
        if action == "create":
            hyps = [h for h in p3_mem.load_records("hypotheses", base_dir=args.base_dir)["records"] if h.get("research_status") == "READY"]
            if not hyps:
                return {"error": "no_ready_hypotheses"}, "No READY hypotheses found. Run `research` first."
            st, created = p3_disc.generate_strategy(hyps[-1], base_dir=args.base_dir)
            return {"strategy": st, "created": created}, "Generated {0} v{1} ({2})".format(st["strategy_id"], st["version"], st["strategy_family"])
        recs = p3_mem.load_records("strategies", base_dir=args.base_dir)["records"]
        return {"strategies": recs}, format_phase3_store(
            "GENERATED STRATEGIES", recs, ["ID", "VER", "FAMILY", "SYMBOLS", "HYPOTHESIS"],
            lambda r: [r.get("strategy_id", ""), r.get("version", ""), r.get("strategy_family", ""), ",".join(r.get("symbols") or []), r.get("hypothesis_id", "")],
            pal,
        )
    if args.command == "experiments":
        from strategy_registry import StrategyRegistry
        if StrategyRegistry(base_dir=args.base_dir).list_experiments(limit=1):
            perms_path = os.path.join(_HERE, "permissions.yaml")
            from cli import phase9_2_handlers as p92
            return p92.handle_phase9_2_command("/experiments", [], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        recs = p3_mem.load_records("experiments", base_dir=args.base_dir)["records"]
        return {"experiments": recs}, format_phase3_store(
            "PHASE 3 EXPERIMENTS", recs, ["EXP ID", "STRATEGY", "SPLIT", "STATUS", "SHARPE", "RET%", "SPARK"],
            lambda r: [
                r.get("experiment_id", ""), r.get("strategy_id", ""), r.get("split_label", ""),
                r.get("status", ""), str((r.get("metrics") or {}).get("sharpe_ratio")),
                str((r.get("metrics") or {}).get("total_return_pct")), str(r.get("equity_sparkline", "")),
            ],
            pal,
        )
    if args.command == "optimize":
        recs = p3_mem.load_records("optimizations", base_dir=args.base_dir)["records"]
        return {"optimizations": recs}, format_phase3_store(
            "PARAMETER OPTIMIZATIONS", recs, ["OPT ID", "STRATEGY", "METHOD", "EVALS", "BEST SCORE", "STATUS"],
            lambda r: [r.get("optimization_id", ""), r.get("strategy_id", ""), r.get("method", ""), str(r.get("evaluated_count", 0)), str(r.get("best_score")), r.get("status", "")],
            pal,
        )
    if args.command == "validate":
        recs = p3_mem.load_records("walkforward", base_dir=args.base_dir)["records"]
        return {"walkforward": recs}, format_phase3_store(
            "WALK-FORWARD VALIDATION", recs, ["WF ID", "STRATEGY", "STATUS", "OOS SHARPE", "OOS RET%", "DEGRADATION"],
            lambda r: [
                r.get("walkforward_id", ""), r.get("strategy_id", ""), r.get("status", ""),
                str((r.get("oos_summary") or {}).get("avg_oos_sharpe")),
                str((r.get("oos_summary") or {}).get("avg_oos_return_pct")),
                str((r.get("oos_summary") or {}).get("avg_sharpe_degradation")),
            ],
            pal,
        )
    if args.command == "robustness":
        recs = p3_mem.load_records("robustness", base_dir=args.base_dir)["records"]
        return {"robustness": recs}, format_phase3_store(
            "ROBUSTNESS REPORTS", recs, ["ROB ID", "STRATEGY", "VERDICT", "TRADES", "COST2X RET%", "BOOT POS%"],
            lambda r: [
                r.get("robustness_id", ""), r.get("strategy_id", ""), r.get("verdict", ""),
                str((r.get("measured_metrics") or {}).get("trade_count")),
                str((r.get("measured_metrics") or {}).get("cost_2x_return_pct")),
                str((r.get("estimated_bootstrap") or {}).get("positive_pct")),
            ],
            pal,
        )
    if args.command == "tournament":
        recs = p3_mem.load_records("tournaments", base_dir=args.base_dir)["records"]
        return {"tournaments": recs}, format_phase3_store(
            "STRATEGY TOURNAMENTS", recs, ["TRN ID", "CANDIDATES", "QUALIFIED", "REJECTED", "WINNER"],
            lambda r: [
                r.get("tournament_id", ""), str(r.get("candidates_count", 0)),
                str(r.get("qualified_count", 0)), str(r.get("rejected_count", 0)),
                str((r.get("winner") or {}).get("strategy_id", "NONE")),
            ],
            pal,
        )
    if args.command == "candidates":
        recs = p3_mem.load_records("candidates", base_dir=args.base_dir)["records"]
        return {"candidates": recs}, format_phase3_store(
            "PAPER STRATEGY CANDIDATES", recs, ["CAND ID", "STRATEGY", "SYMBOL", "ROBUSTNESS", "RISK", "MODE"],
            lambda r: [r.get("candidate_id", ""), r.get("strategy_id", ""), r.get("symbol", ""), r.get("robustness_verdict", ""), r.get("risk_verdict", ""), r.get("mode", "")],
            pal,
        )
    if args.command == "strategy-history":
        recs = p3_mem.load_records("strategies", base_dir=args.base_dir)["records"]
        rej = p3_mem.load_records("rejected", base_dir=args.base_dir)["records"]
        return {"strategies": recs, "rejected": rej}, format_phase3_store(
            "STRATEGY VERSION HISTORY", recs, ["ID", "VERSION", "FAMILY", "SYMBOLS", "CREATED AT"],
            lambda r: [r.get("strategy_id", ""), r.get("version", ""), r.get("strategy_family", ""), ",".join(r.get("symbols") or []), str(r.get("created_at", ""))[:19]],
            pal,
        )
    if args.command == "portfolio":
        from paper_execution import PaperExecutionEngine
        perms_path = os.path.join(_HERE, "permissions.yaml")
        if getattr(args, "reconcile", False):
            rec = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=perms_path).reconcile_portfolio()
            return rec, json.dumps(rec, indent=2)
        if getattr(args, "exposure", False):
            rk = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=perms_path).portfolio_risk()
            return rk, json.dumps(rk, indent=2)
        if getattr(args, "attribution", False) or getattr(args, "performance", False):
            attr = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=perms_path).attribution_report()
            return attr, json.dumps(attr["portfolio"], indent=2)
        if getattr(args, "allocation", False):
            alloc = PaperExecutionEngine(base_dir=args.base_dir, permissions_path=perms_path).allocate_capital([])
            return alloc, json.dumps(alloc, indent=2)
        data = build_portfolio_view(paths)
        return data, format_portfolio(data, pal)
    if args.command == "journal":
        data = build_journal_view(paths, limit=args.limit)
        return data, format_journal(data, pal)
    if args.command in ("block-bootstrap", "portfolio-research", "regime-report", "portfolio-risk"):
        try:
            if args.command == "block-bootstrap":
                return p4_cli.run_block_bootstrap_cli(args)
            if args.command == "portfolio-research":
                return p4_cli.run_portfolio_research_cli(args)
            if args.command == "regime-report":
                return p4_cli.run_regime_report_cli(args)
            return p4_cli.run_portfolio_risk_cli(args)
        except (ValueError, OSError) as exc:
            err_payload = {"status": "ERROR", "command": args.command, "error": str(exc)}
            return err_payload, pal.red("Error ({0}): {1}".format(args.command, exc))
    if args.command == "doctor":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        return s3_handlers.handle_doctor(base_dir=args.base_dir, permissions_path=perms_path)
    if args.command == "market":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        res = p7_handlers.handle_phase7_command("/market", [], {}, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        return res if res is not None else ({"status": "ERROR"}, "Market handler unavailable.")
    if args.command == "task":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = [args.action_or_id] + ([args.task_id] if getattr(args, "task_id", None) else [])
        if len(toks) == 1:
            toks = ["show", toks[0]]
        res = p92.handle_phase9_2_command("/tasks", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        return res if res is not None else ({"status": "ERROR"}, "Task handler unavailable.")
    if args.command == "supervisor":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        res = p92.handle_phase9_2_command("/supervisor", [args.subcmd], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
        return res if res is not None else ({"status": "ERROR"}, "Supervisor handler unavailable.")
    if args.command == "events":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = []
        if getattr(args, "symbol", None):
            toks.extend(["--symbol", args.symbol])
        if getattr(args, "severity", None):
            toks.extend(["--severity", args.severity])
        if getattr(args, "status", None):
            toks.extend(["--status", args.status])
        return p92.handle_phase9_2_command("/events", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "event":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        return p92.handle_phase9_2_command("/events", ["show", args.event_id], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "alerts":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = []
        if getattr(args, "status", None):
            toks.extend(["--status", args.status])
        if getattr(args, "severity", None):
            toks.extend(["--severity", args.severity])
        if getattr(args, "symbol", None):
            toks.extend(["--symbol", args.symbol])
        return p92.handle_phase9_2_command("/alerts", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "alert":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        return p92.handle_phase9_2_command("/alerts", [args.action, args.alert_id], base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "monitor":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = [args.subcmd] + ([args.target] if getattr(args, "target", None) else [])
        return p92.handle_phase9_2_command("/monitor", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "experiment":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        if args.action_or_id in ("compare", "report", "show"):
            toks = [args.action_or_id] + [x for x in (args.id1, args.id2) if x]
        else:
            toks = ["show", args.action_or_id]
        return p92.handle_phase9_2_command("/experiments", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "pipeline":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        if getattr(args, "cancel", None):
            toks = ["cancel", args.cancel]
        elif getattr(args, "report", None):
            toks = ["report", args.report]
        elif getattr(args, "pipeline_id", None):
            toks = ["show", args.pipeline_id]
        else:
            toks = []
        return p92.handle_phase9_2_command("/pipeline", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "health":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--full"] if getattr(args, "full", False) else []
        return p92.handle_phase9_2_command("/health", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "diagnostics":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--verify"] if getattr(args, "verify", False) else []
        return p92.handle_phase9_2_command("/diagnostics", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "verify":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--stage", str(args.stage)] if getattr(args, "stage", None) is not None else ["--all"]
        return p92.handle_phase9_2_command("/verify", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "resilience":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--report"] if getattr(args, "report", False) else []
        return p92.handle_phase9_2_command("/resilience", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "safety":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--audit"] if getattr(args, "audit", False) else []
        return p92.handle_phase9_2_command("/safety", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "readiness":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = ["--report"] if getattr(args, "report", False) else []
        return p92.handle_phase9_2_command("/readiness", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "paper":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = []
        if getattr(args, "audit", False):
            toks.append("--audit")
        elif getattr(args, "subcmd", None):
            toks.append(args.subcmd)
            if getattr(args, "target", None):
                toks.append(args.target)
        if getattr(args, "status", None):
            toks.extend(["--status", args.status])
        if getattr(args, "report", False):
            toks.append("--report")
        return p92.handle_phase9_2_command("/paper", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    if args.command == "execution":
        perms_path = os.path.join(_HERE, "permissions.yaml")
        from cli import phase9_2_handlers as p92
        toks = []
        if getattr(args, "stress_test", False):
            toks.append("--stress-test")
        elif getattr(args, "profile", None):
            toks.extend(["--profile", args.profile])
        else:
            toks.append("--profiles")
        if getattr(args, "report", False):
            toks.append("--report")
        return p92.handle_phase9_2_command("/execution", toks, base_dir=args.base_dir, permissions_path=perms_path, pal=pal)
    raise ValueError("Unsupported command: {0}".format(args.command))


def _help_text():
    return "\n".join([
        "SHELL COMMANDS:",
        "  /help                  Show this help",
        "  /status                Verify Hermes, Codex, Risk Engine & Execution status",
        "  /session               Show active session metadata and recovery state",
        "  /history               Show command history for this session",
        "  /agents [status|capabilities|activity] Show registered agents & activity",
        "  /tasks [running|failed|history|cancel <id>] Show or cancel tasks",
        "  /memory [search <q>|strategies|experiments] Query persistent intelligence",
        "  /objectives            List recorded objectives",
        "  /lineage <id>          Trace artifact lineage (e.g. OBJ-0001, STR-0001)",
        "  /audit                 Show recent audit log events",
        "  /clear                 Clear terminal screen",
        "  /mode [RESEARCH|PAPER] Show or switch operating mode (LIVE is locked)",
        "  /exit                  Save session and exit",
        "",
        "MARCUS CLI COMMANDS (also usable directly inside shell):",
        "  report | performance | trades | strategies | backtest | risk | stress-test |",
        "  agents | tasks | memory | objective | lineage | audit | system | portfolio | journal",
        "",
        "PHASE 4 RESEARCH COMMANDS (research-only, also usable with /prefix):",
        "  block-bootstrap        Run temporal block bootstrap (Task 4.1)",
        "  portfolio-research     Run multi-asset portfolio research (Task 4.2)",
        "  regime-report          Run causal market regime analysis (Task 4.3)",
        "  portfolio-risk         Run portfolio risk & scenario research (Task 4.4)",
        "",
        "NATURAL-LANGUAGE EXAMPLES:",
        "  Research momentum strategies for NIFTY.",
        "  Find the best-performing strategies.",
        "  Show all paper trades.",
        "  Analyze my losing trades.",
        "  Check current portfolio risk.",
    ])


def handle_shell_line(line, sess, base_dir="trader", permissions_path="agents/hermes/permissions.yaml", pal=None):
    """Process one shell line; returns dict(exit_requested, output, payload)."""
    if pal is None:
        pal = _Palette(use_color=False)
    raw = str(line or "").strip()
    if not raw:
        return {"exit_requested": False, "output": "", "payload": None}
    if raw == "?":
        return {"exit_requested": False, "output": codex_ui.render_shortcuts_help(pal=pal), "payload": {"shortcuts": True}}

    if raw.startswith("/"):
        parts = shlex.split(raw)
        cmd = parts[0].lower()
        session_mod.record_history(sess, raw, route_type="slash", status="ok", base_dir=base_dir)
        if cmd in ("/exit", "/quit"):
            session_mod.close_session(sess, status="closed", base_dir=base_dir)
            return {"exit_requested": True, "output": "Session {0} saved and closed.".format(sess["session_id"]), "payload": {"session_id": sess["session_id"], "status": "closed"}}
        if cmd == "/help":
            txt = _help_text()
            return {"exit_requested": False, "output": txt, "payload": {"help": txt}}
        if cmd == "/status":
            h = session_mod.probe_system_health(base_dir=base_dir, permissions_path=permissions_path)
            rows = [[k, str(v)] for k, v in h.items()]
            return {"exit_requested": False, "output": render_table(["COMPONENT", "STATUS"], rows, ["left", "left"]), "payload": h}
        if cmd == "/session":
            info = {
                "session_id": sess["session_id"],
                "mode": sess["mode"],
                "status": sess["status"],
                "created_at": sess["created_at"],
                "last_active_at": sess["last_active_at"],
                "history_count": len(sess.get("history") or []),
                "tasks_count": len(sess.get("tasks") or []),
                "recovery_note": sess.get("recovery_note"),
            }
            rows = [[k, str(v)] for k, v in info.items()]
            return {"exit_requested": False, "output": render_table(["SESSION FIELD", "VALUE"], rows, ["left", "left"]), "payload": info}
        if cmd == "/history":
            hist = sess.get("history") or []
            rows = [[str(i + 1), h["timestamp"][:19], h["route_type"], h["status"], h["input"]] for i, h in enumerate(hist[-30:])]
            txt = render_table(["#", "TIMESTAMP", "TYPE", "STATUS", "INPUT"], rows, ["right", "left", "left", "left", "left"]) if rows else "No command history yet."
            return {"exit_requested": False, "output": txt, "payload": {"history": hist}}
        if cmd == "/tasks":
            q_path = default_paths(base_dir)["tasks"]
            if len(parts) >= 3 and parts[1].lower() == "cancel":
                tid = parts[2]
                try:
                    t = bus.cancel_task(q_path, tid, reason="Cancelled from marcus shell")
                    session_mod.record_task(sess, tid, t.get("task_type", tid), status="cancelled", base_dir=base_dir)
                    return {"exit_requested": False, "output": "Cancelled pending task {0}.".format(tid), "payload": {"cancelled": t}}
                except Exception as exc:
                    return {"exit_requested": False, "output": pal.red("Cannot cancel task {0}: {1}".format(tid, exc)), "payload": {"error": str(exc)}}
            bus_tasks = (bus._read_queue(q_path).get("tasks") or []) if os.path.isfile(q_path) else []
            sub_opt = parts[1].lower() if len(parts) > 1 else ""
            if sub_opt == "running":
                bus_tasks = [t for t in bus_tasks if t.get("status") == "running"]
            elif sub_opt == "failed":
                bus_tasks = [t for t in bus_tasks if t.get("status") in ("failed", "rejected", "blocked", "timed_out")]
            sess_tasks = sess.get("tasks") or []
            rows = [[t["task_id"], t.get("task_type", t.get("label", "")), t["status"], str(t.get("assigned_to", "-"))] for t in (bus_tasks[-15:] or sess_tasks[-15:])]
            txt = render_table(["TASK ID", "TYPE / LABEL", "STATUS", "OWNER"], rows, ["left", "left", "left", "left"]) if rows else "No tasks recorded."
            return {"exit_requested": False, "output": txt, "payload": {"bus_tasks": bus_tasks, "session_tasks": sess_tasks}}
        if cmd == "/skills":
            data, txt = s2_handlers.handle_skills(parts[1:], base_dir=base_dir, permissions_path=permissions_path, pal=pal)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd == "/agents":
            sub_opt = parts[1].lower() if len(parts) > 1 else "status"
            if sub_opt == "activity":
                data = build_agents_activity(default_paths(base_dir))
                return {"exit_requested": False, "output": format_agents_activity(data, pal), "payload": data}
            if sub_opt in ("info", "run", "list", "tasks"):
                data, txt = s2_handlers.handle_agents(parts[1:], base_dir=base_dir, permissions_path=permissions_path, pal=pal)
                return {"exit_requested": False, "output": txt, "payload": data}
            agents_list = registry.list_agents(permissions_path=permissions_path)
            return {
                "exit_requested": False,
                "output": format_agents_registry(agents_list, show_capabilities=(sub_opt == "capabilities"), pal=pal),
                "payload": {"agents": agents_list},
            }
        if cmd == "/memory":
            sub_opt = parts[1].lower() if len(parts) > 1 else ""
            if sub_opt == "strategies":
                loaded = memory.load_memory_category("strategies", base_dir=base_dir)
                data = {"category": "strategies", "results": loaded["records"]}
            elif sub_opt == "experiments":
                loaded = memory.load_memory_category("experiments", base_dir=base_dir)
                data = {"category": "experiments", "results": loaded["records"]}
            elif sub_opt == "search" and len(parts) > 2:
                data = memory.search_memory(query=" ".join(parts[2:]), base_dir=base_dir)
            else:
                data = memory.search_memory(query=" ".join(parts[1:]) if len(parts) > 1 else None, base_dir=base_dir)
            return {"exit_requested": False, "output": format_memory_view(data, pal), "payload": data}
        if cmd == "/objectives":
            objs = memory.list_lineage_artifacts("objective", base_dir=base_dir)
            data = {"objectives": objs}
            return {"exit_requested": False, "output": format_objective_view(data, pal), "payload": data}
        if cmd == "/lineage":
            if len(parts) < 2:
                return {"exit_requested": False, "output": pal.yellow("Usage: /lineage <artifact-id>"), "payload": {"error": "missing_artifact_id"}}
            data = memory.trace_lineage(parts[1], base_dir=base_dir)
            return {"exit_requested": False, "output": format_lineage_view(data, pal), "payload": data}
        if cmd == "/audit":
            audit_path = os.path.join(base_dir, "state", "audit.jsonl")
            events = bus.read_audit_events(audit_path=audit_path, limit=30)
            data = {"events": events}
            return {"exit_requested": False, "output": format_audit_view(data, pal), "payload": data}
        if cmd in ("/research", "/hypotheses", "/strategies", "/strategy", "/experiments",
                   "/backtest", "/optimize", "/validate", "/robustness", "/tournament",
                   "/candidates", "/strategy-history",
                   "/block-bootstrap", "/portfolio-research", "/regime-report", "/portfolio-risk"):
            cli_cmd = cmd[1:]
            sub_tokens = [cli_cmd] + parts[1:] + ["--base-dir", base_dir]
            try:
                sub_args = build_parser().parse_args(sub_tokens)
                data, text = _dispatch_command(sub_args, pal)
                return {"exit_requested": False, "output": text, "payload": data}
            except SystemExit:
                return {"exit_requested": False, "output": pal.red("Invalid arguments for {0}.".format(cmd)), "payload": {"error": "invalid_args"}}
        if cmd in ("/ask",):
            data, txt = s3_handlers.handle_ask(parts[1:], sess, base_dir=base_dir, permissions_path=permissions_path, pal=pal)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/plan",):
            data, txt = s3_handlers.handle_plan(parts[1:], sess, base_dir=base_dir, permissions_path=permissions_path, pal=pal)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd == "/doctor":
            data, txt = s3_handlers.handle_doctor(base_dir=base_dir, permissions_path=permissions_path)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/permissions", "/perms"):
            data, txt = s3_handlers.handle_permissions(permissions_path=permissions_path)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/config", "/cfg"):
            data, txt = s3_handlers.handle_config(base_dir=base_dir)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/paper", "/orders", "/positions", "/pos", "/fills", "/ledger", "/reconcile"):
            canon = "/positions" if cmd == "/pos" else cmd
            data, txt = s3_handlers.handle_paper_cmd(canon, base_dir=base_dir, args=parts[1:], permissions_path=permissions_path)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/new", "/sessions", "/resume", "/summarize", "/compact", "/export"):
            data, txt = s3_handlers.handle_session_cmd(cmd, parts[1:], sess, base_dir=base_dir)
            return {"exit_requested": False, "output": txt, "payload": data}
        if cmd in ("/clear", "/cls"):
            s3_sm.reset_context(sess, base_dir=base_dir)
            out = "\033[2J\033[H" if pal.use_color else ""
            return {"exit_requested": False, "output": out, "payload": {"cleared": True}}
        if cmd == "/mode":
            if len(parts) == 1:
                return {"exit_requested": False, "output": "Current mode: {0} (allowed: RESEARCH, PAPER; LIVE is locked)".format(sess["mode"]), "payload": {"mode": sess["mode"]}}
            try:
                session_mod.set_mode(sess, parts[1], base_dir=base_dir)
                return {"exit_requested": False, "output": "Mode switched to {0}.".format(sess["mode"]), "payload": {"mode": sess["mode"]}}
            except ValueError as exc:
                return {"exit_requested": False, "output": pal.red(str(exc)), "payload": {"error": str(exc)}}
        p7_res = p7_handlers.handle_phase7_command(cmd, parts[1:], sess, base_dir=base_dir, permissions_path=permissions_path, pal=pal)
        if p7_res is not None:
            data, txt = p7_res
            return {"exit_requested": False, "output": txt, "payload": data}
        return {"exit_requested": False, "output": pal.yellow("Unknown slash command: {0}. Type /help.".format(cmd)), "payload": {"error": "unknown_slash_command"}}

    # Direct Marcus subcommands inside shell
    try:
        tokens = shlex.split(raw)
    except ValueError as exc:
        session_mod.record_history(sess, raw, route_type="cli", status="error", base_dir=base_dir)
        return {"exit_requested": False, "output": pal.red("Parse error: {0}".format(exc)), "payload": {"error": str(exc)}}

    if tokens and tokens[0] in _CLI_COMMANDS:
        if "--base-dir" not in tokens:
            tokens.extend(["--base-dir", base_dir])
        try:
            sub_args = build_parser().parse_args(tokens)
            data, text = _dispatch_command(sub_args, pal)
            session_mod.record_history(sess, raw, route_type="cli", status="ok", base_dir=base_dir)
            return {"exit_requested": False, "output": text, "payload": data}
        except SystemExit:
            session_mod.record_history(sess, raw, route_type="cli", status="error", base_dir=base_dir)
            return {"exit_requested": False, "output": pal.red("Invalid arguments for '{0}'.".format(tokens[0])), "payload": {"error": "invalid_cli_args"}}

    # Natural-language routing (preserve Phase 1 nl_router intents, route broader queries via Stage 3 query_router)
    plan = nl_router.analyze_intent(raw, mode=sess["mode"], base_dir=base_dir)
    if not plan.get("supported") and plan.get("intent") not in ("unsupported_live_execution", "unsupported_risk_modification", "unsupported_gui_chart"):
        qr_res = s3_qr.route_query(
            raw, context=s3_sm.get_context(sess), mode="EXECUTION",
            base_dir=base_dir, permissions_path=permissions_path, pal=pal,
        )
        if qr_res.get("classification"):
            s3_sm.update_context(sess, qr_res["classification"], base_dir=base_dir)
        status_str = "ok" if qr_res.get("ok") else str(qr_res.get("status", "unsupported")).lower()
        session_mod.record_history(sess, raw, route_type="nl", status=status_str, base_dir=base_dir)
        session_mod.record_objective(sess, raw, qr_res["classification"]["intent"], status=status_str, base_dir=base_dir)
        return {"exit_requested": False, "output": qr_res["output"], "payload": qr_res}

    res = nl_router.execute_intent(plan, base_dir=base_dir, permissions_path=permissions_path)
    status_str = "ok" if res.get("ok") else "unsupported"
    session_mod.record_history(sess, raw, route_type="nl", status=status_str, base_dir=base_dir)
    session_mod.record_objective(sess, raw, plan.get("intent", "unsupported"), status=status_str, base_dir=base_dir)
    if res.get("task_ref"):
        tr = res["task_ref"]
        session_mod.record_task(sess, tr["task_id"], tr["label"], status=tr["status"], base_dir=base_dir)

    out_parts = []
    if plan.get("supported"):
        out_parts.append(format_nl_plan(plan, pal))
    out_parts.append(_format_nl_result(res, pal))
    return {"exit_requested": False, "output": "\n".join(out_parts), "payload": {"plan": plan, "result": res}}


def run_shell(args, pal):
    base_dir = args.base_dir
    permissions_path = os.path.join(_HERE, "permissions.yaml")
    sess, warnings = session_mod.load_or_create_session(
        base_dir=base_dir,
        resume=bool(args.resume),
        force_new=bool(args.new_session),
        session_id=args.session_id,
    )
    health = session_mod.probe_system_health(base_dir=base_dir, permissions_path=permissions_path)
    if args.json:
        print(json.dumps({"event": "session_start", "session": sess, "health": health, "warnings": warnings}))
    else:
        p7_shell.setup_readline_completion(base_dir=base_dir)
        print(codex_ui.render_idle_screen(
            cwd=os.getcwd(),
            version=p7_shell.MARCUS_VERSION,
            pal=pal,
            clear_screen=bool(getattr(sys.stdout, "isatty", lambda: False)()),
        ))
        for w in warnings:
            print(pal.yellow("WARNING: " + w))
        print("")

    while True:
        try:
            prompt_str = (pal.cyan("> ") if (pal and pal.use_color) else "> ") if not args.json else ""
            line = input(prompt_str)
        except EOFError:
            session_mod.close_session(sess, status="closed", base_dir=base_dir)
            if args.json:
                print(json.dumps({"event": "session_end", "session_id": sess["session_id"], "status": "closed"}))
            else:
                print("\nSession {0} saved and closed.".format(sess["session_id"]))
            break
        except KeyboardInterrupt:
            session_mod.close_session(sess, status="interrupted", base_dir=base_dir)
            if args.json:
                print(json.dumps({"event": "session_interrupted", "session_id": sess["session_id"], "status": "interrupted"}))
            else:
                print("\nInterrupted. Session {0} saved with interrupted status for recovery.".format(sess["session_id"]))
            break

        stripped = (line or "").strip()
        if not args.json and stripped and not stripped.startswith("/") and stripped != "?" and stripped.split()[0] not in _CLI_COMMANDS:
            print(codex_ui.render_processing_state(stripped, pal=pal))

        resp = handle_shell_line(line, sess, base_dir=base_dir, permissions_path=permissions_path, pal=pal)
        if args.json:
            if resp["payload"] is not None:
                print(json.dumps({"event": "turn", "input": stripped, "payload": resp["payload"]}))
        else:
            if resp["output"]:
                print(codex_ui.render_response_state(resp["output"], pal=pal))
        if resp["exit_requested"]:
            break
    return 0


def build_parser():
    p = argparse.ArgumentParser(prog="marcus", description="Marcus Phase 7 — AI-Native Quantitative Trading Terminal (paper-only)")
    p.add_argument("--version", action="version", version="MARCUS v{0}".format(p7_shell.MARCUS_VERSION))
    sub = p.add_subparsers(dest="command", required=True)

    def _add_common(sp):
        sp.add_argument("--json", action="store_true", help="Output machine-readable JSON")
        sp.add_argument("--base-dir", default=_DEFAULT_BASE_DIR, help="Runtime state directory (default: repo trader/)")
        sp.add_argument("--no-color", action="store_true", help="Disable ANSI color codes")

    sp_doc = sub.add_parser("doctor", help="Run MARCUS diagnostics on engines, permissions, and integrations")
    _add_common(sp_doc)

    sp_mkt = sub.add_parser("market", help="Show verified local/cached market overview")
    _add_common(sp_mkt)

    sp_rep = sub.add_parser("report", help="Consolidated Marcus report")
    sp_rep.add_argument("--period", default=None, help="Period filter such as 7d or 30d")
    _add_common(sp_rep)

    sp_perf = sub.add_parser("performance", help="Detailed P&L and strategy/agent performance")
    sp_perf.add_argument("--period", default=None, help="Period filter such as 7d or 30d")
    sp_perf.add_argument("--since", default=None, help="Start date YYYY-MM-DD")
    _add_common(sp_perf)

    sp_tr = sub.add_parser("trades", help="Executed trades summary")
    sp_tr.add_argument("--summary", action="store_true", default=True, help="Show trades summary")
    sp_tr.add_argument("--agent", default=None, help="Filter trades by agent (e.g. hermes, codex, marcus)")
    sp_tr.add_argument("--attribution", action="store_true", help="Show Stage 7 trade-level attribution")
    _add_common(sp_tr)

    sp_st = sub.add_parser("strategies", help="Strategy performance leaderboard")
    sp_st.add_argument("--performance", action="store_true", default=True, help="Show strategy leaderboard")
    sp_st.add_argument("--paper-performance", action="store_true", help="Show Stage 7 paper strategy attribution")
    _add_common(sp_st)

    sp_bt = sub.add_parser("backtest", help="Backtest validation report")
    sp_bt.add_argument("--report", action="store_true", default=True, help="Show backtest report")
    _add_common(sp_bt)

    sp_rk = sub.add_parser("risk", help="Portfolio risk and exposure report")
    sp_rk.add_argument("--report", action="store_true", default=True, help="Show risk report")
    sp_rk.add_argument("--portfolio", action="store_true", help="Show Stage 7 portfolio risk & concentration")
    _add_common(sp_rk)

    sp_ss = sub.add_parser("stress-test", help="Historical and simulated stress-test report")
    sp_ss.add_argument("--report", action="store_true", default=True, help="Show stress-test report")
    sp_ss.add_argument("--seed", type=int, default=42, help="Monte Carlo random seed (default: 42)")
    sp_ss.add_argument("--simulations", type=int, default=1000, help="Monte Carlo simulations (default: 1000)")
    _add_common(sp_ss)

    sp_ag = sub.add_parser("agents", help="Agent runtime status, capabilities, and activity")
    sp_ag.add_argument("--activity", action="store_true", default=True, help="Show agents activity")
    sp_ag.add_argument("--status", action="store_true", help="Show registered agent availability")
    sp_ag.add_argument("--capabilities", action="store_true", help="Show agent capabilities and engines")
    _add_common(sp_ag)

    sp_tk = sub.add_parser("tasks", help="Supervisor task registry, status filtering, and history")
    sp_tk.add_argument("--status", default=None, help="Filter by lifecycle status (e.g. RUNNING, COMPLETED, FAILED, CANCELLED)")
    sp_tk.add_argument("--running", action="store_true", help="Show currently running tasks")
    sp_tk.add_argument("--failed", action="store_true", help="Show failed, cancelled, or partially completed tasks")
    sp_tk.add_argument("--history", action="store_true", help="Show full task history")
    _add_common(sp_tk)

    sp_tsk = sub.add_parser("task", help="Inspect, cancel, or view history of a supervisor task")
    sp_tsk.add_argument("action_or_id", help="Task ID, or 'cancel' / 'history'")
    sp_tsk.add_argument("task_id", nargs="?", default=None, help="Task ID when action is 'cancel' or 'history'")
    _add_common(sp_tsk)

    sp_sup = sub.add_parser("supervisor", help="Inspect HermesSupervisor status or recover interrupted tasks")
    sp_sup.add_argument("subcmd", nargs="?", default="status", choices=["status", "recover"], help="Supervisor subcommand")
    _add_common(sp_sup)

    sp_evs = sub.add_parser("events", help="List detected market & data-quality events")
    sp_evs.add_argument("--symbol", default=None, help="Filter by symbol")
    sp_evs.add_argument("--severity", default=None, help="Filter by severity (INFO/LOW/MEDIUM/HIGH/CRITICAL)")
    sp_evs.add_argument("--status", default=None, help="Filter by status (ACTIVE/UPDATED/RESOLVED)")
    _add_common(sp_evs)

    sp_ev = sub.add_parser("event", help="Inspect a single event by ID")
    sp_ev.add_argument("event_id", help="Event ID (e.g. EVT-12345678)")
    _add_common(sp_ev)

    sp_alts = sub.add_parser("alerts", help="List persistent market-intelligence alerts")
    sp_alts.add_argument("--status", default=None, help="Filter by status (ACTIVE/ACKNOWLEDGED/DISMISSED/RESOLVED)")
    sp_alts.add_argument("--severity", default=None, help="Filter by severity")
    sp_alts.add_argument("--symbol", default=None, help="Filter by symbol")
    _add_common(sp_alts)

    sp_alt = sub.add_parser("alert", help="Acknowledge, dismiss, or resolve an alert")
    sp_alt.add_argument("action", choices=["acknowledge", "dismiss", "resolve"], help="Alert action")
    sp_alt.add_argument("alert_id", help="Alert ID (e.g. ALT-12345678)")
    _add_common(sp_alt)

    sp_mon = sub.add_parser("monitor", help="Control continuous market monitor")
    sp_mon.add_argument("subcmd", nargs="?", default="status", choices=["status", "add", "remove", "pause", "resume", "start", "stop", "history"], help="Monitor action")
    sp_mon.add_argument("target", nargs="?", default=None, help="Symbol target for add/remove")
    _add_common(sp_mon)

    sp_hlth = sub.add_parser("health", help="Run unified MARCUS system health assessment")
    sp_hlth.add_argument("--full", action="store_true", help="Run full engine CLI and skill checks")
    _add_common(sp_hlth)

    sp_diag = sub.add_parser("diagnostics", help="Run MARCUS diagnostics and optional independent verification")
    sp_diag.add_argument("--verify", action="store_true", help="Include independent Stage 1-5 verification")
    _add_common(sp_diag)

    sp_ver = sub.add_parser("verify", help="Independently verify Stage 1-5 persisted artifacts")
    sp_ver.add_argument("--stage", type=int, choices=[1, 2, 3, 4, 5], default=None, help="Verify a single stage (1-5)")
    sp_ver.add_argument("--all", action="store_true", help="Verify all stages 1-5")
    _add_common(sp_ver)

    sp_resl = sub.add_parser("resilience", help="Run Stage 6 failure-injection and resilience diagnostics")
    sp_resl.add_argument("--report", action="store_true", help="Show resilience diagnostics report")
    _add_common(sp_resl)

    sp_saf = sub.add_parser("safety", help="Audit immutable safety invariants and paper-only boundaries")
    sp_saf.add_argument("--audit", action="store_true", help="Run full safety invariant audit")
    _add_common(sp_saf)

    sp_rdy = sub.add_parser("readiness", help="Assess Stage 6 paper-trading readiness")
    sp_rdy.add_argument("--report", action="store_true", help="Generate and persist readiness report")
    _add_common(sp_rdy)

    sp_exp = sub.add_parser("experiment", help="Inspect, compare, or report on strategy experiments")
    sp_exp.add_argument("action_or_id", help="Experiment ID, or 'compare' / 'report' / 'show'")
    sp_exp.add_argument("id1", nargs="?", default=None, help="First experiment ID")
    sp_exp.add_argument("id2", nargs="?", default=None, help="Second experiment ID for compare")
    _add_common(sp_exp)

    sp_pip = sub.add_parser("pipeline", help="Inspect, report, or cancel Stage 5 research-to-backtest pipelines")
    sp_pip.add_argument("pipeline_id", nargs="?", default=None, help="Pipeline ID to inspect")
    sp_pip.add_argument("--cancel", default=None, help="Cancel pipeline by ID")
    sp_pip.add_argument("--report", default=None, help="Show pipeline report by ID")
    _add_common(sp_pip)

    sp_mem = sub.add_parser("memory", help="Query persistent Marcus intelligence memory")
    sp_mem.add_argument("--search", default=None, help="Search query across memory categories")
    sp_mem.add_argument("--strategies", action="store_true", help="List remembered strategy versions")
    sp_mem.add_argument("--experiments", action="store_true", help="List remembered backtest experiments")
    _add_common(sp_mem)

    sp_obj = sub.add_parser("objective", help="Execute or inspect multi-agent objectives")
    sp_obj.add_argument("text", nargs="?", default=None, help="Objective text to execute")
    sp_obj.add_argument("--status", action="store_true", help="Show recorded objectives status")
    sp_obj.add_argument("--history", action="store_true", help="Show objective history")
    sp_obj.add_argument("--symbols", default=None, help="Comma-separated symbols (e.g. AAPL,MSFT)")
    sp_obj.add_argument("--market", choices=["us", "nse"], default=None, help="Market (us or nse)")
    sp_obj.add_argument("--mode", choices=["RESEARCH", "PAPER"], default="PAPER", help="Execution mode")
    sp_obj.add_argument("--offline", default=None, help="Offline fixture directory")
    _add_common(sp_obj)

    sp_lin = sub.add_parser("lineage", help="Trace artifact lineage by ID (e.g. OBJ-0001, STR-0001)")
    sp_lin.add_argument("artifact_id", help="Artifact ID to trace")
    _add_common(sp_lin)

    sp_aud = sub.add_parser("audit", help="Show recent audit log events")
    sp_aud.add_argument("--recent", action="store_true", default=True, help="Show recent audit events")
    sp_aud.add_argument("--limit", type=int, default=30, help="Max events to show")
    _add_common(sp_aud)

    sp_sys = sub.add_parser("system", help="Inspect system integrations, agents, and execution policy")
    sp_sys.add_argument("--agents", action="store_true", default=True, help="Include agent runtime table")
    _add_common(sp_sys)

    sp_res = sub.add_parser("research", help="Run Phase 3 autonomous strategy research loop")
    sp_res.add_argument("objective", nargs="?", default=None, help="Research objective description")
    sp_res.add_argument("--symbols", default="SPY", help="Comma-separated symbols")
    sp_res.add_argument("--market", choices=["us", "nse"], default="us")
    sp_res.add_argument("--offline", default=None, help="Offline fixture directory")
    sp_res.add_argument("--max-evals", type=int, default=8, help="Optimization evaluation budget")
    sp_res.add_argument("--status", action="store_true", help="Show research task status")
    sp_res.add_argument("--history", action="store_true", help="Show research history")
    sp_res.add_argument("--report", default=None, help="Show pipeline report by ID")
    _add_common(sp_res)

    for p3_name, p3_help in (
        ("hypotheses", "List Phase 3 research hypotheses"),
        ("experiments", "List Phase 3 backtest experiments"),
        ("optimize", "List Phase 3 parameter optimization runs"),
        ("validate", "List Phase 3 walk-forward validations"),
        ("robustness", "List Phase 3 robustness reports"),
        ("tournament", "List Phase 3 strategy tournaments"),
        ("candidates", "List qualified Phase 3 paper candidates"),
        ("strategy-history", "List strategy version history and rejections"),
    ):
        sp_p3 = sub.add_parser(p3_name, help=p3_help)
        _add_common(sp_p3)

    sp_strat = sub.add_parser("strategy", help="Create, inspect, or compare Phase 3 strategies")
    sp_strat.add_argument("action", nargs="?", default="list", choices=["list", "create", "inspect", "compare"])
    sp_strat.add_argument("ids", nargs="*", help="Strategy ID(s)")
    _add_common(sp_strat)

    sp_pf = sub.add_parser("portfolio", help="Paper portfolio summary and open positions")
    sp_pf.add_argument("--performance", action="store_true", help="Show Stage 7 portfolio performance")
    sp_pf.add_argument("--exposure", action="store_true", help="Show Stage 7 portfolio exposure & concentration")
    sp_pf.add_argument("--allocation", action="store_true", help="Show Stage 7 capital allocation summary")
    sp_pf.add_argument("--attribution", action="store_true", help="Show Stage 7 portfolio attribution")
    sp_pf.add_argument("--reconcile", action="store_true", help="Run Stage 7 read-only portfolio reconciliation")
    _add_common(sp_pf)

    sp_pap = sub.add_parser("paper", help="Stage 7 paper portfolio, orders, fills, positions, and audit")
    sp_pap.add_argument("subcmd", nargs="?", default="portfolio", choices=["portfolio", "orders", "order", "fills", "positions", "execution", "costs"], help="Paper subcommand")
    sp_pap.add_argument("target", nargs="?", default=None, help="Order ID for 'paper order <id>'")
    sp_pap.add_argument("--status", default=None, help="Filter orders by status")
    sp_pap.add_argument("--report", action="store_true", help="Render execution/costs report")
    sp_pap.add_argument("--audit", action="store_true", help="Show paper execution audit & reconciliation")
    _add_common(sp_pap)

    sp_exe = sub.add_parser("execution", help="Stage 7 execution profiles and deterministic stress testing")
    sp_exe.add_argument("--profiles", action="store_true", help="List available execution profiles")
    sp_exe.add_argument("--profile", default=None, help="Inspect a specific execution profile")
    sp_exe.add_argument("--stress-test", action="store_true", help="Run deterministic execution stress test")
    sp_exe.add_argument("--report", action="store_true", help="Include full report output")
    _add_common(sp_exe)

    sp_jr = sub.add_parser("journal", help="Trade journal summary and recent entries")
    sp_jr.add_argument("--limit", type=int, default=20, help="Max recent entries to display (default: 20)")
    _add_common(sp_jr)

    sp_bb = sub.add_parser("block-bootstrap", help="Phase 4 temporal block bootstrap research (Task 4.1)")
    sp_bb.add_argument("--input", default=None, help="JSON file containing return list or {'series': [...]}")
    sp_bb.add_argument("--returns", default=None, help="Comma-separated return observations")
    sp_bb.add_argument("--series-kind", choices=["trade_pnl", "portfolio_return"], default="portfolio_return")
    sp_bb.add_argument("--method", choices=["moving_block", "circular_block", "stationary_bootstrap"], default="moving_block")
    sp_bb.add_argument("--block-length", type=int, default=5, help="Block length or average block length (default: 5)")
    sp_bb.add_argument("--n-boot", type=int, default=200, help="Bootstrap iterations (default: 200)")
    sp_bb.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    _add_common(sp_bb)

    sp_pr = sub.add_parser("portfolio-research", help="Phase 4 multi-asset portfolio research (Task 4.2)")
    sp_pr.add_argument("--input", required=True, help="JSON file with {'asset_returns': {...}, 'weights': {...}}")
    sp_pr.add_argument("--weights", default=None, help="Comma-separated weights (e.g. AAPL=0.6,MSFT=0.4) or JSON")
    sp_pr.add_argument("--equal-weight", action="store_true", help="Explicitly use equal weights across assets")
    sp_pr.add_argument("--alignment", choices=["inner_join", "strict_complete"], default="inner_join")
    sp_pr.add_argument("--periods-per-year", type=float, default=None, help="Annualization frequency (e.g. 252)")
    sp_pr.add_argument("--risk-free-rate", type=float, default=None, help="Annual risk-free rate (e.g. 0.04)")
    sp_pr.add_argument("--bootstrap-method", choices=["moving_block", "circular_block", "stationary_bootstrap"], default="moving_block")
    sp_pr.add_argument("--block-length", type=int, default=5, help="Bootstrap block length (default: 5)")
    sp_pr.add_argument("--n-boot", type=int, default=200, help="Bootstrap iterations (default: 200)")
    sp_pr.add_argument("--seed", type=int, default=42, help="Bootstrap seed (default: 42)")
    _add_common(sp_pr)

    sp_rg = sub.add_parser("regime-report", help="Phase 4 causal market regime research (Task 4.3)")
    sp_rg.add_argument("--input", required=True, help="JSON file with bar list (single-asset) or {sym: bars} (multi-asset)")
    sp_rg.add_argument("--symbol", default="SYMBOL", help="Symbol label for single-asset bar list")
    sp_rg.add_argument("--benchmark", default=None, help="Explicit benchmark symbol for multi-asset regime analysis")
    sp_rg.add_argument("--alignment", choices=["inner_join", "strict_complete"], default="inner_join")
    sp_rg.add_argument("--trend-window", type=int, default=20, help="Trend window in bars (default: 20)")
    sp_rg.add_argument("--vol-window", type=int, default=20, help="Volatility window in bars (default: 20)")
    sp_rg.add_argument("--er-threshold", type=float, default=0.30, help="Kaufman ER threshold (default: 0.30)")
    _add_common(sp_rg)

    sp_rk4 = sub.add_parser("portfolio-risk", help="Phase 4 portfolio risk & scenario research (Task 4.4)")
    sp_rk4.add_argument("--input", required=True, help="JSON file with weights, equity_curve, asset_returns, and/or scenarios")
    sp_rk4.add_argument("--weight-kind", choices=["target_weights", "actual_holdings"], default=None)
    sp_rk4.add_argument("--missing-shock-policy", choices=["reject", "partial_coverage"], default=None)
    sp_rk4.add_argument("--run-bootstrap", action="store_true", help="Include Task 4.1 temporal bootstrap estimate")
    sp_rk4.add_argument("--seed", type=int, default=42, help="Bootstrap seed (default: 42)")
    _add_common(sp_rk4)

    sp_sh = sub.add_parser("shell", help="Launch interactive Marcus Quant Terminal REPL")
    sp_sh.add_argument("--resume", action="store_true", help="Resume the latest saved session")
    sp_sh.add_argument("--new-session", action="store_true", help="Force creation of a new session")
    sp_sh.add_argument("--session-id", default=None, help="Resume a specific session ID (e.g. MS-XXXXXXXX)")
    _add_common(sp_sh)

    return p


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass
    if argv is None and len(sys.argv) == 1:
        argv = ["shell"]
    args = build_parser().parse_args(argv)
    pal = _Palette(use_color=not args.no_color)

    if args.command == "shell":
        return run_shell(args, pal)

    data, text = _dispatch_command(args, pal)
    if args.json:
        print(json.dumps(data, indent=2, sort_keys=False))
    else:
        print(text)
    if isinstance(data, dict) and data.get("status") == "ERROR":
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
