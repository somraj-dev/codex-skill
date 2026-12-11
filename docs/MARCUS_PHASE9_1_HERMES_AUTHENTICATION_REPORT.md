# MARCUS Phase 9.1 — Hermes Authentication Report

- **Hermes Version:** `Hermes Agent v1.0.0 (2026.9.24)` at `C:\Users\HP\AppData\Local\hermes\bin\hermes.exe`.
- **Auth Inspection:** `C:\Users\HP\AppData\Local\hermes\.env` has no `OPENROUTER_API_KEY`, `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or `NOUS_API_KEY`. `auth.json` contains only an anonymous `nous` free-tier token (`account_tier: "anonymous"`), which triggers an interactive browser challenge (`https://portal.nousresearch.com/challenge?...`).
- **Safety Fix:** `integrations._check_hermes_auth()` now excludes anonymous `nous` free-tier tokens so MARCUS never claims Hermes is LLM-authenticated and never triggers browser challenges during health checks.
- **Exact User Setup to Enable Direct Hermes Inference:**
  1. Run `C:\Users\HP\AppData\Local\hermes\bin\hermes.exe setup` (or `hermes auth upgrade` / `hermes auth add openai-codex --type oauth`), OR
  2. Set `OPENROUTER_API_KEY` or `OPENAI_API_KEY` in `C:\Users\HP\AppData\Local\hermes\.env`.
