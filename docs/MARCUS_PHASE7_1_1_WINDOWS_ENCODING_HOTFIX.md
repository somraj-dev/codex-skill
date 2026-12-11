# MARCUS PHASE 7.1.1 — WINDOWS SUBPROCESS UTF-8 ENCODING HOTFIX

- **Date:** `2026-12-10`
- **Status:** **`RESOLVED & VERIFIED`**

---

## 1. Root Cause

On Windows (`cp1252` / `charmap` console locale), Python `subprocess.run(..., capture_output=True, text=True)` without an explicit encoding defaults to the system ANSI codepage (`charmap`). During `marcus` startup, `session.probe_system_health()` invokes `integrations._probe_cli()` (`agents/hermes/integrations.py:92`), which spawned external CLI probes in text mode without `encoding="utf-8", errors="replace"`. When subprocess output contained UTF-8 sequences with byte `0x90` (undefined in `cp1252`), Python's background `_readerthread` crashed with:

```text
UnicodeDecodeError: 'charmap' codec can't decode byte 0x90
```

---

## 2. Corrections Applied

1. **`agents/hermes/integrations.py` (`_probe_cli`, `submit_external_task`):** Configured `encoding="utf-8"`, `errors="replace"`, and `PYTHONIOENCODING="utf-8:replace"` when invoking `subprocess.run` (preserving mock `runner_fn` compatibility).
2. **`agents/hermes/bus.py` (`execute_task`):** Added `encoding="utf-8"`, `errors="replace"`, and `PYTHONIOENCODING="utf-8:replace"` to `subprocess.run`.
3. **`agents/hermes/cli/phase7_handlers.py` (`/diff`):** Added `encoding="utf-8"`, `errors="replace"` to `subprocess.run(["git", "status", "--short"], ...)`.
4. **`agents/hermes/marcus.py` (`main`):** Reconfigures `sys.stdout` and `sys.stderr` to `encoding="utf-8", errors="replace"` when supported.
5. **`agents/hermes/install_marcus.ps1`:** Sets `PYTHONIOENCODING=utf-8:replace` inside `marcus.cmd` (`setlocal`).

---

## 3. Verification Results

- **Live PowerShell `marcus` Startup (`C:\Users\HP`):** Exited `0` with zero `UnicodeDecodeError` or `_readerthread` exceptions; rendered ASCII banner, environment, `7/7 AVAILABLE` agents, and prompt cleanly.
- **`test_marcus_phase7_1_1_encoding.py`:** **3 passed**, 0 failed (`16.853s`, exit `0`).
- **`test_marcus_phase7_terminal.py`:** **3 passed**, 0 failed (`53.608s`, exit `0`).
- **`test_marcus_shell.py`:** **8 passed**, 0 failed (`46.870s`, exit `0`).
- **NSE Scanner Suite:** **32 passed**, 0 failed (`0.019s`, exit `0`).
- **Full Main Suite (`python -m unittest discover -s tests`):** **511 passed**, 0 failed (`0` errors, `0` skipped, exit `0`).
- **Combined Unique Total:** **543** (`511` main + `32` NSE) — **543 passed**, exit `0`.
