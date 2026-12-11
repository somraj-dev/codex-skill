# MARCUS PHASE 7 — COMMAND REFERENCE

All commands are registered in `agents/hermes/cli/command_registry.py` (authoritative single source of truth).

| Family | Available Commands | External / Unavailable |
|---|---|---|
| **Core** | `/help`, `/commands`, `/status`, `/version`, `/doctor`, `/config`, `/settings`, `/theme`, `/permissions`, `/approvals`, `/exit` (`/quit`) | — |
| **AI & Sessions** | `/ask`, `/plan`, `/research`, `/compare`, `/summarize`, `/compact`, `/clear`, `/new`, `/resume`, `/sessions`, `/export` | `/think` (`EXTERNAL`), `/explain`, `/analyze`, `/review`, `/critic` (delegated via `/ask` or engine CLIs) |
| **Market Intelligence** | `/market`, `/quote`, `/chart`, `/watchlist`, `/regime`, `/sector` | `/liquidity` (`UNAVAILABLE`), `/scanner`, `/news`, `/events`, `/volatility`, `/correlation`, `/breadth` (via `/ask` or `trader-*` CLIs) |
| **Quantitative Research** | `/strategies`, `/strategy`, `/backtest`, `/walkforward`, `/bootstrap`, `/portfolio`, `/risk`, `/drawdown`, `/optimizer` | `/alpha` (`UNAVAILABLE`), `/montecarlo`, `/allocation`, `/attribution`, `/factor` (via `/ask` or `trader-*` / `phase4_cli.py`) |
| **Paper Trading** | `/paper`, `/orders`, `/positions`, `/fills`, `/ledger`, `/journal`, `/cancel <id> --yes`, `/pnl`, `/exposure`, `/reconcile` | Live trading disabled (`live_trading: false`) |
| **Extensibility** | `/skills [list\|search\|info\|run]`, `/agents [list\|status\|capabilities\|info\|run\|activity]`, `/tools`, `/hooks` | `/mcp`, `/plugins`, `/extensions`, `/models`, `/model` (`EXTERNAL` / `NONE_CONFIGURED` offline) |
| **Developer Operations** | `/logs`, `/debug`, `/audit`, `/cost`, `/diff`, `/init` | `/test` (run via `python -m unittest`) |
