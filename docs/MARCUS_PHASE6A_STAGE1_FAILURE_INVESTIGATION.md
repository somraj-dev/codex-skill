# MARCUS PHASE 6A — STAGE 1 FAILURE INVESTIGATION

- **Failing Test:** `tests/test_repo.py::Repo::test_root_structure_is_codex_native` (`lines 93–98`)
- **Command:** `python -m unittest discover -s tests -p "test_repo.py" -v`
- **Exit Code:** `1` (`Ran 9 tests in 0.222s`, `FAILED (failures=1)`)

---

## 1. Exact Assertion & Offending Entry

`tests/test_repo.py` lines 93–98:
```python
root = sorted(d for d in os.listdir(ROOT) if d not in (".git", "trader", ".DS_Store"))
expected = sorted([".agents", ".codex", ".github", ".gitignore", "AGENTS.md",
                   "CODEX_ENVIRONMENT_AUDIT.md", "LICENSE", "README.md",
                   "agents", "alpha_mt5", "docs", "documentation", "tests"] + SKILLS)
self.assertEqual(root, expected)
```
The single offending root entry is `'MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT'`.

---

## 2. Provenance & Timeline Evidence

| Artifact / Event | Timestamp (Local) | Git Status |
|---|---|---|
| HEAD commit (`df5e3d5`) | Pre-existing | `feat(marcus): add Hermes bridge, autonomous orchestrator, stale-lock recovery, and shadow trial` |
| `MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` & all 8 `.md` files | `2026-12-10 20:44:51` | Untracked (`?? MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/`, `git ls-files` empty) |
| Stage 1 (`agents/hermes/cli/`) created | `2026-12-10 21:36:36` | Untracked (`?? agents/hermes/cli/`) |

---

## 3. Root-Cause Determination

- **Not introduced by Stage 1:** All Stage 1 code resides under `agents/hermes/cli/`, `tests/`, and `docs/`, none of which alter `os.listdir(ROOT)`.
- **Exposes an ordering inconsistency in Phase 5 acceptance evidence:** During the Phase 5 Independent Post-Remediation Acceptance Audit, the `487/487` main test run was executed *before* `MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` was created at `20:44:51` at the repository root, and `test_repo.py` was not re-run afterward.

---

## 4. Recommended Smallest Safe Resolution (Pending Approval)

Do not delete Phase 5 evidence or weaken `test_repo.py`. With explicit user approval, the cleanest non-destructive fix is:
- **Option A (Recommended):** Relocate `MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` to `docs/MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT/` (preserving all 8 files verbatim), which restores `test_root_structure_is_codex_native` to `PASS` without modifying `test_repo.py`.
- **Option B:** Add `"MARCUS_POST_REMEDIATION_ACCEPTANCE_AUDIT"` to the excluded root entries in `tests/test_repo.py:94`.
