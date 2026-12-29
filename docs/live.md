# Live telemetry

## Refresh on demand

Send `POST /api/refresh` with the same bearer token as the dashboard and no body. A 202 response starts a background pass or joins the active one. Read `GET /api/dashboard` and check `refresh.running` until false. `completed` identifies the latest attempt, `success` the last complete pass, and `issues` the names of sources that failed. Timestamps are ISO 8601 UTC and stay null until available. Status resets with the process. Demo dashboards return a null refresh status and only reload sample data.

Refresh scans enabled local session folders incrementally. Desktop mode also requests Codex account windows if enabled and triggers the selected sharing method. It cannot force another device to upload or make a provider write logs sooner. Billing imports retain their own schedule. Refresh does not start a historical backfill.

## Start with local Codex data

The desktop and browser poll the tracker every five seconds. The collector runs inside the server in a separate thread. A token event can take two polling intervals to appear, plus any delay before Codex writes it. The cat counts measured tokens, including cached input and reasoning within output. The activity graph covers the current UTC minute and the prior 29 minutes. The personal daily total resets at local midnight unless a reporting timezone is configured. Set it in desktop sources or with TRACKER_TIMEZONE on an external server. Custom zones also apply to budgets.

The standard server defaults to both collectors off. For local collection use one server process per ledger, set TRACKER_TOKEN to a private random value and set NB_CODEX_SESSIONS to your own Codex sessions directory before launch. The server refuses to start with collectors enabled and no token.

~~~powershell
$env:NB_CODEX_SESSIONS = Join-Path $HOME '.codex/sessions'
python -m uvicorn tracker.api:create --factory --host 127.0.0.1 --port 8000
~~~

On macOS use `export NB_CODEX_SESSIONS="$HOME/.codex/sessions"` before the same Python command. For Docker mount only the sessions directory read-only into the container and set NB_CODEX_SESSIONS to its container path. Avoid mounting the complete .codex directory. To stop collection, unset the variable and restart the server. Existing ledger rows remain.

The reader checks rollout JSONL files modified in the last seven days, including earlier activity within those files. It resumes from validated checkpoints and tails complete new lines. Use the desktop **Usage insights → Import history** action to scan older files once, optionally including archived sessions. The event identity combines a hashed session ID and cumulative token count. A new measured record requires a turn context, increasing cumulative count and matching last-request breakdown. This skips repeated notifications, inherited baselines and ambiguous gaps. A later explicit zero, or a new turn with a matching first cumulative breakdown after a drop, starts a distinct sequence. Unexpected decreases and contradictory splits are flagged. Missing measurements are never inferred. Older checkpoints retain their original coarse skipped count. Never submit the same usage again via a push adapter.

Session files may contain sensitive content. The reader processes them locally and stores only pseudonymous chat, turn and project identifiers, provider and model metadata, timestamps, token measurements, derived estimates and allowance snapshots. Hashed identifiers are for grouping and are not guaranteed anonymous. Local Codex files are an implementation detail and their format can change. Sessions on other computers and personal ChatGPT conversations are outside this feed.

## Usage insights

- **Allowance history** groups actual observations by source, window and reset time across projects. The chart plots percent used. The live bar shows percent left. After reset, wait for a fresh observation. Gaps between readings are unknown. A shared login can consume allowance on several devices. New account readings use a device-specific keyed tag when a stable identity is available. You can also supply a profile label. Unattributed session logs and old observations remain separate from identified account readings. Multiple accounts using one log folder can still mix session totals.
- **Session timing** spans the first observed start through the last observed finish. Active time merges overlapping completed or aborted turns within the date range. It includes tool waits. A tilde marks intervals inferred from paired timestamps when Codex omits duration. Open turns do not add active time.
- **Context** estimates input divided by the reported model window for a request. This is a proxy for occupancy. The timeline counts only explicit compaction markers.
- **Activity** separates automatic review, explicit subagent sessions and main Codex work. A review inside a subagent counts once. Older records can lack attribution. Unmarked background work cannot be reliably isolated.
- **Coverage** uses measured input plus output or a reported total when the split is missing. Total-only events are unpriced and excluded from split charts. Priced tokens are the share with a known API-equivalent estimate. Unpriced records still count toward measured tokens. Diagnostic counts cover tracked file checkpoints across projects and dates.

On first scan the collector reads eligible logs modified in the last seven days. It can recover older observations inside those files. Other past gaps remain unknown. The tracker retains history, turn markers and checkpoints in the ledger. Checkpoints include a hashed path, byte position, boundary digest, pseudonymous identifiers, model metadata and counters. A changed boundary or truncated file triggers replay. Keep the database private. Session sharing excludes the new history, timings and checkpoints.

### Dashboard polling

Start with GET `/api/dashboard` and send the returned `cursor` as `since` on the next request. Keep separate cursors for each tracker and widget mode. For incremental responses, merge events by source and ID, activity by ID and history by source, window and observation time. Replace other fields. Replace everything when incremental is false, including after a server restart. Set `widget=true` to omit history, activity and shared reports or `include_reports=false` to omit just shared reports.

## Billing

Set NB_OPENAI_ADMIN_KEY **only on the server** to opt into hourly [OpenAI Costs](https://developers.openai.com/api/reference/resources/admin/subresources/organization/subresources/usage/methods/costs) sync. Supply an organization admin credential through your environment or preferred secret store. Keep it out of source control, the desktop connection dialog, browser and logs. Restart the server. Verify collector status in Data sources. The client sends only the billing query and authorization to api.openai.com. It never uploads local events. Removing the variable and restarting disables billing synchronization.

The importer reads the last seven completed UTC days grouped by project. It follows pagination and validates all buckets before writing. Null project IDs appear under OpenAI (unassigned). Each project/day has a single USD total. Negative net totals, missing amounts, unsupported precision or currencies abort conversion. Existing manual billing references are protected from automatic replacement. Updates replace matching project/day records. Removed upstream rows are not deleted. Use one organization per ledger and review discrepancies in Cost breakdown. A dash for today's charges is normal until a current-day charge is reported separately.

[GPT-6.3 Astra standard text rates](https://developers.openai.com/api/docs/models/gpt-6.3-astra) are used for comparison from December 21, 2026. Above 272,000 input tokens the entire request uses long-context prices. Cache writes must be explicitly zero because retention is unavailable. No rates are assumed for internal review models. Estimates exclude tools, special pricing and subscription charges. Hover the widget's cost area for coverage. A Codex usage window is a provider snapshot. It can lag until the next event and disappears after reset.
