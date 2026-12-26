# Implementation roadmap

| Version | Scope | Release gate |
|---|---|---|
| 0.1.0 | Push ingestion, OpenAI projection and cost conversion, mock provider, SQLite ledger, PostgreSQL dialect, dashboard and token alerts | Unit and API suites, UI build, browser smoke check, CI database and image checks |
| 0.2.0 | Local Codex log reader, Token Cat, hourly organization billing sync and Astra pricing | Replay tests across reconnects and resets, reconcile a complete project day against a provider export |
| 0.3.0 | Version-pinned Codex App Server bridge, migrations, indexed period rollups, pagination, retention controls, scoped writer credentials | Backfill parity and isolation tests on both databases |
| 0.4.0 | Optional spend alerts, delivery history, signed webhooks and permissioned workspace connectors | Deduplicated delivery and documented telemetry coverage per connector |

Personal ChatGPT automation remains conditional on a supported interface with explicit access and documented measurement semantics.
