# Implementation roadmap

| Version | Scope | Release gate |
|---|---|---|
| 0.1.0 | Push ingestion, OpenAI projection and cost conversion, mock provider, SQLite ledger, PostgreSQL dialect, dashboard and token alerts | Unit and API suites, UI build, browser smoke check, CI database and image checks |
| 0.2.0 | Local Codex log reader, Token Cat, hourly organization billing sync and Astra pricing | Replay tests across reconnects and resets, reconcile a complete project day against a provider export |
| 0.3.0 | Read-only Codex App Server snapshots, multiple local and WSL sources, client attribution and signed update manifests | No duplicate events, isolated account totals and signature tampering tests |
| 0.3.1 | Local midnight rollover, personal widget and optional encrypted session sharing | Verify isolated device totals, deduplication and all desktop packages |
| 0.4.0 | Allowance history and countdowns, session timing, context and compactions, review and subagent breakdowns, coverage, checkpoints and incremental refresh | Replay and restart parity, dashboard tests and Windows, Apple silicon and Intel package checks |
| 0.5.0 | Data quality, reset handling, optional backfill, account tags, reporting timezone, first-run sharing options, encrypted relay and conflict detection | Two-client pairing, replay, revocation, offline recovery, AWS template validation and native builds |
| 0.5.1 | On-demand refresh, progress and last success, estimate coverage, sync health and optional AWS alerts | Test local scans, widget and tray actions, incomplete refreshes, queue health and generated AWS template on CI with all three desktop packages |
| 0.6.0 | Allowance forecasts, cycle grouping, conversation analysis, spend and pace alerts, backup and restore, faster views with optional archiving, device diagnostics | Test calendar boundaries, sparse data, alerts, snapshot recovery, simulated sharing and all three desktop packages |
| 0.7.0 | Adjustable budgets, automatic monthly AWS relay pause, encrypted Drive backup alongside Sync, retry and recovery status | Verify UTC rollover, preserved queues and history, duplicate reconciliation, offline recovery, AWS template and all three desktop packages |
| 0.7.1 | Native AWS Cost Control Panel for relay administrators, scope checks, warning and limit edits, configurable UTC recovery and folder health | Test role restrictions, AWS request shapes, stale and unsafe changes, UTC recovery and all three desktop packages |
| 0.7.2 | AWS Budgets compatibility for the cost panel and scheduled relay probe | Verify missing history fields, conflicting periods, monthly rollover, updated relay template and all three desktop packages |
| 0.7.3 | Manual Cost Explorer service reports, local cache and a separate read-only auditor | Test tag scope, charge confirmation, UTC periods, missing data and all three desktop packages |
| Later | Scoped writer credentials, signed webhooks and permissioned workspace connectors | Verify access boundaries, deduplicate deliveries and document coverage per connector |

Personal ChatGPT automation remains conditional on a supported interface with explicit access and documented measurement semantics.
