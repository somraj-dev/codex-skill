#!/usr/bin/env python3
"""In-Memory & Serializable Index for MARCUS Phase 9.2 Research Memory.

Python 3.8+ standard-library only. No external vector DB required.
Supports fast lookup by symbol, strategy, sector, event, agent, and
keyword tokens, plus overlap/duplicate detection.
"""

import re

_STOPWORDS = frozenset([
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "in", "is", "it", "of", "on", "or", "that", "the", "to", "was", "with",
])


def tokenize(text):
    """Extract normalized alphanumeric/ticker tokens from text."""
    raw = re.findall(r"[a-zA-Z0-9_.\-]+", str(text or "").lower())
    out = []
    for tok in raw:
        tok = tok.strip("._-")
        if len(tok) >= 2 and tok not in _STOPWORDS:
            out.append(tok)
    return out


def record_tokens(record):
    """Collect searchable tokens for a research record."""
    parts = [
        record.get("objective", ""),
        record.get("summary", ""),
        " ".join(record.get("symbols") or []),
        " ".join(record.get("strategies") or []),
        " ".join(record.get("sectors") or []),
        " ".join(record.get("events") or []),
        " ".join(record.get("agents") or []),
    ]
    findings = record.get("findings")
    if isinstance(findings, dict):
        parts.append(" ".join("{0} {1}".format(k, v) for k, v in findings.items()))
    elif isinstance(findings, list):
        parts.append(" ".join(str(x) for x in findings))
    return set(tokenize(" ".join(parts)))


class ResearchIndex(object):
    """Inverted index over research memory records."""

    def __init__(self, records=None):
        self.by_id = {}
        self.by_symbol = {}
        self.by_strategy = {}
        self.by_sector = {}
        self.by_event = {}
        self.by_token = {}
        self.tokens_by_id = {}
        for rec in (records or []):
            self.add(rec)

    def add(self, record):
        rid = record.get("record_id")
        if not rid:
            return
        self.by_id[rid] = record
        for sym in (record.get("symbols") or []):
            self.by_symbol.setdefault(sym.upper(), set()).add(rid)
        for st in (record.get("strategies") or []):
            self.by_strategy.setdefault(st.lower(), set()).add(rid)
        for sec in (record.get("sectors") or []):
            self.by_sector.setdefault(sec.lower(), set()).add(rid)
        for ev in (record.get("events") or []):
            self.by_event.setdefault(ev.lower(), set()).add(rid)
        toks = record_tokens(record)
        self.tokens_by_id[rid] = toks
        for tok in toks:
            self.by_token.setdefault(tok, set()).add(rid)

    def rebuild(self, records):
        self.__init__(records=records)

    def find_overlaps(self, objective, symbols=None, strategies=None, threshold=0.6):
        """Detect duplicate or substantially overlapping research records."""
        q_tokens = set(tokenize(objective))
        q_syms = set(s.strip().upper() for s in (symbols or []) if s.strip())
        q_strats = set(s.strip().lower() for s in (strategies or []) if s.strip())
        if not q_tokens and not q_syms:
            return []
        matches = []
        for rid, rec in self.by_id.items():
            obj_tokens = set(tokenize(rec.get("objective", "")))
            union = q_tokens | obj_tokens
            jaccard = (len(q_tokens & obj_tokens) / float(len(union))) if union else 0.0
            r_syms = set(s.upper() for s in (rec.get("symbols") or []))
            sym_overlap = (len(q_syms & r_syms) / float(len(q_syms | r_syms))) if (q_syms or r_syms) else 0.0
            r_strats = set(s.lower() for s in (rec.get("strategies") or []))
            strat_overlap = (len(q_strats & r_strats) / float(len(q_strats | r_strats))) if (q_strats or r_strats) else 0.0
            score = 0.70 * jaccard + 0.20 * sym_overlap + 0.10 * strat_overlap
            if score >= float(threshold):
                matches.append({
                    "record_id": rid,
                    "objective": rec.get("objective"),
                    "status": rec.get("status"),
                    "similarity": round(score, 4),
                    "updated_at": rec.get("updated_at"),
                })
        matches.sort(key=lambda m: m["similarity"], reverse=True)
        return matches
