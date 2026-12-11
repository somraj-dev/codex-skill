#!/usr/bin/env python3
"""Research Memory Data Models & Provenance Contracts for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Distinguishes verified facts, model-generated hypotheses, and unverified
observations, and preserves full version history without silent overwrites.
"""

import hashlib
import json
import uuid
from datetime import datetime, timedelta, timezone

UTC = timezone.utc

EPISTEMIC_LABELS = (
    "VERIFIED",
    "MODEL-GENERATED",
    "HYPOTHESIS",
    "UNVERIFIED",
    "INSUFFICIENT DATA",
    "PROVIDER UNAVAILABLE",
)

RECORD_TYPES = (
    "investigation",
    "hypothesis",
    "observation",
    "conclusion",
    "strategy_run",
    "paper_experiment",
)

RECORD_STATUSES = (
    "OPEN",
    "COMPLETED",
    "FAILED",
    "REJECTED",
    "SUPERSEDED",
    "EXPIRED",
)


def utc_iso(dt=None):
    return (dt or datetime.now(UTC)).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(ts):
    if not ts or not isinstance(ts, str):
        return None
    s = ts.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=UTC)
        return dt.astimezone(UTC)
    except Exception:
        return None


def compute_content_hash(payload):
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def normalize_epistemic_label(label):
    val = str(label or "UNVERIFIED").strip().upper().replace("_", "-")
    if val == "INSUFFICIENT-DATA":
        val = "INSUFFICIENT DATA"
    elif val == "PROVIDER-UNAVAILABLE":
        val = "PROVIDER UNAVAILABLE"
    if val not in EPISTEMIC_LABELS:
        raise ValueError("Invalid epistemic_label: {0!r}. Must be one of {1}".format(label, EPISTEMIC_LABELS))
    return val


def build_research_record(
    objective,
    record_type="investigation",
    status="COMPLETED",
    epistemic_label="UNVERIFIED",
    symbols=None,
    strategies=None,
    sectors=None,
    events=None,
    agents=None,
    data_sources=None,
    market_data_refs=None,
    strategy_run_refs=None,
    summary="",
    findings=None,
    contradictions=None,
    limitations=None,
    provenance=None,
    retention_days=90,
    record_id=None,
):
    """Construct a validated, versioned research memory record."""
    if record_type not in RECORD_TYPES:
        raise ValueError("Invalid record_type: {0!r}".format(record_type))
    if status not in RECORD_STATUSES:
        raise ValueError("Invalid status: {0!r}".format(status))
    label = normalize_epistemic_label(epistemic_label)

    now_dt = datetime.now(UTC)
    now_str = utc_iso(now_dt)
    exp_str = utc_iso(now_dt + timedelta(days=int(retention_days))) if retention_days and int(retention_days) > 0 else None

    prov = dict(provenance or {})
    if not prov.get("source"):
        raise ValueError("provenance.source is required (never fabricate attribution)")
    prov.setdefault("timestamp", now_str)

    rid = record_id or "RM-{0}".format(uuid.uuid4().hex[:10].upper())
    core = {
        "objective": str(objective or "").strip(),
        "record_type": record_type,
        "status": status,
        "epistemic_label": label,
        "symbols": sorted(set(str(s).strip().upper() for s in (symbols or []) if str(s).strip())),
        "strategies": sorted(set(str(s).strip() for s in (strategies or []) if str(s).strip())),
        "sectors": sorted(set(str(s).strip() for s in (sectors or []) if str(s).strip())),
        "events": sorted(set(str(s).strip() for s in (events or []) if str(s).strip())),
        "agents": sorted(set(str(a).strip() for a in (agents or []) if str(a).strip())),
        "data_sources": sorted(set(str(d).strip() for d in (data_sources or []) if str(d).strip())),
        "market_data_refs": list(market_data_refs or []),
        "strategy_run_refs": list(strategy_run_refs or []),
        "summary": str(summary or "").strip(),
        "findings": dict(findings or {}) if isinstance(findings, dict) else list(findings or []),
        "contradictions": list(contradictions or []),
        "limitations": list(limitations or []),
        "provenance": prov,
    }

    rec = {
        "record_id": rid,
        "version": 1,
        "created_at": now_str,
        "updated_at": now_str,
        "expires_at": exp_str,
        "content_hash": compute_content_hash(core),
        "history": [],
    }
    rec.update(core)
    return rec


def is_record_expired(record, now_dt=None):
    exp = record.get("expires_at")
    if not exp:
        return False
    dt = parse_iso(exp)
    if dt is None:
        return False
    return (now_dt or datetime.now(UTC)) >= dt
