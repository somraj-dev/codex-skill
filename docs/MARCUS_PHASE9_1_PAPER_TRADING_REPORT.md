# MARCUS Phase 9.1 — Paper Trading Report

- **Commands:** `/paper buy <SYM> <QTY> [PRICE] [--client-order-id=ID] --yes`, `/paper sell <SYM> <QTY> [PRICE] [--client-order-id=ID] --yes`, `/positions`, `/fills`, `/ledger`, `/reconcile`.
- **Safety & Integrity:** Requires explicit `--yes`, enforces `permissions.yaml`, rejects duplicate `client_order_id`, prices via `ProviderRegistry` (with provenance) or explicit simulation price, updates cash/positions/realized P&L atomically in `paper_sim_portfolio.json` and `paper_sim_ledger.json`.
- **Verified:** `test_marcus_phase9_1_paper_trading.py` and `test_phase9_e2e.py`.
