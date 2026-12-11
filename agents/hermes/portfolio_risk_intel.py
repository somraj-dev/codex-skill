#!/usr/bin/env python3
"""Portfolio & Risk Intelligence Engine for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Extends `phase4_risk.py` and `trader-portfolio/portfolio.py` using actual
paper portfolio holdings and trader/config.json risk limits.
Never silently changes risk limits.
"""

import hashlib
import json
import math
import os
import sys
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
for p in (HERE, os.path.join(ROOT, "trader-portfolio"), os.path.join(ROOT, "trader-quant")):
    if p not in sys.path:
        sys.path.insert(0, p)

import phase4_risk as p4_risk  # noqa: E402
import portfolio as port_mod  # noqa: E402
import quant as quant_mod  # noqa: E402

UTC = timezone.utc


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read_json(path, default=None):
    if not path or not os.path.isfile(path):
        return default
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return default


def _load_paper_portfolio(base_dir="trader"):
    sim_path = os.path.join(base_dir, "state", "paper_sim_portfolio.json")
    if os.path.isfile(sim_path):
        doc = _read_json(sim_path)
        if isinstance(doc, dict):
            return doc, sim_path
    std_path = os.path.join(base_dir, "portfolio.json")
    if os.path.isfile(std_path):
        doc = _read_json(std_path)
        if isinstance(doc, dict):
            return doc, std_path
    return {"cash": 0.0, "positions": {}, "realized_pnl": 0.0}, "NONE"


def compute_var_es(returns, confidence=0.95):
    """Historical Value-at-Risk and Expected Shortfall (CVaR) on a return series."""
    if not returns or len(returns) < 10:
        return {"var_pct": None, "expected_shortfall_pct": None, "sample_size": len(returns or [])}
    sorted_r = sorted(float(r) for r in returns)
    idx = max(0, min(len(sorted_r) - 1, int((1.0 - float(confidence)) * len(sorted_r))))
    var_val = sorted_r[idx]
    tail = [r for r in sorted_r if r <= var_val]
    es_val = (sum(tail) / float(len(tail))) if tail else var_val
    return {
        "confidence": confidence,
        "var_pct": round(var_val * 100.0, 4),
        "expected_shortfall_pct": round(es_val * 100.0, 4),
        "sample_size": len(sorted_r),
    }


class PortfolioRiskIntelligence(object):
    """Comprehensive portfolio analytics, exposure, correlation, and stress testing."""

    def __init__(self, base_dir="trader"):
        self.base_dir = base_dir

    def _context_meta(self, source_path, method, horizon="current_snapshot", limitations=None):
        return {
            "data_source": source_path,
            "calculation_method": method,
            "time_horizon": horizon,
            "assumptions": [
                "Paper-trading holdings only (live_trading: false)",
                "Mark-to-market uses latest available prices.json or entry cost basis",
            ],
            "limitations": list(limitations or ["Incomplete intraday tick history if prices.json is absent or stale"]),
            "timestamp": _utc_iso(),
        }

    def overview(self):
        p_doc, p_path = _load_paper_portfolio(self.base_dir)
        prices = _read_json(os.path.join(self.base_dir, "prices.json"), {}) or {}
        if isinstance(prices.get("prices"), dict):
            prices = {k.upper(): float(v["price"] if isinstance(v, dict) else v) for k, v in prices["prices"].items()}
        cash = float(p_doc.get("cash") or 0.0)
        positions = p_doc.get("positions") or {}
        pos_rows = []
        invested = 0.0
        for sym, pos in sorted(positions.items()):
            qty = float(pos.get("qty") or pos.get("shares") or 0.0)
            avg = float(pos.get("avg_price") or pos.get("entry_price") or 0.0)
            cur = float(prices.get(sym.upper(), pos.get("last_price", avg)) or avg)
            val = qty * cur
            invested += val
            pos_rows.append({
                "symbol": sym,
                "qty": qty,
                "avg_price": avg,
                "current_price": cur,
                "market_value": round(val, 2),
                "unrealized_pnl": round((cur - avg) * qty, 2),
                "sector": port_mod.infer_sector(sym) if hasattr(port_mod, "infer_sector") else "Unknown",
            })
        equity = cash + invested
        for row in pos_rows:
            row["weight_pct"] = round((row["market_value"] / equity) * 100.0, 2) if equity > 0 else 0.0
        return {
            "ok": True,
            "equity": round(equity, 2),
            "cash": round(cash, 2),
            "invested": round(invested, 2),
            "cash_pct": round((cash / equity) * 100.0, 2) if equity > 0 else 100.0,
            "realized_pnl": round(float(p_doc.get("realized_pnl") or 0.0), 2),
            "positions": pos_rows,
            "metadata": self._context_meta(
                p_path,
                "Mark-to-market position summation",
                limitations=["No positions recorded" if not pos_rows else "Delayed/cached mark prices"],
            ),
        }

    def exposure_analysis(self):
        ov = self.overview()
        equity = ov["equity"]
        weights = {}
        by_sector = {}
        for p in ov["positions"]:
            w = (p["market_value"] / equity) if equity > 0 else 0.0
            weights[p["symbol"]] = w
            sec = p["sector"]
            by_sector[sec] = round(by_sector.get(sec, 0.0) + w * 100.0, 2)
        hhi = round(sum(w ** 2 for w in weights.values()), 4) if weights else 0.0
        gross_usd = round(sum(abs(p["market_value"]) for p in ov["positions"]), 2)
        net_usd = round(sum(p["market_value"] for p in ov["positions"]), 2)
        p4_res = p4_risk.analyze_portfolio_risk(weights=weights or {"CASH": 1.0}, weight_kind="target_weights")
        return {
            "ok": True,
            "equity": equity,
            "gross_exposure_usd": gross_usd,
            "net_exposure_usd": net_usd,
            "gross_exposure_pct": round((gross_usd / equity) * 100.0, 2) if equity > 0 else 0.0,
            "net_exposure_pct": round((net_usd / equity) * 100.0, 2) if equity > 0 else 0.0,
            "hhi_concentration": hhi,
            "by_sector_pct": by_sector,
            "weights": weights,
            "phase4_risk_metrics": p4_res,
            "metadata": self._context_meta(ov["metadata"]["data_source"], "Herfindahl-Hirschman Index & sector aggregation"),
        }

    def correlation_analysis(self, offline_bars_map=None):
        ov = self.overview()
        syms = [p["symbol"] for p in ov["positions"]]
        if len(syms) < 2 and not offline_bars_map:
            return {
                "ok": False,
                "status": "INSUFFICIENT_DATA",
                "error": "Need >=2 portfolio positions for pairwise correlation analysis.",
                "matrix": {},
                "metadata": self._context_meta(ov["metadata"]["data_source"], "Pearson return correlation"),
            }
        bars_map = dict(offline_bars_map or {})
        syms = sorted(bars_map.keys()) if bars_map else syms
        rets_map = {}
        for s in syms:
            bars = bars_map.get(s) or []
            closes = [float(b["close"]) for b in bars if b.get("close") is not None]
            if len(closes) >= 10:
                rets_map[s] = [(closes[i] - closes[i - 1]) / closes[i - 1] for i in range(1, len(closes)) if closes[i - 1] > 0]
        matrix = {}
        for s1 in sorted(rets_map.keys()):
            matrix[s1] = {}
            for s2 in sorted(rets_map.keys()):
                n = min(len(rets_map[s1]), len(rets_map[s2]))
                matrix[s1][s2] = round(quant_mod.pearson_corr(rets_map[s1][-n:], rets_map[s2][-n:]), 4) if n >= 5 else None
        return {
            "ok": len(matrix) >= 2,
            "symbols": sorted(rets_map.keys()),
            "matrix": matrix,
            "metadata": self._context_meta("bars_map", "Pairwise Pearson correlation on daily returns", horizon="historical_window"),
        }

    def stress_analysis(self, return_series=None):
        ov = self.overview()
        equity = ov["equity"]
        invested = ov["invested"]
        largest = max((p["market_value"] for p in ov["positions"]), default=0.0)
        scenarios = [
            {"scenario": "market_drop_5pct", "impact_usd": round(-0.05 * invested, 2), "post_equity": round(equity - 0.05 * invested, 2)},
            {"scenario": "market_drop_10pct", "impact_usd": round(-0.10 * invested, 2), "post_equity": round(equity - 0.10 * invested, 2)},
            {"scenario": "market_drop_20pct", "impact_usd": round(-0.20 * invested, 2), "post_equity": round(equity - 0.20 * invested, 2)},
            {"scenario": "largest_position_drop_15pct", "impact_usd": round(-0.15 * largest, 2), "post_equity": round(equity - 0.15 * largest, 2)},
        ]
        var_es = compute_var_es(return_series)
        return {
            "ok": True,
            "equity": equity,
            "scenarios": scenarios,
            "var_es_95": var_es,
            "metadata": self._context_meta(ov["metadata"]["data_source"], "Deterministic shock scenarios + historical VaR/ES"),
        }

    def risk_report(self, return_series=None):
        cfg_path = os.path.join(self.base_dir, "config.json")
        cfg = _read_json(cfg_path, {}) or {}
        cfg_hash = hashlib.sha256(json.dumps(cfg, sort_keys=True).encode("utf-8")).hexdigest()[:16]
        exp = self.exposure_analysis()
        stress = self.stress_analysis(return_series=return_series)
        breaches = []
        max_pos_pct = float(cfg.get("max_position_pct", 25.0))
        for sym, w in exp["weights"].items():
            if w * 100.0 > max_pos_pct:
                breaches.append("{0} weight {1:.1f}% exceeds max_position_pct {2:.1f}%".format(sym, w * 100.0, max_pos_pct))
        return {
            "ok": True,
            "exposure": exp,
            "stress": stress,
            "config_sha256": cfg_hash,
            "config_limits": {
                "max_loss_per_trade": cfg.get("max_loss_per_trade"),
                "daily_loss_limit": cfg.get("daily_loss_limit"),
                "max_position_pct": max_pos_pct,
                "paper": cfg.get("paper", True),
            },
            "limit_breaches": breaches,
            "metadata": self._context_meta(exp["metadata"]["data_source"], "Portfolio risk & limit compliance audit"),
        }
