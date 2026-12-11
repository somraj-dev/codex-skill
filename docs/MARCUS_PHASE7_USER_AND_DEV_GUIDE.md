# MARCUS PHASE 7 — USER, AGENT, SKILL, SAFETY & TROUBLESHOOTING GUIDE

---

## 1. Launching MARCUS Interactive Terminal

```powershell
# Launch interactive terminal directly (default when no subcommand is passed)
python agents/hermes/marcus.py

# Or explicitly with session resume
python agents/hermes/marcus.py shell --resume
```

Backward-compatible non-interactive commands remain unchanged:
```powershell
python agents/hermes/marcus.py report
python agents/hermes/marcus.py portfolio-risk --input data.json
```

---

## 2. Agent & Skill Architecture

- **Agents (`agents/hermes/registry.py` + `cli/agent_orchestrator.py`):** Real-time engine & `permissions.yaml` verification before selection. Use `/agents list`, `/agents info <id>`, `/ask <query>`, or `/plan <query>`.
- **Skills (`agents/hermes/skills/registry.py` + `skills/builtins.py`):** 16 built-in skills (`15` `EXECUTABLE` wired to Phase 1–5 engines, `1` `statistical-arbitrage` `UNAVAILABLE`). Untrusted third-party skills (`UNTRUSTED_THIRD_PARTY`) are blocked.

---

## 3. Permissions & Safety Invariants (`agents/hermes/permissions.yaml`)

- `live_trading: false`
- `autonomous_order_execution: false`
- `modify_risk_limits: false`
- `require_explicit_user_yes: true`
- `require_sha256_risk_pass: true`

Paper order cancellation (`/cancel <order_id> --yes`) requires explicit `--yes` confirmation; paper order submission requires `trader-risk/check.py` SHA-256 `PASS` and explicit `"yes"`. API credentials in `trader/config.json` are redacted by `/config`.

---

## 4. Troubleshooting

- **`DATA_UNAVAILABLE` on `/quote` or `/ask`:** MARCUS never invents prices. Pass `--offline <fixture.json>` or populate `trader/prices.json`.
- **`UNAVAILABLE` on `/liquidity` or `/alpha`:** Intentionally unimplemented in this release.
- **External CLI `UNAVAILABLE`:** Codex/Hermes are optional; all deterministic research & paper-trading workflows run locally without them.
