# MARCUS Phase 9.2 — Research Memory Report

## Implementation
- `agents/hermes/research_models.py`: Versioned records (`RM-*`) with `epistemic_label` (`VERIFIED`, `MODEL-GENERATED`, `HYPOTHESIS`, `UNVERIFIED`, `INSUFFICIENT DATA`, `PROVIDER UNAVAILABLE`), `record_type`, `status`, `provenance`, `expires_at`, and immutable `history` snapshots.
- `agents/hermes/research_index.py`: Inverted index by symbol, strategy, sector, event, and keyword tokens + Jaccard/symbol overlap detection (`find_overlaps`).
- `agents/hermes/research_retrieval.py`: Relevance-ranked retrieval with expiration filtering.
- `agents/hermes/research_memory.py`: `ResearchMemoryStore` using `bus.FileLock`, atomic temp-file writes, SHA-256 checksums, and `memory.sanitize_no_secrets`.

## Verified Capabilities
- Survives application restarts (`trader/state/research_memory_v2.json`).
- Updates increment `version` and append prior state to `history` without silent overwrites.
- Wired to `HermesSupervisor.get_research_memory()` and `/memory` CLI commands.
