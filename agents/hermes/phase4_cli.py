#!/usr/bin/env python3
"""Phase 4 Research CLI Helpers for Marcus (Task 4.5).

Python 3.8+ standard-library only. Bridges Marcus CLI / shell commands to the
frozen Phase 4 research modules:
  - phase4_bootstrap.py (Task 4.1)
  - phase4_portfolio_research.py (Task 4.2)
  - phase4_regime.py (Task 4.3)
  - phase4_risk.py (Task 4.4)

Strictly research-only: never places orders, connects to brokers, modifies
risk limits, or bypasses trader-risk/check.py.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import phase4_bootstrap as p4_boot  # noqa: E402
import phase4_portfolio_research as p4_pr  # noqa: E402
import phase4_regime as p4_reg  # noqa: E402
import phase4_risk as p4_risk  # noqa: E402


def _load_json_file(path):
    if not path or not isinstance(path, str):
        raise ValueError("Missing required --input JSON file path.")
    if not os.path.isfile(path):
        raise ValueError("Input file not found: {0}".format(path))
    with open(path, "r", encoding="utf-8") as fh:
        try:
            return json.load(fh)
        except json.JSONDecodeError as exc:
            raise ValueError("Malformed JSON in {0}: {1}".format(path, exc))


def _parse_kv_weights(raw_weights):
    """Parse 'AAPL=0.6,MSFT=0.4' or JSON dict string into {sym: float}."""
    s = str(raw_weights or "").strip()
    if not s:
        raise ValueError("Empty --weights argument.")
    if s.startswith("{"):
        try:
            parsed = json.loads(s)
        except json.JSONDecodeError as exc:
            raise ValueError("Invalid JSON in --weights: {0}".format(exc))
        if not isinstance(parsed, dict):
            raise ValueError("--weights JSON must be an object mapping symbol -> weight.")
        return parsed
    out = {}
    for part in s.split(","):
        part = part.strip()
        if not part or "=" not in part:
            raise ValueError("Invalid weight entry '{0}'; expected SYMBOL=WEIGHT.".format(part))
        sym, val_s = part.split("=", 1)
        sym = sym.strip().upper()
        if not sym:
            raise ValueError("Empty symbol in --weights.")
        try:
            out[sym] = float(val_s.strip())
        except ValueError:
            raise ValueError("Non-numeric weight '{0}' for {1}.".format(val_s.strip(), sym))
    return out


def _fmt_num(val, suffix=""):
    if val is None:
        return "N/A (unavailable)"
    return "{0}{1}".format(val, suffix)


def run_block_bootstrap_cli(args):
    """Execute Task 4.1 temporal block bootstrap from CLI args."""
    if args.input and args.returns:
        raise ValueError("Provide either --input or --returns, not both.")
    if args.input:
        doc = _load_json_file(args.input)
        if isinstance(doc, dict):
            series = doc.get("series")
        elif isinstance(doc, list):
            series = doc
        else:
            raise ValueError("Bootstrap input JSON must be a list of numbers or {'series': [...]}.")
    elif args.returns:
        series = []
        for tok in args.returns.split(","):
            tok = tok.strip()
            if not tok:
                continue
            try:
                series.append(float(tok))
            except ValueError:
                raise ValueError("Non-numeric observation in --returns: {0!r}".format(tok))
    else:
        raise ValueError("Provide --input <json> or --returns <comma-separated numbers>.")

    res = p4_boot.analyze_temporal_bootstrap(
        series,
        series_kind=args.series_kind,
        method=args.method,
        block_length=args.block_length,
        n_boot=args.n_boot,
        seed=args.seed,
    )
    lines = [
        "PHASE 4 BLOCK BOOTSTRAP (RESEARCH ONLY)",
        "  Status: {0} | Method: {1} | Series Kind: {2}".format(
            res.get("status"), res.get("method"), res.get("series_kind")
        ),
        "  Sample Size: {0} | Block Length: {1} | n_boot: {2} | Seed: {3}".format(
            res.get("sample_size"), res.get("block_length"), res.get("n_boot"), res.get("seed")
        ),
    ]
    if res.get("status") != "OK":
        lines.append("  Reason: {0}".format(res.get("reason")))
    else:
        lines.extend([
            "  Positive %: {0} | Median: {1} | P5: {2} | P95: {3}".format(
                _fmt_num(res.get("positive_pct"), "%"),
                _fmt_num(res.get("median")),
                _fmt_num(res.get("p5")),
                _fmt_num(res.get("p95")),
            ),
            "  Max Drawdown P95: {0} | Lag-1 Autocorr: {1}".format(
                _fmt_num(res.get("max_drawdown_p95")),
                _fmt_num(res.get("autocorrelation_lag1")),
            ),
        ])
    return res, "\n".join(lines)


def run_portfolio_research_cli(args):
    """Execute Task 4.2 multi-asset portfolio research from CLI args."""
    doc = _load_json_file(args.input)
    if not isinstance(doc, dict):
        raise ValueError("Portfolio research input JSON must be an object.")
    if "asset_returns" in doc:
        asset_returns = doc["asset_returns"]
        file_weights = doc.get("weights")
    else:
        asset_returns = doc
        file_weights = None

    if args.equal_weight:
        if args.weights:
            raise ValueError("Do not pass --weights together with --equal-weight.")
        weights = None
        w_mode = "equal_weight"
    elif args.weights:
        weights = _parse_kv_weights(args.weights)
        w_mode = "explicit"
    elif file_weights is not None:
        weights = file_weights
        w_mode = "explicit"
    else:
        raise ValueError("Provide --weights, weights in --input, or pass --equal-weight explicitly.")

    res = p4_pr.run_portfolio_research(
        asset_returns,
        weights=weights,
        weighting_mode=w_mode,
        alignment_policy=args.alignment,
        periods_per_year=args.periods_per_year,
        risk_free_rate=args.risk_free_rate,
        bootstrap_method=args.bootstrap_method,
        bootstrap_block_length=args.block_length,
        bootstrap_n_boot=args.n_boot,
        bootstrap_seed=args.seed,
    )
    lines = [
        "PHASE 4 MULTI-ASSET PORTFOLIO RESEARCH (RESEARCH ONLY)",
        "  Status: {0} | Symbols: {1} | Alignment: {2} (retained={3}, discarded={4})".format(
            res.get("status"),
            ",".join(res.get("symbols") or []),
            (res.get("alignment") or {}).get("policy"),
            (res.get("alignment") or {}).get("retained_count"),
            (res.get("alignment") or {}).get("discarded_count"),
        ),
    ]
    if res.get("status") != "OK":
        lines.append("  Reason: {0}".format(res.get("reason")))
    else:
        tb = res.get("temporal_robustness") or {}
        lines.extend([
            "  Total Return: {0} | Max Drawdown: {1} | Final Equity: {2}".format(
                _fmt_num(res.get("total_return")),
                _fmt_num(res.get("max_drawdown")),
                _fmt_num(res.get("final_equity")),
            ),
            "  Annualized Return: {0} | Annualized Vol: {1} | Sharpe: {2}".format(
                _fmt_num(res.get("annualized_return")),
                _fmt_num(res.get("volatility")),
                _fmt_num(res.get("sharpe_ratio")),
            ),
            "  Temporal Bootstrap: {0} (method={1}, median={2})".format(
                tb.get("status"), tb.get("method"), _fmt_num(tb.get("median"))
            ),
        ])
    return res, "\n".join(lines)


def run_regime_report_cli(args):
    """Execute Task 4.3 causal regime analysis (single- or multi-asset) from CLI args."""
    doc = _load_json_file(args.input)
    if isinstance(doc, list):
        res = p4_reg.analyze_regime(
            doc,
            symbol=args.symbol or "SYMBOL",
            trend_window=args.trend_window,
            vol_window=args.vol_window,
            er_threshold=args.er_threshold,
        )
        lines = [
            "PHASE 4 CAUSAL REGIME REPORT (RESEARCH ONLY)",
            "  Symbol: {0} | Status: {1} | Sample Size: {2}/{3}".format(
                res.get("symbol"), res.get("status"), res.get("sample_size"), res.get("required_history")
            ),
        ]
        if res.get("status") != "OK":
            lines.append("  Reason: {0}".format(res.get("reason")))
        else:
            lines.extend([
                "  Current Regime: {0} | Structure: {1} | Confidence (heuristic): {2}".format(
                    res.get("current_regime"), res.get("market_structure"), _fmt_num(res.get("confidence"))
                ),
                "  Note: Retrospective causal indicators; confidence is not a calibrated probability.",
            ])
        return res, "\n".join(lines)

    if isinstance(doc, dict):
        asset_bars = doc.get("asset_bars", doc)
        weights = doc.get("weights")
        bench = args.benchmark or doc.get("benchmark_symbol")
        res = p4_reg.analyze_multi_asset_regime(
            asset_bars,
            weights=weights,
            alignment_policy=args.alignment,
            benchmark_symbol=bench,
            trend_window=args.trend_window,
            vol_window=args.vol_window,
            er_threshold=args.er_threshold,
        )
        attr = res.get("portfolio_regime_analysis") or {}
        lines = [
            "PHASE 4 MULTI-ASSET REGIME REPORT (RESEARCH ONLY)",
            "  Status: {0} | Benchmark: {1} ({2}) | Alignment: {3}".format(
                res.get("status"),
                res.get("benchmark_symbol"),
                res.get("benchmark_selection_policy"),
                (res.get("alignment") or {}).get("policy"),
            ),
        ]
        if res.get("status") != "OK":
            lines.append("  Reason: {0}".format(res.get("reason")))
        else:
            lines.append(
                "  Attribution: contemporaneous={0} | lagged_1_bar={1}".format(
                    attr.get("status"), attr.get("lagged_status")
                )
            )
        return res, "\n".join(lines)

    raise ValueError("Regime input JSON must be a list of bars or a dict of symbol -> bars.")


def run_portfolio_risk_cli(args):
    """Execute Task 4.4 portfolio risk research from CLI args."""
    doc = _load_json_file(args.input)
    if not isinstance(doc, dict):
        raise ValueError("Portfolio risk input JSON must be an object.")

    weights = doc.get("weights")
    if weights is None:
        if doc.get("equity_curve") is not None and not doc.get("asset_returns"):
            # Standalone drawdown mode if only equity_curve is supplied
            res = p4_risk.analyze_portfolio_drawdown(doc["equity_curve"], dates=doc.get("dates"))
            lines = [
                "PHASE 4 PORTFOLIO DRAWDOWN RESEARCH (RESEARCH ONLY)",
                "  Status: {0} | Max DD: {1} | Recovery: {2}".format(
                    res.get("status"), _fmt_num(res.get("max_drawdown")), res.get("recovery_status")
                ),
            ]
            return res, "\n".join(lines)
        raise ValueError("Input JSON must contain 'weights' (or 'equity_curve' for standalone drawdown).")

    res = p4_risk.analyze_portfolio_risk(
        weights=weights,
        equity_curve=doc.get("equity_curve"),
        asset_returns=doc.get("asset_returns"),
        scenarios=doc.get("scenarios"),
        categories=doc.get("categories"),
        weight_kind=args.weight_kind or doc.get("weight_kind", "target_weights"),
        missing_shock_policy=args.missing_shock_policy or doc.get("missing_shock_policy", "reject"),
        run_bootstrap=bool(args.run_bootstrap),
        bootstrap_seed=args.seed,
    )
    exp = res.get("exposure") or {}
    conc = res.get("concentration") or {}
    dd = res.get("drawdown") or {}
    sc = res.get("scenarios") or {}
    lines = [
        "PHASE 4 PORTFOLIO RISK RESEARCH (RESEARCH ONLY)",
        "  Exposure ({0}): gross={1} | net={2} | long={3} | short={4}".format(
            exp.get("weight_kind"),
            _fmt_num(exp.get("gross_exposure")),
            _fmt_num(exp.get("net_exposure")),
            _fmt_num(exp.get("long_exposure")),
            _fmt_num(exp.get("short_exposure")),
        ),
        "  Concentration: status={0} | HHI={1} | Effective Holdings={2}".format(
            conc.get("status"), _fmt_num(conc.get("hhi")), _fmt_num(conc.get("effective_holdings"))
        ),
    ]
    if dd:
        lines.append(
            "  Drawdown: status={0} | max_dd={1} | recovery={2}".format(
                dd.get("status"), _fmt_num(dd.get("max_drawdown")), dd.get("recovery_status")
            )
        )
    if sc:
        lines.append(
            "  Scenarios ({0}): count={1}".format(
                sc.get("missing_shock_policy"), sc.get("scenario_count")
            )
        )
    return res, "\n".join(lines)
