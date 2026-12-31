# Token Cat

See how many tokens you’ve used on this computer, check your Codex allowance, and explore individual sessions in a browser dashboard. The desktop app includes its own tracker. You can start without a separate server, API key, or cloud folder.

**[Download the latest release](https://github.com/Nullbytes-Ltd/token-cat/releases/latest)** · [Windows 11](#windows-11) · [macOS](#macos) · [First run](#first-run) · [Connect two computers](#connect-two-computers) · [Troubleshooting](#troubleshooting)

| Windows 11 | macOS |
|:---:|:---:|
| <img src="docs/screenshots/windows-widget.png" width="300" alt="Windows widget with today’s tokens, a 30-minute chart, costs and account allowance"> | <img src="docs/screenshots/macos-widget.png" width="300" alt="Mac widget showing the pin, hide, Dashboard, refresh and settings controls"> |

*Screens use sample data. The setup screens are from v0.5.0 and some dashboard examples show v0.3.1. The setup dialogs below were captured on Windows. The same settings are available on Mac, except for WSL.*

## What's new in v0.7.3

Relay administrators can open **AWS Cost Control Panel → [Cost Explorer](docs/aws-cost-panel.md#cost-explorer-for-relay-administrators)**. Compare service costs, check the relay's tags and see whether DynamoDB has a billing row. Token Cat keeps cached reports local. Each paid query requires confirmation. Automatic pause still uses AWS Budgets.

This feature uses a separate read-only auditor role. Local tracking, Google Drive and paired devices need no new permissions. The download link above follows the latest published build.

### Included since v0.7.2

You can now move and refresh the widget while the **AWS Cost Control Panel** is open. Choosing the panel again brings its existing window to the front.

The **AWS Cost Control Panel** and the relay’s automatic pause now handle AWS Budgets reports that omit the time unit. Token Cat checks the budget definition and uses only spending reported for the current UTC month. Missing amounts still show as unavailable.

**Relay administrators** should [update their existing stack](docs/sync.md#update-an-existing-relay-and-its-tags) with the [v0.7.2 CloudFormation template](https://github.com/Nullbytes-Ltd/token-cat/releases/download/v0.7.2/Token-Cat-Sync-AWS.yaml) if they have not already applied the probe fix. The desktop updater leaves AWS infrastructure unchanged.

### Included since v0.7.1

Open the cat menu on Windows or macOS and choose **[AWS Cost Control Panel](docs/aws-cost-panel.md)**. Relay administrators can verify their AWS role, compare reported spend with the monthly limits, review the relay alarms and DynamoDB activity, and check local folder backup status.

- Review a relay budget, automatic pause and recovery time before applying a CloudFormation change set.
- Optionally manage existing account-wide and DynamoDB budgets and edit email warning thresholds.
- Access starts disabled. Only the administrator needs AWS CLI v2 and a role configured on the updated relay. Paired users keep their current setup.

<img src="docs/screenshots/aws-cost-panel.png" width="620" alt="Administrator panel with sample monthly spending, relay alarms and backup status">

### Included since v0.7.0

- **[Monthly relay pause](docs/sync.md#automatic-monthly-pause)** lets operators pause Sync at an adjustable monthly cost, initially USD 2. By default, Sync resumes at midnight UTC on the first day of the next month. Billing can lag and charges can exceed the threshold.
- **Budgets & alerts** now has an **Edit budget** action for each agent. Select it to change the period, token limit or warning percentage. Use **Adjust the AWS relay budget** for the [separate hosting controls](docs/sync.md#adjust-the-budgets).
- **[Encrypted folder backup](docs/sync.md#keep-a-google-drive-backup-with-sync)** keeps sharing during relay outages or budget pauses. Both computers must opt in. Google Drive alone remains the recommended free option within available storage.
- **Global usage** shows the next retry or resume time, folder health and which reports were already counted. Local tracking continues even if both services are offline.

### Included since v0.6.0

- **Usage overview** estimates when the shared weekly Codex allowance could run out and suggests a daily pace. Hover over the allowance in the widget for the target. Personal token totals still cover this computer.
- **Usage insights** groups weekly readings whose reset times drift by up to five seconds. The original measurements stay intact.
- **Conversations** ranks the top five chats by known API-equivalent cost. Select one to inspect measured tokens per completed turn, cache share, reviews, subagents, context growth and oversized turns.
- **Budgets & alerts** lets you set daily, weekly and monthly limits independently for reported API charges and estimated equivalents. You can also watch for bursts of usage, low allowance and a faster pace. Thresholds start off. See the [alert and forecast guide](docs/live.md#forecasts-and-alerts).
- **Backup & restore** in the cat menu checks the local database, schedules daily snapshots and exports a password-encrypted file for migration. [Read the recovery steps](desktop/README.md#backup-and-restore) before restoring.
- **Recent totals** in Usage insights shows indexed daily and weekly summaries. The widget requests a compact summary and tables page through results. You can archive older timing and allowance details without dropping usage events.
- **Global usage → Device diagnostics** shows gaps and duplicates, displays peer versions when available and lets you [simulate a second laptop](docs/sync.md#device-diagnostics) before pairing.

Estimates exclude unpriced activity, including `codex-auto-review` without a verified rate. No subscription charge is inferred. AWS relay operators can [enable separate monitoring](docs/sync.md#optional-relay-monitoring).

The download link points to the latest published release. The source branch can be ahead of it.

## Install Token Cat

Open the [latest release](https://github.com/Nullbytes-Ltd/token-cat/releases/latest) and expand **Assets**. Choose **one** file by its ending. You can ignore the source code archives.

| Your computer | Download the file ending in |
|---|---|
| Windows 11 on an Intel or AMD x64 PC | `windows-x64.zip` |
| Mac with Apple silicon, such as M1, M2 or M3 | `macos-arm64.dmg` |
| Mac with an Intel processor | `macos-x86_64.dmg` |

> **Before opening the app**
>
> Windows builds lack Authenticode signing. Mac builds are ad-hoc signed and haven’t been notarized by Apple. Your computer may display a warning. Download from the official release above and stop if you can’t verify the source or your computer reports malware. See [Apple’s app safety guide](https://support.apple.com/en-us/102445).

### Windows 11

1. Open **Downloads** in File Explorer. Right-click the ZIP and choose **Extract All**.
2. Choose a permanent folder you can write to, such as **Documents → Token Cat**, and select **Extract**.
3. Open the extracted folder and double-click **Token Cat.exe**. Keep the `_internal` folder next to it. To put the cat on your desktop, make a shortcut to the EXE.
4. Find the cat by the clock. Select **Show hidden icons** if needed. **Right-click** the cat for settings. A left-click shows or hides the widget.

Continue to [First run](#first-run).

### macOS

1. Open ** → About This Mac**. You need macOS 14 or later. Look for **Chip** to identify Apple silicon or **Processor** to identify Intel. [Apple’s illustrated guide](https://support.apple.com/en-us/116943) shows where to look.
2. Open the matching DMG in Finder. Drag **Token Cat** onto **Applications**.
3. Eject the disk image. Open **Finder → Applications → Token Cat**.
4. Click the cat in the **menu bar** at the top of the screen. Token Cat runs there without a Dock icon.

## First run

The Windows ZIP and Mac DMGs run setup on the first launch. **Google Drive** is preselected and free with available storage. You can also choose **Token Cat Sync** or **Just this computer**. Select **Read local Codex usage** if you want local tracking. Sharing requires completing setup. A preselected option alone never sends reports.

<img src="docs/screenshots/welcome.png" width="460" alt="First run with Google Drive recommended, Token Cat Sync and local-only choices">

Change methods later in the cat menu under **Sharing & sync…**. Methods you turn off pause and keep their settings. Disconnect first to revoke a relay link. Existing installations retain their saved choices. Users running v0.4.0 can find folder sharing under **Codex account & sources…**.

To adjust collection separately, open **Connection…** from the cat menu. You can also use **•••** on the widget.

1. Leave **Use built-in tracker on this computer** checked.
2. Check **Read local Codex session logs every 5 seconds**. Leave the external address and tracker token blank. Keep **View synthetic demo** off for your own activity.
3. Click **Connect**. Complete a request in Codex on this computer, then allow a few seconds for the log to update.
4. Click **Dashboard ↗** on the widget or **Open dashboard** in the cat menu. Look under **Conversations** for the session and **Agent executions** for individual runs.

<img src="docs/screenshots/connection.png" width="430" alt="Connection window with built-in tracker and local Codex logs selected, demo off and Connect at bottom right">

**What should I see?** The widget shows this computer’s measured tokens since local midnight. The chart always covers the last 30 minutes, even across midnight. A dash means a value is unavailable. **API equivalent** estimates what comparable API usage would cost. **API cost** comes from imported charges. Neither tells you how much of a subscription fee a session used.

Drag the widget to move it. Click the diamond to keep it on top or **×** to hide it. Choose **Show Token Cat** in the cat menu to bring it back. Enable **Start at login** there if you want the app to open automatically.

## Show your Codex allowance

This is optional. Local sessions work without account access. Token Cat reads Codex usage through your existing Codex sign-in. It cannot import ordinary ChatGPT conversations.

1. Sign in to Codex on this computer. Open the cat menu and select **Codex account & sources…**.
2. Check **Read account usage and limits every five minutes**. Leave auto-detection enabled unless you need to locate the trusted Codex executable.
3. Choose **Save**, then reopen the dashboard from the cat menu. Check **Data sources** for the connection status.

<img src="docs/screenshots/sources.png" width="510" alt="Codex sources window with account limits enabled, additional session folders, device sharing and Save">

The allowance bar shows the percentage **left** in the named account window. Hover over it for the reset time. Other devices can use the same allowance. A weekly reset leaves your local session history intact.

**Using VS Code?** If the extension uses your default Codex folder, the local reader already covers it. For another profile, choose **Add sessions folder…** and select that profile’s `sessions` directory. On Windows, **Add WSL…** lets you select your own Linux session folder. [More about supported sources](desktop/README.md#codex-account-and-sources).

## Connect two computers

**Skip this section for a single computer.** To see another device’s sessions, both people must opt in. Signing in to Codex on two computers doesn’t sync their session histories. Each widget stays personal.

### Option 1 · Google Drive or another private synced folder

Use a folder that **syncs between both computers** and appears in File Explorer and Finder. Two unrelated folders with the same name won’t work.

For example, install [Google Drive for desktop](https://support.google.com/drive/answer/10838124) on both computers. Create **Token Cat Shared Usage** inside **My Drive**. With separate Google accounts, [share only this folder](https://support.google.com/drive/answer/7166529) with the other person as **Editor** and keep general access restricted. The recipient can [add a shortcut to My Drive](https://support.google.com/drive/answer/2375057) from **Shared with me**.

> **What gets shared?** An encrypted report includes earlier recorded Codex activity, timestamps, pseudonymous session references, token counts and available cost estimates. Prompts, replies and login credentials stay out of the report. Anyone with both the pairing code and folder access can read and publish reports. Keep the code separate from the folder. Never share your raw Codex logs or Token Cat data directory.

### Pair the devices

On **both computers**, select **Google Drive → Set up folder…** on first run or in **Sharing & sync…**.

| Step | First computer | Second computer |
|---|---|---|
| 1 | Check **Share this profile’s session usage**. | Check the same box. |
| 2 | Enter a label such as `Alex · Windows`. | Choose a different label such as `Sam · Mac`. |
| 3 | Click **Select private synced folder…** and choose the folder you created. | Select the same shared folder in Finder or File Explorer. |
| 4 | Click **Generate code on first device**. Use **Show pairing code** to copy it privately. | Paste the first computer’s code. Generate the code only once. |
| 5 | Click **OK**. | Click **OK**. |

<img src="docs/screenshots/sharing.png" width="490" alt="Shared sessions setup with label, synced folder and pairing code fields">

### Option 2 · Token Cat Sync

Choose **Sharing & sync… → Token Cat Sync → Open Global usage**. The first person sets up an HTTPS relay once, then selects **Link a device**. The second selects **Join with invitation**. Compare verification words and digits by voice, then approve on both devices.

[Set up the AWS relay, review costs or self-host](docs/sync.md). A relay operator pays hosting costs. Each side can include earlier sessions explicitly. Sharing new usage is the default after pairing. No Google account or AWS credentials are needed on the receiving computer.

### Optional Drive backup for Sync (v0.7.0)

On both computers, choose **Sharing & sync… → Token Cat Sync**, check **Also keep an encrypted Google Drive backup**, then select **Set up backup folder…**. Use the same private folder and code as in Option 1. You can keep using Google Drive alone without any AWS setup.

The folder shares your full measured Codex history continuously, even if a relay link shares only new activity or gets disconnected. This lets the other device receive usage during an outage or a monthly budget pause. Global usage counts matching events once. The widget stays personal. To stop the backup, clear the checkbox and save on each computer.

The optional [monthly pause (USD 2 by default)](docs/sync.md#automatic-monthly-pause) requires an updated AWS relay. It uses reported costs, which can arrive late. Local tracking continues even if neither sharing method is available.

### Check that sharing works

Reopen **Dashboard → Global usage**. Leave both apps running and allow time for the 30-second report check plus cloud sync. Look for both labels under **Linked Codex sessions**. Use the device filter to compare users and **All recorded** to include earlier sessions.

![Global usage with two example profiles, individual session token counts and estimated API costs](docs/screenshots/global-usage.png)

For Google Drive histories over 50,000 events, use v0.5.0 or later on both devices so both can read the encrypted pages.

**Account totals** come from Codex. **Linked Codex sessions** come from participating profiles. Token Cat counts duplicate events once and keeps the account total separate. Each label is chosen by the user. It identifies a device or profile. [Sharing limits and how to stop sharing](desktop/README.md#global-usage-and-paired-profiles).

## Troubleshooting

| What you see | What to try |
|---|---|
| The cat disappeared | Open the tray or menu bar and choose **Show Token Cat**. If the icon is missing, launch the app again. |
| The widget says **DEMO** | Open **•••**, clear **View synthetic demo from this tracker**, then click **Connect**. |
| No sessions after a request | Check local log collection, the selected Codex profile and **Data sources**. Some clients omit token counts. |
| The dashboard stopped refreshing after **Save** | Saving sources restarts the built-in tracker. Open a fresh dashboard from the cat menu. |
| Only one device appears | Check that both devices can write to the same synced folder, use one pairing code and have completed both **OK** and **Save**. Check **Report updated** and try **All recorded**. |
| Weekly allowance is unavailable | Check the Codex sign-in and account option. An expired window needs a fresh snapshot. Some accounts or clients don’t report limits. |

## Updates and backups

Use **Check for updates… → Update and restart** in the cat menu. Token Cat backs up the usage database before replacing the app. You can toggle **Automatically check for updates** in the same menu.

Starting with v0.3.0, installed clients verify an Ed25519-signed update manifest. The v0.2.3 updater checks GitHub digests only. Earlier versions require manual installation. Existing data from the original nb-gpt-usage-tracker app stays in its original folder. [Backup locations and manual upgrades](desktop/README.md#data-and-upgrades) · [Telemetry and billing](docs/live.md).

## Usage insights and data quality

In v0.5.0, **Dashboard → Usage insights → Data quality** shows counter resets, gaps, duplicate readings and the earliest available activity by source. **Import history** scans older files once. Archived sessions require a separate opt-in. Imported activity can appear in shared reports. To align your calendar across devices, set the same reporting timezone in **Codex account & sources…**. Billing always uses UTC.

Open **Dashboard → Usage insights**. Choose a project and date range, then select a session to see timed turns, estimated context usage and compactions. Compare automatic reviews and subagents with your main activity. Check **Priced tokens** before interpreting an estimated cost. Missing prices can leave part of the measured usage out of that estimate.

Choose an allowance source and reset cycle to see how usage changed. The countdown follows the provider’s reset time. Your widget still counts local sessions and **Global usage** remains the place to compare computers. [How measurements, history and privacy work](docs/live.md#usage-insights).

## Optional self-hosting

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
