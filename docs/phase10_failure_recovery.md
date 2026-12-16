# MARCUS Phase 10 — Stage 6 Failure Injection & Recovery Reliability

**Modules:** `agents/hermes/verification_readiness.py` (`run_resilience_diagnostics`), `agents/hermes/market_monitor.py` (`recover`)  
**CLI:** `marcus resilience --report`  
**Slash Command:** `/resilience [--report]`

## 1. Persistence & Recovery Guarantees

- **Atomic Writes**: `MarketMonitor` and `verification_readiness.py` write JSON to a PID-scoped `.tmp` file, call `flush()` + `os.fsync()`, and atomically swap via `os.replace()`.
- **Corrupt JSON Handling**: `observability.py` and `verification_readiness.py` catch JSON decode errors and surface `FAIL` / `DEGRADED` without crashing or deleting historical records.
- **Immutable Reports**: Verification and readiness reports are written with unique timestamp+UUID filenames under `trader/state/verification_reports/` and `trader/state/readiness_reports/`, preserving full audit history.
- **Monitor Restart Recovery**: `MarketMonitor.recover()` detects interrupted `running=True` state with no live thread, resets `running=False`, and appends `RECOVERED_FROM_INTERRUPTION` to `monitor_history.json`.

## 2. Deterministic Resilience Diagnostics

`run_resilience_diagnostics()` verifies:
1. `invalid_ohlcv_rejection`: `validate_ohlcv_dataset()` rejects negative prices / inverted high-low bars (`INVALID`/`DEGRADED`).
2. `tampered_checkpoint_rejection`: `validate_checkpoint()` rejects a checkpoint with a modified SHA-256 hash.
3. `corrupt_json_detection`: `_read_json_safe()` detects and reports malformed JSON in an isolated temporary directory without crashing.
