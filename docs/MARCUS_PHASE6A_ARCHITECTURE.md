# MARCUS PHASE 6A — INTERACTIVE AI TRADING CLI ARCHITECTURE

---

## 1. Design Principles

1. **Zero Business-Logic Duplication:** The CLI layer only parses input, validates permissions, routes intents, and renders structured output. All quantitative math, risk checks, and paper accounting stay in `agents/hermes/` and the 18 `trader-*` engines.
2. **Immutable Safety Boundaries:** Every command, skill, agent, and natural-language route enforces `agents/hermes/permissions.yaml` (`live_trading: false`, `autonomous_order_execution: false`, `modify_risk_limits: false`, `require_explicit_user_yes: true`, `require_sha256_risk_pass: true`).
3. **Truthful Execution:** No hardcoded fake successes. Missing backends return explicit `NOT IMPLEMENTED`; missing external CLIs/MCPs return `UNAVAILABLE` / `NOT_CONFIGURED`; market data always reports provider, timestamp, timezone, freshness, and delayed/offline status.
4. **Cross-Platform & Standard-Library First:** Python 3.8+ standard library only, supporting Windows 11 PowerShell/CMD (ANSI via `ctypes`, fallback completion/history when `readline` is absent) and Linux terminals.
5. **Backward Compatibility:** `python agents/hermes/marcus.py <subcommand>` and `python agents/hermes/marcus.py shell` continue to work identically for all existing scripts and tests.

---

## 2. Package Layout (Under `agents/hermes/`)

```text
agents/hermes/
├── cli/
│   ├── __init__.py
│   ├── command_registry.py   # Canonical CommandSpec registry, aliases, nested subcommands, permission tags
│   ├── parser.py             # Slash-command, direct CLI, and quoted-argument parser (Windows-safe)
│   ├── completion.py         # Prefix/nested/argument/symbol/strategy/skill/agent completion & fuzzy suggestions
│   ├── interactive_shell.py  # Persistent REPL, history navigation, Ctrl+C handling, width-aware rendering
│   ├── session_manager.py    # Extends session.py with list, resume, export, compact, and cli_settings
│   ├── rendering.py          # Palette, +---+ tables, key-value panels, progress indicators, width wrapping
│   ├── help_system.py        # Context-aware /help and /commands documentation generator
│   └── query_router.py       # Extends nl_router.py with Phase 4/6A intent classification & safety gate
├── skills/
│   ├── __init__.py
│   ├── registry.py           # Native MARCUS SkillSpec registry (trust/permissions, list/search/info/run)
│   └── builtins.py           # 16 built-in trading skills wired to existing Phase 1-5 engines
└── marcus.py                 # Thin entry point preserving existing argparse & delegating to cli/
```

---

## 3. Clean Separation of Concerns

```text
User Input (Direct CLI or Interactive REPL)
  -> 1. cli/parser.py          (tokenizes slash cmds, direct cmds, or NL text)
  -> 2. cli/command_registry.py (resolves CommandSpec, aliases, nested subcommands)
  -> 3. Permission Validator   (checks permissions.yaml + mode RESEARCH/PAPER)
  -> 4. cli/query_router.py    (for NL input: classifies intent & enforces safety)
  -> 5. Handler / Skill / Agent (dispatches to runtime.py, phase3_loop.py, phase4_cli.py, paper_sim.py, trader-*)
  -> 6. cli/rendering.py       (renders ASCII tables, ANSI status, or --json)
```

---

## 4. Staged Implementation Plan

- **Stage 1:** `cli/rendering.py`, `cli/command_registry.py`, `cli/parser.py`, `cli/help_system.py`, `cli/completion.py` + unit tests.
- **Stage 2:** `skills/registry.py`, `skills/builtins.py` (16 skills) + unified `/agents` & `/skills` handlers + unit tests.
- **Stage 3:** `cli/session_manager.py`, `cli/query_router.py`, `cli/interactive_shell.py`, and wiring all Core, Market, Research, Paper-Ledger, Integrations, and DevOps commands + E2E & regression tests.
- **Stage 4:** Documentation deliverables (`MARCUS_PHASE6A_*.md`), terminal demonstrations, and full 519+ test regression verification.
