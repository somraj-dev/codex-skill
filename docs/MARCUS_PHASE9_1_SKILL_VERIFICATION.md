# MARCUS Phase 9.1 — Skill Verification (34/34 EXECUTABLE)

- **Discovery:** `agents/hermes/skills/discovery.py::build_unified_skill_registry()` discovers all 16 built-in Python skills + 18 `.agents/skills/*/SKILL.md` skills = **34 skills**.
- **Resolution of `statistical-arbitrage`:** Implemented `_skill_statistical_arbitrage` in `agents/hermes/skills/builtins.py` using `trader-quant/quant.py::analyze_pairs` + `agents/hermes/market_data.py`.
- **Verification:** `test_marcus_phase9_1_skills.py` validates all **34/34** skills as `EXECUTABLE` and executes `statistical-arbitrage` end-to-end.
