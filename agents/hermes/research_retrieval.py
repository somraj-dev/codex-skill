#!/usr/bin/env python3
"""Structured & Relevance-Ranked Retrieval for MARCUS Phase 9.2 Research Memory.

Python 3.8+ standard-library only.
"""

from datetime import datetime, timezone

from research_index import tokenize
from research_models import is_record_expired, parse_iso

UTC = timezone.utc


def retrieve_records(
    index,
    query=None,
    symbol=None,
    strategy=None,
    sector=None,
    event=None,
    record_type=None,
    status=None,
    epistemic_label=None,
    include_expired=False,
    limit=10,
):
    """Retrieve and rank research records by filters and semantic/keyword relevance."""
    now_dt = datetime.now(UTC)
    candidate_ids = set(index.by_id.keys())

    if symbol:
        candidate_ids &= index.by_symbol.get(str(symbol).strip().upper(), set())
    if strategy:
        candidate_ids &= index.by_strategy.get(str(strategy).strip().lower(), set())
    if sector:
        candidate_ids &= index.by_sector.get(str(sector).strip().lower(), set())
    if event:
        candidate_ids &= index.by_event.get(str(event).strip().lower(), set())

    q_tokens = set(tokenize(query)) if query else set()
    scored = []

    for rid in candidate_ids:
        rec = index.by_id[rid]
        if not include_expired and is_record_expired(rec, now_dt=now_dt):
            continue
        if record_type and rec.get("record_type") != record_type:
            continue
        if status and rec.get("status") != status:
            continue
        if epistemic_label and rec.get("epistemic_label") != epistemic_label:
            continue

        score = 0.0
        if q_tokens:
            r_tokens = index.tokens_by_id.get(rid, set())
            overlap = q_tokens & r_tokens
            if not overlap:
                continue
            score += len(overlap) / float(len(q_tokens))
            # Boost exact symbol/objective matches
            obj_tokens = set(tokenize(rec.get("objective", "")))
            score += 0.5 * (len(q_tokens & obj_tokens) / float(len(q_tokens)))
            sym_set = set(s.lower() for s in (rec.get("symbols") or []))
            if q_tokens & sym_set:
                score += 0.75
        else:
            score = 1.0

        dt = parse_iso(rec.get("updated_at"))
        ts_val = dt.timestamp() if dt else 0.0
        scored.append((score, ts_val, rec))

    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return [
        {
            "score": round(item[0], 4),
            "record": item[2],
        }
        for item in scored[:max(1, int(limit))]
    ]
