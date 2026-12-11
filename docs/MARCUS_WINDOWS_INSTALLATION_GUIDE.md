# MARCUS WINDOWS INSTALLATION GUIDE

## 1. Prerequisites
- Windows 10 / Windows 11 with PowerShell (`powershell.exe` or PowerShell 7 `pwsh`).
- Python 3.8+ (`python.exe` in `PATH` or `.venv\Scripts\python.exe` inside the repository).
- No administrator privileges required.

---

## 2. Installation

Run from the repository root:
```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File agents\hermes\install_marcus.ps1
```

This installs:
- `%LOCALAPPDATA%\Programs\MARCUS\bin\marcus.cmd`
- Registers `%LOCALAPPDATA%\Programs\MARCUS\bin` in your Windows User `PATH` (idempotent; avoids duplicates).

---

## 3. Launching MARCUS

Open a **new** PowerShell or Windows Terminal window from any directory (e.g., `C:\Users\HP`):

```powershell
# Launch the interactive quantitative trading terminal
marcus

# Check version or help
marcus --version
marcus --help

# Direct subcommands from anywhere
marcus doctor
marcus market
marcus report
```

---

## 4. Upgrading & Uninstalling

- **Upgrade:** Pull repository updates or re-run `install_marcus.ps1` (overwrites only the MARCUS-managed `marcus.cmd`).
- **Uninstall:**
  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File agents\hermes\uninstall_marcus.ps1
  ```
  Removes only `marcus.cmd` (and empty launcher directories) and its User `PATH` entry. Never deletes the repository, `trader/`, configs, or research records.
