# MARCUS PHASE 6A — STAGE 1 COMPATIBILITY REPORT

---

## 1. Backward Compatibility

- `agents/hermes/marcus.py`, `paper_sim.py`, `runtime.py`, `phase3_loop.py`, `phase4_cli.py`, and all 18 root-level `trader-*` engines were **not modified** in Stage 1.
- Existing `python agents/hermes/marcus.py <subcommand>` and `shell` invocations remain 100% intact.
- Existing test suites (`test_marcus_shell.py`, `test_marcus_phase4_cli.py`, `test_marcus_phase2_runtime.py`, `test_marcus_phase3.py`, `test_marcus_paper_sim.py`, `test_marcus_remediation.py`) remain unmodified and passing.

## 2. Platform & Runtime Compatibility

- **Python 3.8+ Standard Library Only:** No third-party packages (`prompt_toolkit`, `rich`, `pyyaml`, etc.) added to `agents/hermes/cli/`.
- **Windows 11 Compatibility:**
  - `cli/rendering.py::enable_windows_ansi()` enables `ENABLE_VIRTUAL_TERMINAL_PROCESSING` via `ctypes.windll.kernel32` when `os.name == "nt"`.
  - `cli/parser.py::tokenize_line()` preserves unquoted Windows backslashes (`C:\Users\HP\data.json`) while stripping matching outer quotes on quoted arguments (`"Asia/Kolkata"`).
- **Hermes Independence:** Verified in an isolated Python subprocess that `cli.*` modules load with zero dependency on `hermes_bridge` or external `hermes` executables.
