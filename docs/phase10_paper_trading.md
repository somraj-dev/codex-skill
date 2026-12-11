# MARCUS Phase 10 — Paper Trading

`research_pipeline.py` + `paper_sim.py` enforce `PROPOSED -> AWAITING_APPROVAL -> APPROVED -> RISK_CHECK -> SUBMITTED -> FILLED` with `order_id`, `client_order_id`, duplicate protection (`DUPLICATE_BLOCKED`), `explicit_yes=True` requirement, and SHA-256 `risk.json` `PASS` verification. Live trading remains disabled (`live_trading: false`).
