# Token Cat

Track AI agent usage from your Windows tray or Mac menu bar. Token Cat shows measured tokens, budget alerts and API cost estimates in a floating desktop widget. Open the dashboard to explore projects, chats, models and individual runs.

**[Download Token Cat](https://github.com/Nullbytes-Ltd/token-cat/releases/latest)** · [Installation and upgrades](desktop/README.md) · [Telemetry and billing](docs/live.md)

## Desktop quick start

1. **Windows 11 x64** — Extract the full ZIP into a permanent folder and open `Token Cat.exe`. **macOS 14+** — Choose the Apple silicon or Intel DMG and drag `Token Cat.app` to Applications.
2. Keep the built-in tracker selected. Choose **Read local Codex session logs** to enable collection, then click **Connect**. Everything runs locally without a separate server or Docker.
3. Use the cat menu to **Open dashboard** or enable **Start at login**. You can turn it off from the same menu.

**Codex account and VS Code** — In the cat menu, open **Codex account & sources…** to read plan, usage and limit summaries through your existing Codex sign-in. See **Data sources** in the dashboard. Local VS Code sessions use the same reader as the CLI. Add separate sessions folders or a Windows Subsystem for Linux (WSL) distribution if needed. [Setup and coverage](desktop/README.md#codex-account-and-sources).

**Updates** — The app checks GitHub daily for stable releases. Use **Check for updates…** to check manually or **Automatically check for updates** to turn scheduled checks off. Choose **Update and restart** to install. Token Cat backs up your local database before replacing the app. Starting with v0.3.0, installed clients require an Ed25519-signed release manifest. [Update and backup details](desktop/README.md#updates).

Token Cat was previously named nb-gpt-usage-tracker. Existing desktop data stays in its original folder. Versions through v0.2.2 require manual installation. The v0.2.3 updater checks GitHub digests only. Windows releases lack Authenticode signing and Mac apps are ad-hoc signed without notarization.

Codex logs can be incomplete. Native ChatGPT conversations are unavailable. Token Cat keeps estimated API equivalents separate from imported API charges and subscription fees.

## Optional self-hosting

In the source build, [Global usage](desktop/README.md#global-usage-and-paired-profiles) compares opt-in session reports from multiple devices. Measured activity rolls over at local midnight. Account allowance resets follow Codex. Budget periods and billed project days remain in UTC.

For a shared ledger or an always-on API, run the MIT-licensed tracker separately and connect Token Cat to it.

### Run with Docker Compose

1. From this directory generate a long random token, for example with `python -c "import secrets; print(secrets.token_hex(32))"`.
2. Create a local .env file containing `TRACKER_TOKEN=your_generated_value`.
3. Run `docker compose up --build -d`. Open http://127.0.0.1:8000 and enter the token. Use **View demo** for isolated synthetic data. Switch back to see live imports.
4. Inspect logs with `docker compose logs tracker`. Stop with `docker compose down`. The named volume retains SQLite data. Back up /data/usage.db while stopped before upgrades.

The dashboard and REST API share one origin. Compose binds to loopback. Keep the token private. Anyone holding it can read and write the entire ledger. Use an authenticated TLS reverse proxy, request size limits and private networking for remote access. The public /docs schema has no ledger data. This version trusts the operator and has no user roles.

For PostgreSQL set DATABASE_URL in .env to a reachable database such as `postgresql+psycopg://user:password@dbhost:5432/usage`. Supply a database with schema creation rights. Switching URLs starts a separate ledger. Existing records are not migrated automatically.

## Develop without Docker

Python 3.13 and Node 24 with npm are the tested toolchain. Activate a fresh virtual environment and run from the repository root.

~~~sh
python -m pip install -r requirements-dev.txt
python -m pytest -q
cd frontend
npm ci
npm test
npm run build
cd ..
python -m uvicorn tracker.api:create --factory --host 127.0.0.1 --port 8000
~~~

Set TRACKER_TOKEN in the shell for authentication. Direct development runs without the variable allow anonymous access. Use only on a trusted local machine. Rebuild the UI after changes. The default local file is usage.db. CI also runs the API suite against a fresh PostgreSQL service. TEST_DATABASE_URL is for disposable empty databases only.

## Integrate

All examples below are synthetic. Use a disposable development database when trying them. See http://127.0.0.1:8000/docs for types and responses. Send JSON with Authorization set to Bearer followed by the tracker token. Never send provider keys, prompts, completions or full transcripts.

~~~python
import os, httpx
from datetime import datetime, timezone

client = httpx.Client(base_url="http://127.0.0.1:8000/api/",
    headers={"Authorization": "Bearer " + os.environ["TRACKER_TOKEN"]})
run = dict(agent="review", project="proj_demo", execution="job-42",
           chat="thread-3", at=datetime.now(timezone.utc).isoformat())
client.post("openai", json=dict(**run, id="resp_demo", model="gpt-5-mini",
    effort="medium", duration_ms=811, usage={
        "input_tokens":800, "input_tokens_details":{"cached_tokens":200},
        "output_tokens":100, "output_tokens_details":{"reasoning_tokens":30}
    })).raise_for_status()
client.put("budgets", json=dict(agent="review", period="weekly",
    tokens=1000000, warn=80)).raise_for_status()
~~~

For an actual OpenAI call substitute response.id, response.model and response.usage.model_dump() when available. Send null for absent usage. Both Responses and Chat Completions counts work. Record a stable timestamp and reuse the exact payload on retries. One event represents one non-overlapping call. Use a shared execution for a multi-call job and unique event IDs. Time each call separately. Only report an entire run duration on a single record if it is the only one timed.

| Method and path | Contract |
|---|---|
| POST /api/events | Same run fields plus id and source. Optional model, effort, duration_ms, input, output, cached, reasoning. Set quality to measured or estimated with counts. Omit counts for unavailable. Use source ChatGPT, Codex, Scheduled or any provider label. |
| POST /api/openai | As above example. Unknown usage stays unavailable. Duplicate source and ID with changed telemetry returns 409. |
| PUT /api/charges | Replace one complete project/day USD total. Require project, day (YYYY-MM-DD), usd_nanos (integer billionths of USD) and a billing reference. |
| PUT /api/limits | Supply source, window, observed and reset (offset timestamps), used_percent (0–100). Latest snapshot per source and window. Include an account alias in source for multiple accounts. |
| PUT /api/budgets | Replace one agent's token allowance. Choose daily, weekly or monthly and a warning percentage. |
| GET /api/dashboard | Snapshot including alerts. Append ?demo_mode=true for synthetic records. Demo budget writes use that same flag. Other ingestion endpoints always write live data. |

### Billing workflow

Retrieve complete UTC daily [Costs](https://platform.openai.com/docs/api-reference/usage/costs) buckets grouped by project outside the tracker. Collect every page and deduplicate upstream. Save **one** bucket containing start_time, end_time and results with project_id and amount (currency and value). Run `python -m tracker.costs < bucket.json` in a POSIX shell or `Get-Content -Raw bucket.json | python -m tracker.costs` in PowerShell. Review each JSON line and PUT it to /api/charges using the same project ID as the usage events. The converter sums line items exactly to nanodollars and rejects incomplete windows, absent projects, non-USD currency and negative net totals. Reimport to correct a day. Only one billing total per project/day is supported. Consolidate sources before uploading.

Actual API cost means the sum of operator-reported billing records for covered days. The tracker cannot independently attest to imports. API equivalent applies a versioned standard text price to eligible usage. Missing cache counts or unknown rates leave the estimate unavailable. Neither value measures a subscription fee. Both server collectors are opt-in.

## Design and scope

[Interface research](docs/feasibility.md) · [Requirements](docs/product.md) · [Architecture and schema](docs/architecture.md) · [Decisions](docs/decisions.md) · [Roadmap](docs/roadmap.md)
