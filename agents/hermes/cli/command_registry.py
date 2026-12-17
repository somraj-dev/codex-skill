#!/usr/bin/env python3
"""Authoritative Command Registry for Marcus Phase 6A CLI.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Serves as the single source of truth for command metadata, aliases, nested
subcommands, argument schemas, required permissions, availability status,
help documentation, and handlers.
"""

VALID_AVAILABILITY = ("AVAILABLE", "WIRE_PENDING", "EXTERNAL", "UNAVAILABLE")


class CommandSpec(object):
    """Canonical specification for a Marcus CLI/slash command."""

    def __init__(
        self,
        name,
        category,
        description,
        usage="",
        aliases=None,
        subcommands=None,
        arg_schema=None,
        required_permissions=None,
        availability="AVAILABLE",
        handler_ref=None,
        help_text="",
        test_ref="",
    ):
        if not name or not str(name).startswith("/"):
            raise ValueError("Canonical command name must start with '/': {0!r}".format(name))
        if availability not in VALID_AVAILABILITY:
            raise ValueError("Invalid availability {0!r} for {1}".format(availability, name))
        self.name = str(name).lower()
        self.category = str(category)
        self.description = str(description)
        self.usage = str(usage or self.name)
        self.aliases = [str(a).lower() for a in (aliases or [])]
        self.subcommands = dict(subcommands or {})
        self.arg_schema = dict(arg_schema or {})
        self.required_permissions = list(required_permissions or [])
        self.availability = availability
        self.handler_ref = handler_ref
        self.help_text = str(help_text or description)
        self.test_ref = str(test_ref)

    def to_dict(self):
        return {
            "name": self.name,
            "category": self.category,
            "description": self.description,
            "usage": self.usage,
            "aliases": list(self.aliases),
            "subcommands": dict(self.subcommands),
            "arg_schema": dict(self.arg_schema),
            "required_permissions": list(self.required_permissions),
            "availability": self.availability,
            "handler_ref": self.handler_ref if isinstance(self.handler_ref, str) else getattr(self.handler_ref, "__name__", None),
            "help_text": self.help_text,
            "test_ref": self.test_ref,
        }


class CommandRegistry(object):
    """Centralized registry with alias, nested subcommand, and permission lookup."""

    def __init__(self):
        self._commands = {}
        self._alias_map = {}

    def register(self, spec):
        if not isinstance(spec, CommandSpec):
            raise TypeError("Expected CommandSpec")
        if spec.name in self._commands:
            raise ValueError("Duplicate command name: {0}".format(spec.name))
        if spec.name in self._alias_map:
            raise ValueError("Command name collides with alias: {0}".format(spec.name))
        for al in spec.aliases:
            if not al.startswith("/"):
                raise ValueError("Alias must start with '/': {0!r}".format(al))
            if al in self._commands or al in self._alias_map:
                raise ValueError("Duplicate alias: {0}".format(al))
        self._commands[spec.name] = spec
        for al in spec.aliases:
            self._alias_map[al] = spec.name
        return spec

    def resolve(self, token):
        if not token:
            return None
        key = str(token).strip().lower()
        if not key.startswith("/"):
            key = "/" + key
        if key in self._commands:
            return self._commands[key]
        canon = self._alias_map.get(key)
        return self._commands.get(canon) if canon else None

    def resolve_nested(self, tokens):
        """Resolve (CommandSpec, subcommand_name, subcommand_meta, remaining_args)."""
        if not tokens:
            return None, None, None, []
        spec = self.resolve(tokens[0])
        if spec is None:
            return None, None, None, list(tokens[1:])
        rest = list(tokens[1:])
        if rest and spec.subcommands:
            sub_tok = rest[0].lower()
            if sub_tok in spec.subcommands:
                return spec, sub_tok, spec.subcommands[sub_tok], rest[1:]
        return spec, None, None, rest

    def list_commands(self, category=None, availability=None):
        items = list(self._commands.values())
        if category:
            cat_l = str(category).lower()
            items = [c for c in items if c.category.lower() == cat_l]
        if availability:
            av_u = str(availability).upper()
            items = [c for c in items if c.availability == av_u]
        return sorted(items, key=lambda c: (c.category, c.name))

    def categories(self):
        return sorted(set(c.category for c in self._commands.values()))

    def all_names_and_aliases(self):
        out = set(self._commands.keys())
        out.update(self._alias_map.keys())
        return sorted(out)

    def check_permissions(self, spec, permissions_dict):
        """Verify all required_permissions are True in loaded permissions.yaml dict."""
        perms = (permissions_dict or {}).get("permissions") or permissions_dict or {}
        missing = []
        for req in spec.required_permissions:
            if not bool(perms.get(req, False)):
                missing.append(req)
        return (len(missing) == 0), missing


def build_default_registry():
    """Build the authoritative Phase 6A CommandRegistry."""
    reg = CommandRegistry()

    def _add(name, cat, desc, **kw):
        reg.register(CommandSpec(name=name, category=cat, description=desc, **kw))

    # --- Core ---
    _add("/help", "Core", "Show context-aware help for commands", usage="/help [command]", aliases=["/?", "/h"],
         arg_schema={"command": {"type": "str", "required": False}}, handler_ref="cli.help_system.format_help", test_ref="test_marcus_phase6a_stage1")
    _add("/commands", "Core", "List all registered commands and availability", usage="/commands [category]", aliases=["/cmds"],
         arg_schema={"category": {"type": "str", "required": False}}, handler_ref="cli.help_system.format_commands_table", test_ref="test_marcus_phase6a_stage1")
    _add("/status", "Core", "Show system health, mode, and policy status", handler_ref="marcus.cmd_status_shell")
    _add("/version", "Core", "Show MARCUS version and frozen phase baseline", aliases=["/ver"], availability="WIRE_PENDING")
    _add("/doctor", "Core", "Run comprehensive diagnostics on engines, permissions, and integrations", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_doctor", test_ref="test_marcus_phase6a_stage3")
    _add("/config", "Core", "Inspect active trader/config.json (read-only)", aliases=["/cfg"], availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_config", test_ref="test_marcus_phase6a_stage3")
    _add("/settings", "Core", "Inspect or update terminal appearance settings", subcommands={"show": {"desc": "Show terminal settings"}, "set": {"desc": "Update setting"}}, availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/theme", "Core", "Inspect or switch terminal color theme", usage="/theme [bloomberg|codex|classic|mono]", availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/permissions", "Core", "Display immutable permissions.yaml safety policy", aliases=["/perms"], availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_permissions", test_ref="test_marcus_phase6a_stage3")
    _add("/approvals", "Core", "Show risk verdicts and explicit-yes approval status", availability="WIRE_PENDING")
    _add("/exit", "Core", "Save session and exit interactive shell", aliases=["/quit", "/q"], handler_ref="marcus.cmd_exit_shell")

    # --- AI and sessions ---
    _add("/ask", "AI & Sessions", "Ask a natural-language quantitative or market question", usage="/ask <question>", required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_ask", test_ref="test_marcus_phase6a_stage3")
    _add("/plan", "AI & Sessions", "Generate a dry-run execution plan without running it", usage="/plan <objective>", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_plan", test_ref="test_marcus_phase6a_stage3")
    _add("/think", "AI & Sessions", "Invoke optional external Codex/Hermes reasoning", availability="EXTERNAL")
    _add("/explain", "AI & Sessions", "Explain a strategy, backtest, or risk artifact", usage="/explain [artifact_id]", availability="WIRE_PENDING")
    _add("/research", "AI & Sessions", "Run Phase 3 autonomous strategy research loop", usage="/research --symbol <SYM> ...", required_permissions=["run_quant_research"], handler_ref="marcus.cmd_research")
    _add("/analyze", "AI & Sessions", "Analyze a symbol using data, quant, and regime engines", usage="/analyze <symbol>", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/review", "AI & Sessions", "Review latest strategy, backtest, and risk artifacts", required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/critic", "AI & Sessions", "Audit overfitting and walk-forward rejections", required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/compare", "AI & Sessions", "Compare persisted strategy versions", usage="/compare <id1> <id2>", required_permissions=["run_quant_research"], handler_ref="marcus.cmd_strategy_compare")
    _add("/summarize", "AI & Sessions", "Summarize current session activity and objectives", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/compact", "AI & Sessions", "Compact current session history", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/clear", "AI & Sessions", "Clear terminal screen", aliases=["/cls"], handler_ref="marcus.cmd_clear")
    _add("/new", "AI & Sessions", "Start a new persistent session", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/resume", "AI & Sessions", "Resume a persisted session by ID or latest", usage="/resume [session_id]", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/sessions", "AI & Sessions", "List persisted MARCUS sessions", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/export", "AI & Sessions", "Export session transcript to JSON or Markdown", usage="/export [format]", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_session_cmd", test_ref="test_marcus_phase6a_stage3")

    # --- Market intelligence ---
    _add("/market", "Market Intelligence", "Show US/NSE market overview and session hours", subcommands={"india": {"desc": "NSE/BSE India overview"}, "us": {"desc": "US overview"}, "global": {"desc": "Global macro overview"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/quote", "Market Intelligence", "Fetch live/delayed/offline quote with provider and freshness", usage="/quote <symbol>", required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/chart", "Market Intelligence", "Render terminal ASCII price summary (no GUI)", usage="/chart <symbol>", required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/scanner", "Market Intelligence", "Run US or NSE opportunity scanner", aliases=["/scan"], subcommands={"us": {"desc": "US scanner"}, "nse": {"desc": "NSE ORB scanner"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/watchlist", "Market Intelligence", "Display current watchlist.json", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/news", "Market Intelligence", "Fetch Yahoo RSS headlines and SEC 8-K filings", usage="/news [symbol]", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/events", "Market Intelligence", "Show SEC EDGAR facts and House PTR events", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/sector", "Market Intelligence", "Show portfolio sector exposure breakdown", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/regime", "Market Intelligence", "Run Phase 4 causal market regime analysis", required_permissions=["run_quant_research"], handler_ref="phase4_cli.run_regime_report_cli")
    _add("/volatility", "Market Intelligence", "Analyze realized and EWMA volatility", aliases=["/vol"], required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/correlation", "Market Intelligence", "Compute cross-asset correlation matrix", aliases=["/corr"], required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/breadth", "Market Intelligence", "Inspect market breadth metrics", required_permissions=["read_market_data"], availability="WIRE_PENDING")
    _add("/liquidity", "Market Intelligence", "Order-book liquidity analytics (not implemented)", required_permissions=["read_market_data"], availability="UNAVAILABLE")

    # --- Quantitative research ---
    _add("/strategies", "Quantitative Research", "Show strategy performance leaderboard", required_permissions=["run_quant_research"], handler_ref="marcus.cmd_strategies")
    _add("/strategy", "Quantitative Research", "Create, inspect, or compare Phase 3 strategies", subcommands={"list": {"desc": "List strategies"}, "info": {"desc": "Inspect strategy"}, "compare": {"desc": "Compare strategies"}}, required_permissions=["run_quant_research"], handler_ref="marcus.cmd_strategy")
    _add("/backtest", "Quantitative Research", "Run or inspect strategy backtest validation", aliases=["/bt"], required_permissions=["run_backtests"], handler_ref="marcus.cmd_backtest")
    _add("/walkforward", "Quantitative Research", "Run out-of-sample walk-forward validation", aliases=["/wf"], required_permissions=["run_backtests"], handler_ref="marcus.cmd_walkforward")
    _add("/montecarlo", "Quantitative Research", "Run 10,000-path Monte Carlo simulation", aliases=["/mc"], required_permissions=["run_backtests"], availability="WIRE_PENDING")
    _add("/bootstrap", "Quantitative Research", "Run Phase 4 temporal block bootstrap", aliases=["/bb"], required_permissions=["run_quant_research"], handler_ref="phase4_cli.run_block_bootstrap_cli")
    _add("/portfolio", "Quantitative Research", "Show paper portfolio or run Phase 4 portfolio research", aliases=["/pf"], required_permissions=["run_quant_research"], handler_ref="marcus.cmd_portfolio")
    _add("/allocation", "Quantitative Research", "Compute position sizing and portfolio weights", aliases=["/alloc"], required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/risk", "Quantitative Research", "Run portfolio risk and concentration report", required_permissions=["run_quant_research"], handler_ref="marcus.cmd_risk")
    _add("/drawdown", "Quantitative Research", "Analyze portfolio drawdown episodes", aliases=["/dd"], required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/attribution", "Quantitative Research", "Show contemporaneous and 1-bar-lagged regime attribution", required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/factor", "Quantitative Research", "Run factor and beta exposure analysis", required_permissions=["run_quant_research"], availability="WIRE_PENDING")
    _add("/alpha", "Quantitative Research", "Standalone alpha-decay store (not implemented)", required_permissions=["run_quant_research"], availability="UNAVAILABLE")
    _add("/optimizer", "Quantitative Research", "Optimize strategy parameters in-sample", aliases=["/opt"], required_permissions=["run_backtests"], handler_ref="marcus.cmd_optimize")

    # --- Paper trading ---
    _add("/paper", "Paper Trading", "Show paper-trading mode status (PAPER_SIM_ONLY)", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/orders", "Paper Trading", "List working, partially filled, and completed paper orders", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/positions", "Paper Trading", "List open paper positions and cost basis", aliases=["/pos"], availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/fills", "Paper Trading", "List simulated paper fills", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/ledger", "Paper Trading", "Inspect paper_sim_ledger.json summary", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")
    _add("/journal", "Paper Trading", "View trade journal summary and entries", aliases=["/jrn"], handler_ref="marcus.cmd_journal")
    _add("/cancel", "Paper Trading", "Cancel an active working paper order", usage="/cancel <order_id>", required_permissions=["write_journal_and_logs"], availability="WIRE_PENDING")
    _add("/pnl", "Paper Trading", "Show realized and unrealized paper P&L", handler_ref="marcus.cmd_performance")
    _add("/exposure", "Paper Trading", "Show paper portfolio gross/net exposure", availability="WIRE_PENDING")
    _add("/reconcile", "Paper Trading", "Reconcile paper portfolio cash, lots, and ledger fills", availability="AVAILABLE", handler_ref="cli.stage3_handlers.handle_paper_cmd", test_ref="test_marcus_phase6a_stage3")

    # --- Skills, agents & integrations ---
    _add("/skills", "Skills & Integrations", "Discover and run native MARCUS and .agents/skills trading skills", subcommands={"list": {"desc": "List skills"}, "search": {"desc": "Search skills"}, "info": {"desc": "Skill details"}, "run": {"desc": "Run skill"}, "status": {"desc": "Skill counts by status"}, "validate": {"desc": "Validate skill dependencies"}}, availability="AVAILABLE", handler_ref="cli.stage2_handlers.handle_skills", test_ref="test_marcus_phase8_e2e")
    _add("/agents", "Skills & Integrations", "List, inspect, and run specialized MARCUS agents", subcommands={"list": {"desc": "List agents"}, "info": {"desc": "Agent details"}, "run": {"desc": "Run agent"}, "status": {"desc": "Agent runtime status"}, "capabilities": {"desc": "Agent capabilities"}, "activity": {"desc": "Agent task activity"}}, availability="AVAILABLE", handler_ref="cli.stage2_handlers.handle_agents", test_ref="test_marcus_phase6a_stage2")
    _add("/tools", "Skills & Integrations", "List the 18 trader-* engines and availability", availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/engines", "Skills & Integrations", "Inspect and verify all 18 quantitative trading engines", subcommands={"list": {"desc": "List engines"}, "info": {"desc": "Engine details"}, "verify": {"desc": "Verify CLI execution"}}, availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/health", "Core", "Comprehensive MARCUS observability health check", availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/data", "Market Intelligence", "Inspect market data provider status and freshness", subcommands={"status": {"desc": "Status"}, "providers": {"desc": "Providers"}, "freshness": {"desc": "Freshness"}}, availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/tasks", "Skills & Integrations", "Inspect MARCUS Task Bus tasks and statuses", availability="AVAILABLE", handler_ref="cli.phase7_handlers.handle_phase7_command")
    _add("/mcp", "Skills & Integrations", "Inspect external MCP server availability", availability="EXTERNAL")
    _add("/plugins", "Skills & Integrations", "Inspect installed plugins", availability="EXTERNAL")
    _add("/extensions", "Skills & Integrations", "Inspect optional Codex/Hermes CLI integrations", availability="EXTERNAL")
    _add("/hooks", "Skills & Integrations", "Inspect registered CLI/audit hooks", availability="WIRE_PENDING")
    _add("/models", "Skills & Integrations", "List available external LLM models", availability="EXTERNAL")
    _add("/model", "Skills & Integrations", "Show or select active external model", availability="EXTERNAL")

    # --- Developer operations ---
    _add("/logs", "Developer Operations", "Tail telemetry and audit JSONL logs", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/debug", "Developer Operations", "Toggle CLI debug output", availability="WIRE_PENDING")
    _add("/test", "Developer Operations", "Run offline regression tests", availability="WIRE_PENDING")
    _add("/audit", "Developer Operations", "Show recent bus audit events", handler_ref="marcus.cmd_audit")
    _add("/cost", "Developer Operations", "Summarize simulated commissions and slippage", availability="WIRE_PENDING")
    _add("/diff", "Developer Operations", "Show repository git status/diff summary", availability="WIRE_PENDING")
    _add("/init", "Developer Operations", "Initialize missing trader/state directories safely", required_permissions=["write_journal_and_logs"], availability="WIRE_PENDING")

    # --- Phase 9.2 Autonomous Research, NSE MCP & Monitoring ---
    _add("/memory", "AI & Sessions", "Search, inspect, and manage persistent research memory", subcommands={"search": {"desc": "Search memory"}, "show": {"desc": "Show record"}, "recent": {"desc": "Recent records"}, "stats": {"desc": "Memory stats"}}, required_permissions=["run_quant_research"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/nse", "Market Intelligence", "NSE India MCP connector (read-only)", subcommands={"status": {"desc": "NSE MCP status"}, "indices": {"desc": "NIFTY/BankNIFTY"}, "quote": {"desc": "NSE quote"}, "breadth": {"desc": "Market breadth"}, "sectors": {"desc": "Sector performance"}, "history": {"desc": "Historical OHLCV"}, "announcements": {"desc": "Corporate announcements"}, "corporate-actions": {"desc": "Corporate actions"}, "fno": {"desc": "F&O metadata"}, "option-chain": {"desc": "Option chain"}, "instruments": {"desc": "NSE instruments"}, "providers": {"desc": "NSE providers"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/monitor", "Market Intelligence", "Controlled market-intelligence polling monitor", subcommands={"start": {"desc": "Start monitor"}, "stop": {"desc": "Stop monitor"}, "history": {"desc": "Monitor execution history"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/alerts", "Market Intelligence", "Inspect and configure market-intelligence alerts", subcommands={"recent": {"desc": "Recent alerts"}, "configure": {"desc": "Configure thresholds"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/discover", "Quantitative Research", "Run evidence-driven strategy discovery and OOS validation", usage="/discover [market or objective]", required_permissions=["run_quant_research", "run_backtests"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/experiments", "Quantitative Research", "List and inspect reproducible strategy experiments", subcommands={"show": {"desc": "Show experiment"}}, required_permissions=["run_quant_research"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/intelligence", "AI & Sessions", "Show MARCUS autonomous research & monitoring status", subcommands={"status": {"desc": "Intelligence status"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/diagnostics", "Core", "Run comprehensive Phase 9.2 and Stage 6 diagnostics", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/supervisor", "Skills & Integrations", "Inspect HermesSupervisor status and recover interrupted tasks", subcommands={"status": {"desc": "Supervisor status"}, "recover": {"desc": "Discover and recover interrupted tasks"}}, required_permissions=["read_market_data"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/pipeline", "Quantitative Research", "Run and inspect Stage 5 research-to-backtest validation pipelines", subcommands={"run": {"desc": "Run pipeline"}, "show": {"desc": "Show pipeline"}, "report": {"desc": "Pipeline report"}, "cancel": {"desc": "Cancel pipeline"}}, required_permissions=["run_quant_research", "run_backtests"], availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/verify", "Core", "Independently verify Stage 1-5 persisted artifacts and hashes", usage="/verify [--stage 1..5|--all]", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/resilience", "Core", "Run Stage 6 failure-injection and resilience diagnostics", usage="/resilience [--report]", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/safety", "Core", "Audit immutable safety invariants and paper-only boundaries", usage="/safety [--audit]", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/readiness", "Core", "Assess Stage 6 paper-trading readiness and persist immutable report", usage="/readiness [--report]", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/execution", "Paper Trading", "Stage 7 execution profiles and deterministic stress testing", subcommands={"profiles": {"desc": "Execution profiles"}, "stress-test": {"desc": "Execution stress test"}}, availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/connections", "Core", "Show Hermes, Codex, and MCP connector status", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/market-data", "Market Intelligence", "Show market-data providers, freshness, and NSE adapter status", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")
    _add("/broker", "Paper Trading", "Show paper-only broker policy and safety invariants", availability="AVAILABLE", handler_ref="cli.phase9_2_handlers.handle_phase9_2_command")

    return reg
