#!/usr/bin/env python3
"""Temporal Block Bootstrap Engine for Marcus Phase 4 (Task 4.1).

Python 3.8+ standard-library only (no NumPy/pandas/SciPy). Implements Moving
Block Bootstrap (MBB), Circular Block Bootstrap (CBB), and Politis-Romano
Stationary Bootstrap (SB) for chronological trade P&Ls and portfolio returns.
Additive to Phase 3 (does not modify phase3_robustness.py or _bootstrap_trades).
"""

import math
import random

SCHEMA_VERSION = "4.0.0"

VALID_METHODS = ("moving_block", "circular_block", "stationary_bootstrap")
VALID_SERIES_KINDS = ("trade_pnl", "portfolio_return")
VALID_CONVENTIONS = ("arithmetic", "compounded")

MIN_SAMPLES = {
    "trade_pnl": 20,
    "portfolio_return": 60,
}


def _is_finite_number(val):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _validate_series(series, convention):
    if not isinstance(series, (list, tuple)) or len(series) == 0:
        raise ValueError("Input series must be a non-empty list or tuple")
    cleaned = []
    for idx, val in enumerate(series):
        if not _is_finite_number(val):
            raise ValueError("Invalid non-finite or non-numeric value at index {0}: {1!r}".format(idx, val))
        fval = float(val)
        if convention == "compounded" and fval <= -1.0:
            raise ValueError("Compounded return at index {0} cannot be <= -1.0 (got {1})".format(idx, fval))
        cleaned.append(fval)
    return cleaned


def _validate_params(n, method, block_length, n_boot, seed, series_kind, convention):
    if series_kind not in VALID_SERIES_KINDS:
        raise ValueError("Unsupported series_kind '{0}'; expected one of {1}".format(series_kind, VALID_SERIES_KINDS))
    if convention not in VALID_CONVENTIONS:
        raise ValueError("Unsupported convention '{0}'; expected one of {1}".format(convention, VALID_CONVENTIONS))
    if method not in VALID_METHODS:
        raise ValueError("Unsupported bootstrap method '{0}'; expected one of {1}".format(method, VALID_METHODS))
    if isinstance(n_boot, bool) or not isinstance(n_boot, int) or n_boot < 1:
        raise ValueError("n_boot must be a positive integer (got {0!r})".format(n_boot))
    if isinstance(seed, bool) or not isinstance(seed, int):
        raise ValueError("seed must be an integer (got {0!r})".format(seed))

    if method in ("moving_block", "circular_block"):
        if isinstance(block_length, bool) or not isinstance(block_length, int):
            raise ValueError("block_length for {0} must be an integer (got {1!r})".format(method, block_length))
        if block_length < 1 or block_length > n:
            raise ValueError("block_length={0} out of range [1, {1}]".format(block_length, n))
    else:
        if not _is_finite_number(block_length):
            raise ValueError("average block_length for stationary_bootstrap must be a finite number (got {0!r})".format(block_length))
        fb = float(block_length)
        if fb < 1.0 or fb > float(n):
            raise ValueError("average block_length={0} out of range [1.0, {1}]".format(fb, n))


def moving_block_sample(series, block_length, rng, target_length=None):
    """Sample overlapping contiguous blocks of fixed length L without wrapping."""
    n = len(series)
    t_len = n if target_length is None else int(target_length)
    max_start = n - block_length
    out = []
    while len(out) < t_len:
        start = rng.randint(0, max_start)
        out.extend(series[start:start + block_length])
    return out[:t_len]


def circular_block_sample(series, block_length, rng, target_length=None):
    """Sample overlapping contiguous blocks of fixed length L with circular wrapping."""
    n = len(series)
    t_len = n if target_length is None else int(target_length)
    out = []
    while len(out) < t_len:
        start = rng.randint(0, n - 1)
        for k in range(block_length):
            out.append(series[(start + k) % n])
    return out[:t_len]


def stationary_bootstrap_sample(series, avg_block_length, rng, target_length=None):
    """Politis-Romano stationary bootstrap with geometric block lengths (p = 1 / avg_L)."""
    n = len(series)
    t_len = n if target_length is None else int(target_length)
    p = 1.0 / float(avg_block_length)
    pos = rng.randrange(n)
    out = []
    for _ in range(t_len):
        out.append(series[pos])
        if rng.random() < p:
            pos = rng.randrange(n)
        else:
            pos = (pos + 1) % n
    return out


def percentile(sorted_vals, q):
    """Compute linear-interpolated quantile q in [0, 1] on a pre-sorted non-empty list."""
    if not sorted_vals:
        return None
    if q <= 0.0:
        return float(sorted_vals[0])
    if q >= 1.0:
        return float(sorted_vals[-1])
    pos = (len(sorted_vals) - 1) * float(q)
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_vals[lo])
    frac = pos - lo
    return float(sorted_vals[lo] * (1.0 - frac) + sorted_vals[hi] * frac)


def cumulative_outcome(sample, convention="arithmetic"):
    """Compute total cumulative P&L (arithmetic) or compounded return (compounded)."""
    if convention == "arithmetic":
        return float(sum(sample))
    eq = 1.0
    for r in sample:
        eq *= (1.0 + r)
    return float(eq - 1.0)


def max_drawdown(sample, convention="arithmetic"):
    """Compute non-negative peak-to-trough drawdown under the specified convention."""
    if convention == "arithmetic":
        eq = 0.0
        peak = 0.0
        mdd = 0.0
        for x in sample:
            eq += x
            if eq > peak:
                peak = eq
            dd = peak - eq
            if dd > mdd:
                mdd = dd
        return float(mdd)

    eq = 1.0
    peak = 1.0
    mdd = 0.0
    for r in sample:
        eq *= (1.0 + r)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak if peak > 0.0 else 0.0
        if dd > mdd:
            mdd = dd
    return float(mdd)


def lag1_autocorrelation(series):
    """Compute sample lag-1 Pearson autocorrelation; returns None if undefined."""
    n = len(series)
    if n < 3:
        return None
    x = series[:-1]
    y = series[1:]
    mx = sum(x) / float(len(x))
    my = sum(y) / float(len(y))
    num = sum((x[i] - mx) * (y[i] - my) for i in range(len(x)))
    sx = math.sqrt(sum((v - mx) ** 2 for v in x))
    sy = math.sqrt(sum((v - my) ** 2 for v in y))
    if sx <= 0.0 or sy <= 0.0:
        return None
    return round(num / (sx * sy), 4)


def analyze_temporal_bootstrap(
    series,
    series_kind="trade_pnl",
    method="moving_block",
    block_length=5,
    n_boot=500,
    seed=42,
    convention=None,
):
    """Run temporal block bootstrap analysis and return a structured report."""
    conv = convention if convention is not None else ("arithmetic" if series_kind == "trade_pnl" else "compounded")
    clean = _validate_series(series, conv)
    n = len(clean)
    _validate_params(n, method, block_length, n_boot, seed, series_kind, conv)

    ac1 = lag1_autocorrelation(clean)
    min_req = MIN_SAMPLES[series_kind]
    if n < min_req:
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase4_temporal_bootstrap",
            "series_kind": series_kind,
            "convention": conv,
            "method": method,
            "block_length": block_length,
            "sample_size": n,
            "min_required_samples": min_req,
            "n_boot": n_boot,
            "seed": seed,
            "positive_pct": None,
            "p5": None,
            "p25": None,
            "median": None,
            "p95": None,
            "max_drawdown_p95": None,
            "autocorrelation_lag1": ac1,
            "status": "INSUFFICIENT_EVIDENCE",
            "reason": "Sample size {0} < {1} minimum for {2}".format(n, min_req, series_kind),
        }

    rng = random.Random(int(seed))
    sampler = {
        "moving_block": moving_block_sample,
        "circular_block": circular_block_sample,
        "stationary_bootstrap": stationary_bootstrap_sample,
    }[method]

    outcomes = []
    drawdowns = []
    for _ in range(n_boot):
        draw = sampler(clean, block_length, rng, target_length=n)
        outcomes.append(cumulative_outcome(draw, convention=conv))
        drawdowns.append(max_drawdown(draw, convention=conv))

    outcomes.sort()
    drawdowns.sort()
    pos_pct = round(sum(1 for x in outcomes if x > 0.0) / float(len(outcomes)) * 100.0, 2)

    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase4_temporal_bootstrap",
        "series_kind": series_kind,
        "convention": conv,
        "method": method,
        "block_length": block_length,
        "sample_size": n,
        "min_required_samples": min_req,
        "n_boot": n_boot,
        "seed": seed,
        "positive_pct": pos_pct,
        "p5": round(percentile(outcomes, 0.05), 4),
        "p25": round(percentile(outcomes, 0.25), 4),
        "median": round(percentile(outcomes, 0.50), 4),
        "p95": round(percentile(outcomes, 0.95), 4),
        "max_drawdown_p95": round(percentile(drawdowns, 0.95), 4),
        "autocorrelation_lag1": ac1,
        "status": "OK",
        "reason": None,
    }
