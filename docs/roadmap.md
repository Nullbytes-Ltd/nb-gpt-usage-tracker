# Implementation roadmap

| Version | Scope | Release gate |
|---|---|---|
| 0.1.0 | Push ingestion, OpenAI projection and cost conversion, mock provider, SQLite ledger, PostgreSQL dialect, dashboard and token alerts | Unit and API suites, UI build, browser smoke check, CI database and image checks |
| 0.2.0 | Version-pinned Codex App Server bridge, incremental organization billing sync, additional rate cards | Replay tests across reconnects and resets, reconcile a complete project day against a provider export |
| 0.3.0 | Migrations, indexed period rollups, pagination, retention controls, scoped writer credentials | Backfill parity and isolation tests on both databases |
| 0.4.0 | Optional spend alerts, delivery history, signed webhooks and permissioned workspace connectors | Deduplicated delivery and documented telemetry coverage per connector |

Personal ChatGPT automation remains conditional on a supported interface with explicit access and documented measurement semantics.
