#!/usr/bin/env python3
"""Persistent Strategy Intelligence & Research Lineage for Marcus Phase 3.

Python 3.8+ standard-library only. Additive to Phase 2 memory.py; stores
versioned, FileLock-protected, checksummed research artifacts under
trader/state/phase3/ without modifying Phase 2 memory or risk policies.
"""

import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

UTC = timezone.utc
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import memory as p2_memory  # noqa: E402

SCHEMA_VERSION = "3.0.0"

STORES = (
    "hypotheses",
    "strategies",
    "experiments",
    "optimizations",
    "walkforward",
    "robustness",
    "tournaments",
    "candidates",
    "rejected",
)


def _utc_iso():
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def phase3_dir(base_dir="trader"):
    return os.path.join(base_dir, "state", "phase3")


def _store_path(store_name, base_dir="trader"):
    if store_name not in STORES:
        raise ValueError("Unsupported Phase 3 store: {0}".format(store_name))
    return os.path.join(phase3_dir(base_dir), "{0}.json".format(store_name))


def _lineage_path(base_dir="trader"):
    return os.path.join(phase3_dir(base_dir), "research_lineage.json")


def _checksum(records):
    raw = json.dumps(records, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".p3_tmp_", suffix=".json", dir=parent)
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


def _empty_store(store_name):
    recs = []
    return {
        "schema_version": SCHEMA_VERSION,
        "contract": "marcus_phase3_{0}".format(store_name),
        "store": store_name,
        "updated_at": _utc_iso(),
        "checksum": _checksum(recs),
        "records": recs,
    }


def _safe_load_store(path, store_name):
    if not os.path.isfile(path):
        return _empty_store(store_name), None
    try:
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
        if not isinstance(doc, dict) or not isinstance(doc.get("records"), list):
            raise ValueError("Invalid Phase 3 store structure")
        expected = doc.get("checksum")
        if expected and expected != _checksum(doc["records"]):
            raise ValueError("Phase 3 store checksum mismatch")
        return doc, None
    except Exception as exc:
        corrupt = "{0}.corrupt.{1}".format(path, datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ"))
        try:
            os.replace(path, corrupt)
        except OSError:
            pass
        return _empty_store(store_name), "Recovered corrupted Phase 3 store ({0}): {1}".format(store_name, exc)


def save_record(store_name, record, base_dir="trader", idempotency_key=None, provenance=None):
    """Persist a secret-sanitized Phase 3 record with idempotency and checksum."""
    path = _store_path(store_name, base_dir=base_dir)
    clean = p2_memory.sanitize_no_secrets(dict(record or {}))
    clean.setdefault("recorded_at", _utc_iso())
    if provenance:
        clean["provenance"] = p2_memory.sanitize_no_secrets(dict(provenance))
    if idempotency_key:
        clean["idempotency_key"] = str(idempotency_key)

    with bus.FileLock(path):
        doc, warning = _safe_load_store(path, store_name)
        records = doc["records"]
        if idempotency_key:
            for existing in records:
                if existing.get("idempotency_key") == str(idempotency_key):
                    return {"record": existing, "created": False, "warning": warning}
        records.append(clean)
        doc["records"] = records
        doc["updated_at"] = _utc_iso()
        doc["checksum"] = _checksum(records)
        _atomic_write_json(path, doc)
        return {"record": clean, "created": True, "warning": warning}


def load_records(store_name, base_dir="trader"):
    path = _store_path(store_name, base_dir=base_dir)
    with bus.FileLock(path):
        doc, warning = _safe_load_store(path, store_name)
    return {"store": store_name, "records": doc["records"], "warning": warning, "checksum": doc.get("checksum")}


def find_by_id(store_name, id_field, id_value, base_dir="trader"):
    loaded = load_records(store_name, base_dir=base_dir)
    matches = [r for r in loaded["records"] if str(r.get(id_field, "")) == str(id_value)]
    return matches


def record_lineage_link(stage, artifact_id, parent_ids=None, metadata=None, base_dir="trader"):
    """Record a Phase 3 research lineage edge."""
    path = _lineage_path(base_dir=base_dir)
    clean_meta = p2_memory.sanitize_no_secrets(dict(metadata or {}))
    parents = [str(p) for p in (parent_ids or []) if p]
    with bus.FileLock(path):
        if os.path.isfile(path):
            try:
                with open(path, "r", encoding="utf-8") as fh:
                    doc = json.load(fh)
            except Exception:
                doc = {"schema_version": SCHEMA_VERSION, "nodes": {}}
        else:
            doc = {"schema_version": SCHEMA_VERSION, "nodes": {}}
        nodes = doc.setdefault("nodes", {})
        node = nodes.get(artifact_id) or {
            "artifact_id": artifact_id,
            "stage": str(stage),
            "parent_ids": [],
            "children_ids": [],
            "created_at": _utc_iso(),
            "metadata": {},
        }
        for p in parents:
            if p not in node["parent_ids"]:
                node["parent_ids"].append(p)
            if p in nodes and artifact_id not in nodes[p].setdefault("children_ids", []):
                nodes[p]["children_ids"].append(artifact_id)
        node["metadata"].update(clean_meta)
        nodes[artifact_id] = node
        doc["updated_at"] = _utc_iso()
        _atomic_write_json(path, doc)
        return node


def trace_research_lineage(artifact_id, base_dir="trader"):
    path = _lineage_path(base_dir=base_dir)
    if not os.path.isfile(path):
        return {"found": False, "artifact_id": artifact_id, "chain": []}
    with bus.FileLock(path):
        with open(path, "r", encoding="utf-8") as fh:
            doc = json.load(fh)
    nodes = doc.get("nodes") or {}
    root = nodes.get(artifact_id)
    if not root:
        return {"found": False, "artifact_id": artifact_id, "chain": []}

    upstream, seen_up, q_up = [], set(), list(root.get("parent_ids") or [])
    while q_up:
        pid = q_up.pop(0)
        if pid in seen_up or pid not in nodes:
            continue
        seen_up.add(pid)
        upstream.append(nodes[pid])
        q_up.extend(nodes[pid].get("parent_ids") or [])
    upstream.reverse()

    downstream, seen_dn, q_dn = [], set(), list(root.get("children_ids") or [])
    while q_dn:
        cid = q_dn.pop(0)
        if cid in seen_dn or cid not in nodes:
            continue
        seen_dn.add(cid)
        downstream.append(nodes[cid])
        q_dn.extend(nodes[cid].get("children_ids") or [])

    return {
        "found": True,
        "artifact_id": artifact_id,
        "artifact": root,
        "chain": upstream + [root] + downstream,
    }
