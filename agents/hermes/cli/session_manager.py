#!/usr/bin/env python3
"""Session & Conversation Context Manager for Marcus Phase 6A Stage 3.

Python 3.8+ standard-library only. Extends session.py with conversation
entity memory (last_symbols, last_strategy, last_intent), explicit context
reset, list_sessions, summarize_session, compact_session, and export_session.
"""

import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
HERMES_DIR = os.path.dirname(HERE)
if HERMES_DIR not in sys.path:
    sys.path.insert(0, HERMES_DIR)

import session as session_mod  # noqa: E402


def get_context(sess):
    """Return or initialize conversational context on session dict."""
    ctx = sess.get("context")
    if not isinstance(ctx, dict):
        ctx = {"last_symbols": [], "last_strategy": None, "last_intent": None, "turns": 0}
        sess["context"] = ctx
    return ctx


def update_context(sess, classification, base_dir="trader"):
    """Update session entity memory after a classified turn (never authorizes orders)."""
    ctx = get_context(sess)
    entities = (classification or {}).get("entities") or {}
    syms = list(entities.get("symbols") or [])
    if syms:
        ctx["last_symbols"] = syms
    if entities.get("strategy"):
        ctx["last_strategy"] = entities["strategy"]
    if classification and classification.get("intent"):
        ctx["last_intent"] = classification["intent"]
    ctx["turns"] = int(ctx.get("turns", 0)) + 1
    session_mod.save_session(sess, base_dir=base_dir)
    return ctx


def reset_context(sess, base_dir="trader"):
    """Explicitly clear conversational entity memory."""
    sess["context"] = {"last_symbols": [], "last_strategy": None, "last_intent": None, "turns": 0}
    session_mod.save_session(sess, base_dir=base_dir)
    return sess["context"]


def list_sessions(base_dir="trader"):
    """List persisted session metadata sorted by last_active_at descending."""
    sdir = session_mod.sessions_dir(base_dir)
    if not os.path.isdir(sdir):
        return []
    out = []
    for fname in sorted(os.listdir(sdir)):
        if not fname.endswith(".json") or fname == "latest.json":
            continue
        fpath = os.path.join(sdir, fname)
        try:
            with open(fpath, "r", encoding="utf-8") as fh:
                doc = json.load(fh)
            if isinstance(doc, dict) and "session_id" in doc:
                out.append({
                    "session_id": doc["session_id"],
                    "status": doc.get("status", "unknown"),
                    "mode": doc.get("mode", "RESEARCH"),
                    "last_active_at": doc.get("last_active_at", ""),
                    "history_count": len(doc.get("history") or []),
                })
        except Exception:
            continue
    return sorted(out, key=lambda x: x.get("last_active_at", ""), reverse=True)


def summarize_session(sess):
    """Build a concise summary of the active session."""
    hist = sess.get("history") or []
    objs = sess.get("objectives") or []
    ctx = get_context(sess)
    return {
        "session_id": sess.get("session_id"),
        "mode": sess.get("mode"),
        "status": sess.get("status"),
        "history_count": len(hist),
        "objectives_count": len(objs),
        "last_symbols": list(ctx.get("last_symbols") or []),
        "last_strategy": ctx.get("last_strategy"),
        "last_intent": ctx.get("last_intent"),
        "recent_inputs": [h.get("input") for h in hist[-5:]],
    }


def compact_session(sess, keep_last=10, base_dir="trader"):
    """Compact session history, preserving summary and most recent turns."""
    hist = list(sess.get("history") or [])
    removed = max(0, len(hist) - int(keep_last))
    if removed > 0:
        sess["compacted_count"] = int(sess.get("compacted_count", 0)) + removed
        sess["history"] = hist[-int(keep_last):]
        session_mod.save_session(sess, base_dir=base_dir)
    return {"kept": len(sess.get("history") or []), "compacted_removed": removed}


def export_session(sess, fmt="json"):
    """Export session transcript as JSON or Markdown string."""
    fmt_l = str(fmt or "json").lower()
    if fmt_l == "markdown" or fmt_l == "md":
        lines = [
            "# MARCUS Session Export: {0}".format(sess.get("session_id")),
            "- Mode: {0} | Status: {1}".format(sess.get("mode"), sess.get("status")),
            "",
            "## History",
        ]
        for idx, h in enumerate(sess.get("history") or [], 1):
            lines.append("{0}. `{1}` ({2} -> {3})".format(idx, h.get("input"), h.get("route_type"), h.get("status")))
        return "\n".join(lines)
    return json.dumps(sess, indent=2)
