#!/usr/bin/env python3
"""Persistent Intelligence & Artifact Lineage Store for Marcus Phase 2.

Python 3.8+ standard-library only. Stores versioned, FileLock-protected,
atomically written memory under trader/state/memory/ with corruption recovery,
bounded retention/archival, duplicate detection, and strict secret exclusion.
Never stores credentials, API keys, tokens, or acts as a risk-policy store.
"""

import hashlib
import json
import os
import re
import sys
import tempfile
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402

MEMORY_SCHEMA_VERSION = "2.0.0"

CATEGORIES = (
    "research",
    "strategies",
    "experiments",
    "risk",
    "trading",
    "agents",
    "sessions",
)

LINEAGE_PREFIXES = {
    "objective": "OBJ",
    "hypothesis": "HYP",
    "strategy": "STR",
    "experiment": "EXP",
    "validation": "VAL",
    "risk": "RSK",
    "paper_execution": "PEX",
    "performance": "PERF",
}

_SECRET_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "bearer",
    "private_key",
    "credential",
    "alpaca_key",
    "alpaca_secret",
    "ibkr_pass",
    "oauth",
)

_SECRET_VALUE_PATTERNS = (
    re.compile(r"sk-[A-Za-z0-9]{16,}"),
    re.compile(r"PK[A-Za-z0-9]{16,}"),
    re.compile(r"ghp_[A-Za-z0-9]{20,}"),
    re.compile(r"Bearer\s+[A-Za-z0-9\-._~+/]+=*", re.I),
)


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def memory_dir(base_dir="trader"):
    return os.path.join(base_dir, "state", "memory")


def _category_path(category, base_dir="trader"):
    if category not in CATEGORIES:
        raise ValueError("Unsupported memory category: {0}".format(category))
    return os.path.join(memory_dir(base_dir), "{0}.json".format(category))


def _lineage_path(base_dir="trader"):
    return os.path.join(memory_dir(base_dir), "lineage.json")


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".mem_tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def _compute_checksum(records):
    raw = json.dumps(records, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def sanitize_no_secrets(obj):
    """Strip/redact any secret keys or token-like strings before persistence."""
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(sk in kl for sk in _SECRET_KEY_SUBSTRINGS):
                out[k] = "[REDACTED_SECRET]"
            else:
                out[k] = sanitize_no_secrets(v)
        return out
    if isinstance(obj, list):
        return [sanitize_no_secrets(x) for x in obj]
    if isinstance(obj, str):
        s = obj
        for pat in _SECRET_VALUE_PATTERNS:
            s = pat.sub("[REDACTED_SECRET]", s)
        return s
    return obj


def _empty_category_doc(category):
    recs = []
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "contract": "marcus_memory_{0}".format(category),
        "category": category,
        "updated_at": _utc_iso(),
        "checksum": _compute_checksum(recs),
        "records": recs,
    }


def _safe_load_category(path, category):
    if not os.path.isfile(path):
        return _empty_category_doc(category), None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
            raise ValueError("Invalid memory document structure")
        expected = doc.get("checksum")
        if expected and expected != _compute_checksum(doc["records"]):
            raise ValueError("Memory checksum mismatch")
        return doc, None
    except Exception as exc:
        corrupt = "{0}.corrupt.{1}".format(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try:
            os.replace(path, corrupt)
        except OSError:
            pass
        return _empty_category_doc(category), "Recovered from corrupted memory file ({0}): {1}".format(
            os.path.basename(path), exc
        )


def _archive_overflow(category, overflow_records, base_dir="trader"):
    if not overflow_records:
        return None
    arch_dir = os.path.join(memory_dir(base_dir), "archive")
    os.makedirs(arch_dir, exist_ok=True)
    ts = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    arch_path = os.path.join(arch_dir, "{0}_{1}.json".format(category, ts))
    _atomic_write_json(arch_path, {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "category": category,
        "archived_at": _utc_iso(),
        "records": overflow_records,
    })
    return arch_path


def save_memory_record(
    category,
    record,
    base_dir="trader",
    dedupe_key=None,
    provenance=None,
    max_records=500,
    allow_overwrite=False,
):
    """Persist a sanitized, provenance-tagged record into a memory category."""
    path = _category_path(category, base_dir=base_dir)
    clean_record = sanitize_no_secrets(dict(record or {}))
    clean_prov = sanitize_no_secrets(dict(provenance or {}))
    now = _utc_iso()

    if "recorded_at" not in clean_record:
        clean_record["recorded_at"] = now
    if clean_prov:
        clean_record["provenance"] = clean_prov
    if dedupe_key:
        clean_record["dedupe_key"] = str(dedupe_key)

    with bus.FileLock(path):
        doc, warning = _safe_load_category(path, category)
        records = doc["records"]

        if dedupe_key:
            for idx, existing in enumerate(records):
                if existing.get("dedupe_key") == str(dedupe_key):
                    if allow_overwrite and category != "strategies":
                        records[idx] = clean_record
                        doc["updated_at"] = now
                        doc["checksum"] = _compute_checksum(records)
                        _atomic_write_json(path, doc)
                        return {"record": clean_record, "created": False, "updated": True, "warning": warning}
                    return {"record": existing, "created": False, "updated": False, "warning": warning}

        records.append(clean_record)
        if len(records) > int(max_records):
            overflow = records[:-int(max_records)]
            records = records[-int(max_records):]
            _archive_overflow(category, overflow, base_dir=base_dir)

        doc["records"] = records
        doc["updated_at"] = now
        doc["checksum"] = _compute_checksum(records)
        _atomic_write_json(path, doc)
        return {"record": clean_record, "created": True, "updated": False, "warning": warning}


def load_memory_category(category, base_dir="trader"):
    """Load all records from a memory category with corruption recovery."""
    path = _category_path(category, base_dir=base_dir)
    with bus.FileLock(path):
        doc, warning = _safe_load_category(path, category)
    return {"category": category, "records": doc["records"], "warning": warning, "schema_version": doc.get("schema_version")}


def search_memory(
    query=None,
    category=None,
    strategy=None,
    task_id=None,
    experiment_id=None,
    date_prefix=None,
    base_dir="trader",
    limit=50,
):
    """Search across memory categories by text query, strategy, task, experiment, or date."""
    cats = [category] if category else list(CATEGORIES)
    q_low = str(query).strip().lower() if query else None
    matches = []
    warnings = []

    for cat in cats:
        loaded = load_memory_category(cat, base_dir=base_dir)
        if loaded.get("warning"):
            warnings.append(loaded["warning"])
        for rec in loaded["records"]:
            if strategy and str(rec.get("strategy_id", "")).lower() != str(strategy).lower() and str(rec.get("strategy_name", "")).lower() != str(strategy).lower():
                continue
            if task_id and str(rec.get("task_id", "")) != str(task_id):
                continue
            if experiment_id and str(rec.get("experiment_id", "")) != str(experiment_id):
                continue
            if date_prefix and not str(rec.get("recorded_at", "")).startswith(str(date_prefix)):
                continue
            if q_low:
                blob = json.dumps(rec, sort_keys=True).lower()
                if q_low not in blob:
                    continue
            item = dict(rec)
            item["_category"] = cat
            matches.append(item)

    matches.sort(key=lambda r: str(r.get("recorded_at", "")), reverse=True)
    return {
        "count": len(matches[:int(limit)]),
        "total_matched": len(matches),
        "results": matches[:int(limit)],
        "warnings": warnings,
    }


def _empty_lineage_doc():
    return {
        "schema_version": MEMORY_SCHEMA_VERSION,
        "contract": "marcus_artifact_lineage",
        "updated_at": _utc_iso(),
        "counters": {k: 0 for k in LINEAGE_PREFIXES},
        "artifacts": {},
    }


def _safe_load_lineage(path):
    if not os.path.isfile(path):
        return _empty_lineage_doc(), None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or not isinstance(doc.get("artifacts"), dict):
            raise ValueError("Invalid lineage structure")
        return doc, None
    except Exception as exc:
        corrupt = "{0}.corrupt.{1}".format(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try:
            os.replace(path, corrupt)
        except OSError:
            pass
        return _empty_lineage_doc(), "Recovered from corrupted lineage file: {0}".format(exc)


def record_lineage_artifact(
    artifact_type,
    payload,
    parent_ids=None,
    base_dir="trader",
    artifact_id=None,
):
    """Create an immutable lineage artifact with stable ID (e.g. OBJ-0001, STR-0001)."""
    atype = str(artifact_type).lower()
    if atype not in LINEAGE_PREFIXES:
        raise ValueError("Unsupported lineage artifact type: {0}".format(artifact_type))

    path = _lineage_path(base_dir=base_dir)
    clean_payload = sanitize_no_secrets(dict(payload or {}))
    parents = [str(p) for p in (parent_ids or []) if p]

    with bus.FileLock(path):
        doc, warning = _safe_load_lineage(path)
        if artifact_id and artifact_id in doc["artifacts"]:
            return {"artifact": doc["artifacts"][artifact_id], "created": False, "warning": warning}

        counters = doc.setdefault("counters", {k: 0 for k in LINEAGE_PREFIXES})
        counters[atype] = int(counters.get(atype, 0)) + 1
        aid = artifact_id or "{0}-{1:04d}".format(LINEAGE_PREFIXES[atype], counters[atype])

        node = {
            "artifact_id": aid,
            "artifact_type": atype,
            "parent_ids": parents,
            "children_ids": [],
            "created_at": _utc_iso(),
            "payload": clean_payload,
        }
        doc["artifacts"][aid] = node
        for pid in parents:
            pnode = doc["artifacts"].get(pid)
            if pnode is not None and aid not in pnode.setdefault("children_ids", []):
                pnode["children_ids"].append(aid)
        doc["updated_at"] = _utc_iso()
        _atomic_write_json(path, doc)
        return {"artifact": node, "created": True, "warning": warning}


def trace_lineage(artifact_id, base_dir="trader"):
    """Trace full upstream and downstream lineage for any artifact ID."""
    path = _lineage_path(base_dir=base_dir)
    with bus.FileLock(path):
        doc, warning = _safe_load_lineage(path)

    artifacts = doc.get("artifacts") or {}
    root = artifacts.get(artifact_id)
    if not root:
        return {"found": False, "artifact_id": artifact_id, "chain": [], "upstream": [], "downstream": [], "warning": warning}

    upstream = []
    seen_up = set()
    queue_up = list(root.get("parent_ids") or [])
    while queue_up:
        pid = queue_up.pop(0)
        if pid in seen_up or pid not in artifacts:
            continue
        seen_up.add(pid)
        pnode = artifacts[pid]
        upstream.append(pnode)
        queue_up.extend(pnode.get("parent_ids") or [])

    downstream = []
    seen_down = set()
    queue_down = list(root.get("children_ids") or [])
    while queue_down:
        cid = queue_down.pop(0)
        if cid in seen_down or cid not in artifacts:
            continue
        seen_down.add(cid)
        cnode = artifacts[cid]
        downstream.append(cnode)
        queue_down.extend(cnode.get("children_ids") or [])

    upstream.reverse()
    chain = upstream + [root] + downstream
    return {
        "found": True,
        "artifact_id": artifact_id,
        "artifact": root,
        "upstream": upstream,
        "downstream": downstream,
        "chain": chain,
        "warning": warning,
    }


def list_lineage_artifacts(artifact_type=None, base_dir="trader", limit=50):
    path = _lineage_path(base_dir=base_dir)
    with bus.FileLock(path):
        doc, _ = _safe_load_lineage(path)
    items = list((doc.get("artifacts") or {}).values())
    if artifact_type:
        items = [a for a in items if a.get("artifact_type") == artifact_type]
    items.sort(key=lambda a: str(a.get("created_at", "")), reverse=True)
    return items[:int(limit)]
