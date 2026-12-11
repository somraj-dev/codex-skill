#!/usr/bin/env python3
"""Persistent Research Memory Subsystem for MARCUS Phase 9.2.

Python 3.8+ standard-library only.
Uses FileLock, atomic writes, secret sanitization, checksums, non-destructive
version history, overlap detection, and configurable retention.
"""

import hashlib
import json
import os
import sys
import tempfile
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import bus  # noqa: E402
import memory as p2_memory  # noqa: E402
from research_index import ResearchIndex  # noqa: E402
from research_models import (  # noqa: E402
    build_research_record,
    compute_content_hash,
    is_record_expired,
    normalize_epistemic_label,
    utc_iso,
)
from research_retrieval import retrieve_records  # noqa: E402

UTC = timezone.utc
SCHEMA_VERSION = "9.2.0"


def _checksum(records):
    raw = json.dumps(records, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def _atomic_write_json(path, payload):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(prefix=".rm_tmp_", suffix=".json", dir=parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
    finally:
        if os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


class ResearchMemoryStore(object):
    """Durable, versioned research memory store backed by JSON + FileLock."""

    def __init__(self, base_dir="trader", retention_days=90):
        self.base_dir = base_dir
        self.retention_days = int(retention_days)
        self.path = os.path.join(base_dir, "state", "research_memory_v2.json")

    def _empty_doc(self):
        recs = []
        return {
            "schema_version": SCHEMA_VERSION,
            "contract": "marcus_phase9_2_research_memory",
            "updated_at": utc_iso(),
            "checksum": _checksum(recs),
            "records": recs,
        }

    def _load_unlocked(self):
        if not os.path.isfile(self.path):
            return self._empty_doc()
        try:
            with open(self.path, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict) and isinstance(doc.get("records"), list):
                return doc
        except Exception:
            pass
        return self._empty_doc()

    def _save_unlocked(self, doc):
        doc["updated_at"] = utc_iso()
        doc["checksum"] = _checksum(doc["records"])
        _atomic_write_json(self.path, doc)

    def create_record(
        self,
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
        retention_days=None,
        record_id=None,
    ):
        clean_prov = p2_memory.sanitize_no_secrets(dict(provenance or {}))
        clean_findings = p2_memory.sanitize_no_secrets(findings) if findings is not None else {}
        rec = build_research_record(
            objective=objective,
            record_type=record_type,
            status=status,
            epistemic_label=epistemic_label,
            symbols=symbols,
            strategies=strategies,
            sectors=sectors,
            events=events,
            agents=agents,
            data_sources=data_sources,
            market_data_refs=market_data_refs,
            strategy_run_refs=strategy_run_refs,
            summary=summary,
            findings=clean_findings,
            contradictions=contradictions,
            limitations=limitations,
            provenance=clean_prov,
            retention_days=self.retention_days if retention_days is None else retention_days,
            record_id=record_id,
        )
        rec = p2_memory.sanitize_no_secrets(rec)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            idx = ResearchIndex(doc["records"])
            overlaps = idx.find_overlaps(rec["objective"], symbols=rec["symbols"], strategies=rec["strategies"], threshold=0.75)
            doc["records"].append(rec)
            self._save_unlocked(doc)
        return {"record": rec, "overlaps": overlaps}

    def update_record(self, record_id, updates, provenance):
        """Update a record while preserving its full prior version in history."""
        clean_prov = p2_memory.sanitize_no_secrets(dict(provenance or {}))
        if not clean_prov.get("source"):
            raise ValueError("provenance.source is required when updating research memory")
        clean_updates = p2_memory.sanitize_no_secrets(dict(updates or {}))
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            target = None
            for rec in doc["records"]:
                if rec.get("record_id") == record_id:
                    target = rec
                    break
            if target is None:
                raise KeyError("Research record not found: {0}".format(record_id))

            snapshot = {
                "version": target["version"],
                "updated_at": target["updated_at"],
                "status": target["status"],
                "epistemic_label": target["epistemic_label"],
                "summary": target["summary"],
                "findings": target["findings"],
                "contradictions": target.get("contradictions", []),
                "limitations": target.get("limitations", []),
                "provenance": target.get("provenance", {}),
                "content_hash": target.get("content_hash"),
            }
            target.setdefault("history", []).append(snapshot)

            for k in ("status", "summary", "findings", "contradictions", "limitations", "symbols", "strategies", "sectors", "events", "agents", "data_sources", "market_data_refs", "strategy_run_refs"):
                if k in clean_updates:
                    target[k] = clean_updates[k]
            if "epistemic_label" in clean_updates:
                target["epistemic_label"] = normalize_epistemic_label(clean_updates["epistemic_label"])

            target["version"] = int(target.get("version", 1)) + 1
            target["updated_at"] = utc_iso()
            target["provenance"] = clean_prov
            target["content_hash"] = compute_content_hash({
                "objective": target["objective"],
                "status": target["status"],
                "epistemic_label": target["epistemic_label"],
                "summary": target["summary"],
                "findings": target["findings"],
                "provenance": target["provenance"],
            })
            self._save_unlocked(doc)
            return target

    def get_record(self, record_id):
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        for rec in doc["records"]:
            if rec.get("record_id") == record_id:
                return rec
        return None

    def find_overlapping(self, objective, symbols=None, strategies=None, threshold=0.6):
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        idx = ResearchIndex(doc["records"])
        return idx.find_overlaps(objective, symbols=symbols, strategies=strategies, threshold=threshold)

    def search(self, query=None, symbol=None, strategy=None, sector=None, event=None, record_type=None, status=None, epistemic_label=None, since=None, until=None, include_expired=False, limit=10):
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        idx = ResearchIndex(doc["records"])
        hits = retrieve_records(
            idx,
            query=query,
            symbol=symbol,
            strategy=strategy,
            sector=sector,
            event=event,
            record_type=record_type,
            status=status,
            epistemic_label=epistemic_label,
            include_expired=include_expired,
            limit=max(100, int(limit)),
        )
        if since or until:
            filtered = []
            for h in hits:
                ts = str(h["record"].get("updated_at") or "")
                if since and ts < str(since):
                    continue
                if until and ts > str(until):
                    continue
                filtered.append(h)
            hits = filtered
        return hits[:max(1, int(limit))]

    def recent(self, limit=10, include_expired=False):
        return self.search(limit=limit, include_expired=include_expired)

    def purge_expired(self):
        now_dt = datetime.now(UTC)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
            before = len(doc["records"])
            kept = [r for r in doc["records"] if not is_record_expired(r, now_dt=now_dt)]
            removed = before - len(kept)
            if removed > 0:
                doc["records"] = kept
                self._save_unlocked(doc)
        return {"removed": removed, "remaining": len(kept)}

    def stats(self):
        now_dt = datetime.now(UTC)
        with bus.FileLock(self.path):
            doc = self._load_unlocked()
        recs = doc["records"]
        by_status = {}
        by_label = {}
        by_type = {}
        expired = 0
        for r in recs:
            st = r.get("status", "UNKNOWN")
            by_status[st] = by_status.get(st, 0) + 1
            lb = r.get("epistemic_label", "UNVERIFIED")
            by_label[lb] = by_label.get(lb, 0) + 1
            rt = r.get("record_type", "investigation")
            by_type[rt] = by_type.get(rt, 0) + 1
            if is_record_expired(r, now_dt=now_dt):
                expired += 1
        return {
            "total_records": len(recs),
            "expired_records": expired,
            "by_status": by_status,
            "by_epistemic_label": by_label,
            "by_type": by_type,
            "updated_at": doc.get("updated_at"),
            "store_path": self.path,
        }
