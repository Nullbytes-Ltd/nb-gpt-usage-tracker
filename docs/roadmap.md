# Implementation roadmap

| Version | Scope | Release gate |
|---|---|---|
| 0.1.0 | Push ingestion, OpenAI projection and cost conversion, mock provider, SQLite ledger, PostgreSQL dialect, dashboard and token alerts | Unit and API suites, UI build, browser smoke check, CI database and image checks |
| 0.2.0 | Local Codex log reader, Token Cat, hourly organization billing sync and Astra pricing | Replay tests across reconnects and resets, reconcile a complete project day against a provider export |
| 0.3.0 | Read-only Codex App Server snapshots, multiple local and WSL sources, client attribution and signed update manifests | No duplicate events, isolated account totals and signature tampering tests |
| 0.3.1 | Local midnight rollover, personal widget and optional encrypted session sharing | Verify isolated device totals, deduplication and all desktop packages |
| 0.4.0 | Allowance history and countdowns, session timing, context and compactions, review and subagent breakdowns, coverage, checkpoints and incremental refresh | Replay and restart parity, dashboard tests and Windows, Apple silicon and Intel package checks |
| 0.4.x | Migrations, indexed period rollups, pagination, retention controls and scoped writer credentials | Backfill parity and isolation tests on both databases |
| 0.5.0 | Data quality, reset handling, optional backfill, account tags, reporting timezone, first-run sharing options, encrypted relay and conflict detection | Two-client pairing, replay, revocation, offline recovery, AWS template validation and native builds |
| 0.5.1 | On-demand refresh, progress and last success, estimate coverage, sync health and optional AWS alerts | Test local scans, widget and tray actions, incomplete refreshes, queue health and generated AWS template on CI with all three desktop packages |
| 0.6.0 | Optional spend alerts, delivery history, signed webhooks and permissioned workspace connectors | Deduplicated delivery and documented telemetry coverage per connector |

Personal ChatGPT automation remains conditional on a supported interface with explicit access and documented measurement semantics.
