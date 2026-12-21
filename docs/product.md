# Product requirements · 0.1.0

An operator needs to find unusually expensive workloads without claiming more precision than providers expose. An agent developer needs a stable ingestion contract that does not require prompt storage. A finance reviewer needs independent access to billed amounts and the basis for estimates.

| Workflow | Acceptance criterion |
|---|---|
| Inspect volume | Daily, Monday-based weekly and monthly views show complete measured token totals for the selected project. Report known record coverage. |
| Investigate | Search chats, runs and models. Open records to see IDs, UTC times, effort, duration, input/output and their subsets. Missing fields display a dash. |
| Compare spend | Display imported USD charges by day and project, period totals and estimated equivalents separately. Retain the applied price version. |
| Monitor budgets | Save one limit per agent. Show warning at the configured percentage, exceeded at or above the limit, and excluded record count. No measured sample means unavailable. |
| Connect sources | Ingest normalized and OpenAI records. Show observed subscription windows, including expired windows. Replaying a record must never multiply consumption. |
| Evaluate safely | Offer a synthetic dataset isolated from production totals. |

Scope is a trusted single workspace with manual refresh. No automated blocking, outbound notifications, native account discovery, invoice generation or subscription allocation. Success requires deterministic replay, explicit missing data and separate accounting under automated tests.
