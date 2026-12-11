# MARCUS WINDOWS LAUNCHER ARCHITECTURE

```text
Fresh PowerShell (any CWD, e.g. C:\Users\HP)
  -> User PATH resolves: %LOCALAPPDATA%\Programs\MARCUS\bin\marcus.cmd
  -> marcus.cmd (rem MARCUS_LAUNCHER_MANAGED):
       1. Verifies quoted MARCUS_PYTHON exists (else exits 1 with stderr error)
       2. Verifies quoted MARCUS_ENTRY (<REPO>\agents\hermes\marcus.py) exists (else exits 1)
       3. Invokes "%MARCUS_PYTHON%" "%MARCUS_ENTRY%" %*
       4. Propagates exact %ERRORLEVEL%
  -> marcus.py:
       - Anchors default --base-dir to <REPO>\trader so state/config resolve from any CWD
       - Zero args -> enters interactive_shell (MARCUS ASCII header + marcus > REPL)
       - Subcommands (--version, --help, doctor, market, report, ...) -> direct execution
```
