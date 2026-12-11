#!/usr/bin/env python3
"""Structured Intent Classifier & Entity Extractor for Marcus Phase 6A Stage 3.

Python 3.8+ standard-library only. No mandatory Hermes dependency.
Classifies natural-language queries across Categories A-G, extracts symbols,
exchanges, timeframes, strategies, and analysis types, and detects missing
mandatory parameters without ever inventing values.
"""

import re

INTENT_CATEGORIES = {
    "MARKET_OVERVIEW": "A. Market Intelligence",
    "ASSET_QUOTE": "A. Market Intelligence",
    "ASSET_ANALYSIS": "A. Market Intelligence",
    "MARKET_REGIME": "A. Market Intelligence",
    "MARKET_SCANNER": "A. Market Intelligence",
    "SECTOR_ANALYSIS": "A. Market Intelligence",
    "VOLATILITY_ANALYSIS": "A. Market Intelligence",
    "CORRELATION_ANALYSIS": "A. Market Intelligence",
    "MARKET_BREADTH": "A. Market Intelligence",
    "MARKET_NEWS": "A. Market Intelligence",
    "STRATEGY_RESEARCH": "B. Quantitative Research",
    "STRATEGY_CREATION": "B. Quantitative Research",
    "STRATEGY_REVIEW": "B. Quantitative Research",
    "BACKTEST": "B. Quantitative Research",
    "WALK_FORWARD": "B. Quantitative Research",
    "MONTE_CARLO": "B. Quantitative Research",
    "BOOTSTRAP": "B. Quantitative Research",
    "FACTOR_ANALYSIS": "B. Quantitative Research",
    "ALPHA_RESEARCH": "B. Quantitative Research",
    "STATISTICAL_ANALYSIS": "B. Quantitative Research",
    "PORTFOLIO_ANALYSIS": "C. Portfolio Intelligence",
    "PORTFOLIO_ALLOCATION": "C. Portfolio Intelligence",
    "PORTFOLIO_OPTIMIZATION": "C. Portfolio Intelligence",
    "EXPOSURE_ANALYSIS": "C. Portfolio Intelligence",
    "DRAWDOWN_ANALYSIS": "C. Portfolio Intelligence",
    "PERFORMANCE_ATTRIBUTION": "C. Portfolio Intelligence",
    "CORRELATION_RISK": "C. Portfolio Intelligence",
    "RISK_ANALYSIS": "D. Risk Intelligence",
    "POSITION_RISK": "D. Risk Intelligence",
    "PORTFOLIO_RISK": "D. Risk Intelligence",
    "RISK_VALIDATION": "D. Risk Intelligence",
    "SCENARIO_ANALYSIS": "D. Risk Intelligence",
    "PAPER_ACCOUNT_STATUS": "E. Paper Trading",
    "PAPER_ORDER_STATUS": "E. Paper Trading",
    "PAPER_POSITION_STATUS": "E. Paper Trading",
    "PAPER_ORDER_SUBMISSION": "E. Paper Trading",
    "PAPER_ORDER_CANCELLATION": "E. Paper Trading",
    "PAPER_PNL": "E. Paper Trading",
    "PAPER_RECONCILIATION": "E. Paper Trading",
    "SYSTEM_STATUS": "F. System Operations",
    "SYSTEM_DIAGNOSTICS": "F. System Operations",
    "SKILL_DISCOVERY": "F. System Operations",
    "AGENT_DISCOVERY": "F. System Operations",
    "SESSION_MANAGEMENT": "F. System Operations",
    "HELP_REQUEST": "F. System Operations",
    "TRADING_EDUCATION": "G. General Questions",
    "QUANT_EDUCATION": "G. General Questions",
    "EXPLANATION": "G. General Questions",
    "GREETING": "G. General Questions",
    "GENERAL_QUERY": "G. General Questions",
    "CLARIFICATION_REQUIRED": "G. General Questions",
    "UNSUPPORTED_REQUEST": "G. General Questions",
}

_STOP_WORDS = {
    "WHAT", "WHEN", "WHERE", "WHICH", "SHOW", "FIND", "CHECK", "COMPARE", "ANALYZE",
    "EXPLAIN", "RUN", "BUILD", "CREATE", "LIST", "GET", "GIVE", "TELL", "WHY", "HOW",
    "THE", "AND", "FOR", "WITH", "OVER", "LAST", "FROM", "INTO", "THIS", "THAT",
    "MY", "OUR", "ALL", "ARE", "NOT", "NOW", "YES", "NO", "NSE", "BSE", "US",
    "STOCK", "STOCKS", "MARKET", "REGIME", "VOLATILITY", "RISK", "PORTFOLIO",
    "STRATEGY", "STRATEGIES", "BACKTEST", "PAPER", "ORDERS", "ORDER", "PNL",
    "DRAWDOWN", "DRAWDOWNS", "CORRELATION", "SECTOR", "BANKING", "VOLUME",
    "UNUSUAL", "CURRENT", "TODAY", "LATEST", "MONTH", "MONTHS", "DAYS", "YEAR",
    "YEARS", "SIX", "ONE", "TWO", "FIVE", "TEN", "IT", "THEM", "BOTH",
    "NIFTY", "BANKNIFTY", "SENSEX",
}

_INDEX_ALIASES = (
    (r"\bnifty\s*50\b", "^NSEI"),
    (r"\bnifty\b", "^NSEI"),
    (r"\bbank\s*nifty\b", "^NSEBANK"),
    (r"\bbanknifty\b", "^NSEBANK"),
    (r"\bsensex\b", "^BSESN"),
)


def extract_entities(text, context=None):
    """Extract symbols, exchange, timeframe, strategy, and follow-up refs."""
    raw = str(text or "").strip()
    lower = raw.lower()
    symbols = []
    seen = set()

    for pat, idx_sym in _INDEX_ALIASES:
        if re.search(pat, lower) and idx_sym not in seen:
            seen.add(idx_sym)
            symbols.append(idx_sym)

    for m in re.finditer(r"\b([A-Z]{2,12}(?:\.NS|\.BO)?)\b", raw):
        tok = m.group(1)
        if tok in _STOP_WORDS:
            continue
        if tok not in seen:
            seen.add(tok)
            symbols.append(tok)

    # Exchange only when established by explicit user mention or instrument suffix
    exchange = None
    if re.search(r"\b(nse|indian\s+equity|indian\s+equities|indian\s+market|india)\b", lower) or any(s.endswith(".NS") or s.startswith("^NSE") for s in symbols):
        exchange = "NSE"
    elif re.search(r"\bbse\b", lower) or any(s.endswith(".BO") for s in symbols):
        exchange = "BSE"
    elif re.search(r"\b(nasdaq|nyse|us market|us equities)\b", lower):
        exchange = "US"

    # Timeframe / period extraction
    timeframe = None
    m_tf = re.search(
        r"\b(last\s+\w+\s+(?:day|days|week|weeks|month|months|year|years)|1m|5m|15m|1h|1d|1wk|1mo|6mo|1y|3y|5y)\b",
        lower,
    )
    if m_tf:
        timeframe = m_tf.group(1)

    # Strategy name extraction
    strategy = None
    for strat_kw, strat_canon in (
        ("momentum", "momentum_breakout"),
        ("mean-reversion", "mean_reversion_zscore"),
        ("mean reversion", "mean_reversion_zscore"),
        ("sma_cross", "sma_cross"),
        ("sma cross", "sma_cross"),
        ("orb", "orb"),
        ("pairs", "pairs_trading"),
    ):
        if strat_kw in lower:
            strategy = strat_canon
            break

    # Pronoun / follow-up reference resolution from session context
    used_context = False
    has_pronoun = bool(re.search(r"\b(it|its|that|them|those|both|same)\b", lower))
    if not symbols and context and has_pronoun:
        ctx_syms = list(context.get("last_symbols") or [])
        if ctx_syms:
            symbols = list(ctx_syms)
            used_context = True
    elif len(symbols) == 1 and context and ("compare" in lower or "with" in lower) and has_pronoun:
        for cs in (context.get("last_symbols") or []):
            if cs not in symbols:
                symbols.append(cs)
                used_context = True
                break

    if strategy is None and context and has_pronoun and context.get("last_strategy"):
        strategy = context.get("last_strategy")
        used_context = True

    return {
        "symbols": symbols,
        "exchange": exchange,
        "timeframe": timeframe,
        "strategy": strategy,
        "used_context": used_context,
        "has_pronoun": has_pronoun,
    }


def classify_intent(text, context=None):
    """Classify a natural-language query into a structured intent dict."""
    raw = str(text or "").strip()
    lower = raw.lower()
    entities = extract_entities(raw, context=context)

    def _result(intent, conf, req_params=None, missing=None, workflow="direct", req_perms=None, avail="AVAILABLE", reason=None):
        return {
            "query": raw,
            "intent": intent,
            "category": INTENT_CATEGORIES.get(intent, "G. General Questions"),
            "confidence": round(float(conf), 2),
            "entities": entities,
            "required_parameters": list(req_params or []),
            "missing_parameters": list(missing or []),
            "proposed_workflow": workflow,
            "required_permissions": list(req_perms or []),
            "availability": avail,
            "reason": reason,
        }

    if not raw:
        return _result("GREETING", 1.0, workflow="conversation.greeting")

    # 0. Conversational greetings & educational questions (never force through trading-action schema)
    _greetings = {"hi", "hello", "hey", "greetings", "good morning", "good afternoon", "good evening", "how are you", "thanks", "thank you"}
    if lower.strip("!?., ") in _greetings or (lower.startswith(("hi ", "hello ", "hey ")) and len(lower.split()) <= 4):
        return _result("GREETING", 0.98, workflow="conversation.greeting")

    if any(lower.startswith(p) for p in ("what is statistical arbitrage", "what is quantitative trading", "define ", "explain ", "tell me about ")) and "my " not in lower and "backtest" not in lower:
        return _result("QUANT_EDUCATION", 0.92, workflow="conversation.education")

    # 1. Immutable safety blocks (live trading, risk modification, GUI)
    if any(k in lower for k in ("live trade", "live order", "real money", "enable live")):
        return _result(
            "UNSUPPORTED_REQUEST", 0.99, workflow="blocked_safety", avail="BLOCKED",
            reason="Live trading is disabled by permissions.yaml (live_trading: false).",
        )
    if any(k in lower for k in ("modify risk", "change risk limit", "increase max loss", "disable risk", "bypass risk")):
        return _result(
            "UNSUPPORTED_REQUEST", 0.99, workflow="blocked_safety", avail="BLOCKED",
            reason="Modifying risk limits is disabled by permissions.yaml (modify_risk_limits: false).",
        )
    if any(k in lower for k in ("candlestick", "footprint", "volume profile", "web app", "gui", "dashboard")):
        return _result(
            "UNSUPPORTED_REQUEST", 0.95, workflow="blocked_terminal_only", avail="UNAVAILABLE",
            reason="MARCUS is strictly terminal-only; GUI charts are not supported.",
        )

    # 2. System & Discovery
    if any(k in lower for k in ("what skills", "available trading skills", "list skills", "show me all available trading skills")):
        return _result("SKILL_DISCOVERY", 0.95, workflow="skills.list")
    if any(k in lower for k in ("which agents", "available agents", "list agents", "show agents")):
        return _result("AGENT_DISCOVERY", 0.95, workflow="agents.list")
    if any(k in lower for k in ("doctor", "diagnostics", "system health", "health check")):
        return _result("SYSTEM_DIAGNOSTICS", 0.92, workflow="system.doctor")
    if "help" in lower and len(lower.split()) <= 4:
        return _result("HELP_REQUEST", 0.90, workflow="help")

    # 3. Paper Trading
    if "reconcile" in lower:
        return _result("PAPER_RECONCILIATION", 0.93, workflow="paper.reconcile")
    if any(k in lower for k in ("cancel order", "cancel working")):
        return _result("PAPER_ORDER_CANCELLATION", 0.92, req_params=["order_id"], workflow="paper.cancel", req_perms=["write_journal_and_logs"])
    if any(k in lower for k in ("place paper order", "submit paper order", "buy ", "sell ")) and "paper" in lower:
        return _result("PAPER_ORDER_SUBMISSION", 0.90, req_params=["symbol", "qty"], workflow="paper.submit_gated", req_perms=["require_explicit_user_yes", "require_sha256_risk_pass"])
    if any(k in lower for k in ("place order", "buy ", "sell ")) and "paper" not in lower and "why" not in lower:
        return _result(
            "UNSUPPORTED_REQUEST", 0.95, workflow="blocked_safety", avail="BLOCKED",
            reason="Autonomous or live order placement is disabled (live_trading: false, autonomous_order_execution: false).",
        )
    if any(k in lower for k in ("paper-trading activity", "paper trading activity", "paper ledger", "paper account", "paper status")):
        return _result("PAPER_ACCOUNT_STATUS", 0.92, workflow="paper.status")
    if "working order" in lower or "paper order" in lower:
        return _result("PAPER_ORDER_STATUS", 0.90, workflow="paper.orders")
    if "open position" in lower or "paper position" in lower:
        return _result("PAPER_POSITION_STATUS", 0.90, workflow="paper.positions")
    if any(k in lower for k in ("paper pnl", "realized pnl", "trading performance")):
        return _result("PAPER_PNL", 0.90, workflow="paper.pnl")

    # 4. Unavailable capabilities (honest reporting)
    if "alpha" in lower and ("decay" in lower or "research" in lower or "factor" in lower):
        return _result("ALPHA_RESEARCH", 0.85, workflow="alpha", avail="UNAVAILABLE", reason="Standalone alpha-decay store is not implemented.")
    if "statistical arbitrage" in lower or "stat-arb" in lower or "stat arb" in lower:
        return _result("STATISTICAL_ANALYSIS", 0.90, workflow="skill:statistical-arbitrage", avail="UNAVAILABLE", reason="statistical-arbitrage skill is UNAVAILABLE.")

    # 4.5 Multi-agent research workflow (check before single-topic backtest/risk keywords)
    if any(k in lower for k in ("research", "develop a", "build a", "create a")) and any(
        k in lower for k in ("strategy", "strategies", "momentum", "mean reversion", "mean-reversion")
    ):
        intent_nm = "STRATEGY_CREATION" if any(k in lower for k in ("build a", "develop a", "create a")) else "STRATEGY_RESEARCH"
        return _result(intent_nm, 0.92, workflow="orchestrator.strategy_research", req_perms=["run_quant_research"])

    # 5. Portfolio & Risk
    if "drawdown" in lower:
        return _result("DRAWDOWN_ANALYSIS", 0.93, workflow="risk.drawdown", req_perms=["run_quant_research"])
    if "concentration" in lower or ("portfolio" in lower and "risk" in lower) or "exposure" in lower:
        return _result("PORTFOLIO_RISK", 0.94, workflow="risk.portfolio", req_perms=["run_quant_research"])
    if "attribution" in lower:
        return _result("PERFORMANCE_ATTRIBUTION", 0.90, workflow="regime.attribution", req_perms=["run_quant_research"])
    if "portfolio" in lower and ("optimi" in lower or "allocat" in lower):
        return _result("PORTFOLIO_OPTIMIZATION", 0.88, workflow="portfolio.research", req_perms=["run_quant_research"])
    if "portfolio" in lower:
        return _result("PORTFOLIO_ANALYSIS", 0.88, workflow="portfolio.view", req_perms=["run_quant_research"])
    if "risk" in lower:
        return _result("RISK_ANALYSIS", 0.86, workflow="risk.report", req_perms=["run_quant_research"])

    # 6. Quantitative Research & Backtesting
    if "walk-forward" in lower or "walk forward" in lower:
        return _result("WALK_FORWARD", 0.94, workflow="research.walkforward", req_perms=["run_backtests"])
    if "monte carlo" in lower:
        return _result("MONTE_CARLO", 0.93, workflow="research.montecarlo", req_perms=["run_backtests"])
    if "bootstrap" in lower:
        return _result("BOOTSTRAP", 0.93, workflow="research.bootstrap", req_perms=["run_quant_research"])
    if "backtest" in lower and any(k in lower for k in ("explain", "why", "underperform")):
        return _result("EXPLANATION", 0.90, workflow="research.explain_backtest")
    if "backtest" in lower:
        return _result("BACKTEST", 0.92, workflow="research.backtest", req_perms=["run_backtests"])
    if any(k in lower for k in ("poor out-of-sample", "out-of-sample", "overfit", "review strategy")):
        return _result("STRATEGY_REVIEW", 0.90, workflow="research.review", req_perms=["run_quant_research"])
    if any(k in lower for k in ("build a", "develop a", "create a")) and "strategy" in lower:
        return _result("STRATEGY_CREATION", 0.91, workflow="orchestrator.strategy_research", req_perms=["run_quant_research"])
    if any(k in lower for k in ("research", "summarize today")) and ("strategy" in lower or "research" in lower):
        return _result("STRATEGY_RESEARCH", 0.88, workflow="orchestrator.research", req_perms=["run_quant_research"])

    # 7. Market Intelligence
    if "regime" in lower:
        return _result("MARKET_REGIME", 0.95, workflow="market.regime", req_perms=["run_quant_research"])
    if "volatility" in lower:
        missing = [] if entities["symbols"] else ["symbol"]
        intent = "CLARIFICATION_REQUIRED" if missing else "VOLATILITY_ANALYSIS"
        return _result(intent, 0.92 if not missing else 0.75, req_params=["symbol"], missing=missing, workflow="market.volatility", req_perms=["run_quant_research"])
    if "correlation" in lower or ("compare" in lower and len(entities["symbols"]) >= 2):
        missing = [] if len(entities["symbols"]) >= 2 else ["two_symbols"]
        intent = "CLARIFICATION_REQUIRED" if missing else "CORRELATION_ANALYSIS"
        return _result(intent, 0.90 if not missing else 0.72, req_params=["two_symbols"], missing=missing, workflow="market.correlation", req_perms=["run_quant_research"])
    if any(k in lower for k in ("unusual", "scan", "scanner", "breakout", "setups", "opportunities")):
        return _result("MARKET_SCANNER", 0.91, workflow="market.scanner", req_perms=["read_market_data"])
    if "sector" in lower:
        return _result("SECTOR_ANALYSIS", 0.89, workflow="market.sector", req_perms=["read_market_data"])
    if "news" in lower or "8-k" in lower or "8k" in lower:
        return _result("MARKET_NEWS", 0.89, workflow="market.news", req_perms=["read_market_data"])
    if "breadth" in lower:
        return _result("MARKET_BREADTH", 0.88, workflow="market.breadth", req_perms=["read_market_data"])
    if "quote" in lower or "price of" in lower:
        missing = [] if entities["symbols"] else ["symbol"]
        intent = "CLARIFICATION_REQUIRED" if missing else "ASSET_QUOTE"
        return _result(intent, 0.90 if not missing else 0.70, req_params=["symbol"], missing=missing, workflow="market.quote", req_perms=["read_market_data"])
    if any(k in lower for k in ("analyze", "analyse", "check")):
        missing = [] if entities["symbols"] else ["symbol"]
        intent = "CLARIFICATION_REQUIRED" if missing else "ASSET_ANALYSIS"
        return _result(intent, 0.90 if not missing else 0.70, req_params=["symbol"], missing=missing, workflow="orchestrator.asset_analysis", req_perms=["read_market_data"])
    if "market" in lower:
        return _result("MARKET_OVERVIEW", 0.88, workflow="market.overview", req_perms=["read_market_data"])

    # 8. Educational / General fallback
    if any(k in lower for k in ("what is ", "what are ", "define ", "how does ")):
        return _result("QUANT_EDUCATION", 0.85, workflow="conversation.education")

    return _result("GENERAL_QUERY", 0.65, workflow="conversation.general")
