# Token Cat desktop · 0.7.3

New to Token Cat? Follow the [illustrated installation and setup guide](https://github.com/Nullbytes-Ltd/token-cat#install-token-cat) for Windows 11 and macOS, including [how to pair two computers](https://github.com/Nullbytes-Ltd/token-cat#connect-two-computers).

Token Cat includes the tracker, SQLite storage and web dashboard. Launch the app directly. You need no separate server, Docker, Python or API key for local Codex usage.

## Windows 11 x64

Extract the entire Windows ZIP, keeping the _internal directory beside Token Cat.exe. Run Token Cat.exe. Find the cat icon in the system tray near the clock, including the hidden icons menu. Left-click to toggle Token Cat and right-click for the summary. To keep it visible, drag it out of the overflow area. This preview is unsigned.

## macOS · Apple silicon and Intel

Choose Apple menu → About This Mac. Download the arm64 DMG for an Apple chip or the x86_64 DMG for an Intel processor. Requires macOS 14 or newer on compatible hardware. Open the image, drag Token Cat.app to Applications, eject the disk and launch from Applications. The app is ad-hoc signed without Apple Developer ID or notarization. macOS may block it. For a local build with Python 3.13, Node 24 and Xcode Command Line Tools, run `bash build-mac.command` in the desktop directory.

Use the cat in the menu bar to show, hide or pin Token Cat, refresh data, change the connection, open the dashboard or quit. There is no Dock icon. The unpinned widget can sit behind other windows. Pin it to keep it above ordinary windows. Widget graphics and icons render at the display’s pixel density.

## Relay administrators

Choose **AWS Cost Control Panel** from the cat menu for monthly costs, budgets, email thresholds, recovery settings and relay health. Follow the [illustrated administrator setup](https://github.com/Nullbytes-Ltd/token-cat/blob/main/docs/aws-cost-panel.md) to enable a trusted role on the v0.7.2 relay and sign in with AWS CLI v2. Ordinary users can skip this step.

The optional **Cost Explorer** tab uses a separate read-only auditor profile. Choose **Check tags** to check relay metadata. **Refresh AWS Costs** requires confirmation for a single paid report. Automatic queries are off.

## First launch and sharing

Choose **Google Drive** (recommended and free within available storage), **Token Cat Sync** (requires a relay), or **Just this computer**. Select local log reading to collect your device’s activity. You can switch later with **Sharing & sync…** in the cat menu. Turning a method off pauses it and keeps its settings. Re-enabling it can share the intervening activity.

In **Token Cat Sync**, select **Also keep an encrypted Google Drive backup** on both computers to keep sharing if the relay goes offline. The folder shares all measured Codex history independently of relay links. Clear the checkbox to stop the backup. **Global usage** shows when a relay will retry or resume after an optional monthly pause (USD 2 by default). Open **Budgets & alerts → Edit budget** to change an agent’s limits. Relay owners can expand **Adjust the AWS relay budget** for the hosting controls. [Read the setup guide](https://github.com/Nullbytes-Ltd/token-cat/blob/main/docs/sync.md).

For Sync, use **Open Global usage**. The host chooses **Link a device** and sends a private invitation. The other person chooses **Join with invitation**. Compare the verification words and digits by voice before approving on each device. Enable earlier history separately if wanted. Disconnect and wait for confirmation before changing modes to revoke access. [Relay setup and privacy](https://github.com/Nullbytes-Ltd/token-cat/blob/main/docs/sync.md).

## Codex account and sources

Sign in using the official Codex app or CLI. With the built-in tracker selected, open **Codex account & sources…** in the tray or menu bar and enable account usage. Select the trusted native codex or codex.exe executable if detection fails. Choose **Save**, then reopen the dashboard and select **Data sources**. The account connection is optional and separate from local log collection.

Token Cat starts a short-lived Codex App Server over standard input and output every five minutes. It requests account status, rate limits and account usage. The current CLI profile can differ from the account in a particular IDE, WSL distribution or desktop workspace. Sign in through Codex to change it. Token Cat does not read auth.json, copy login tokens, or request thread content. The dashboard receives sign-in type, plan, available usage aggregates, allowance snapshots and a device-specific profile tag when available. Choose an optional account label and reporting timezone here. Account identifiers are pseudonymized on this computer. Sign-in state and account token aggregates stay in memory. The tracker stores allowance percentages, window names, sources, observation times and reset times locally for the history chart. These observations never contribute to event totals, API charges or budgets. Missing fields mean unavailable. Older clients may lack one or more methods. Tested with Codex CLI 0.179.0.

The default reader watches the configured Codex sessions directory for desktop, CLI and VS Code rollouts. For another VS Code profile choose **Add sessions folder…** and select its `sessions` directory. On Windows choose **Add WSL…**, select your distribution, then open `/home/<user>/.codex/sessions` or the appropriate custom Codex home. Opening or polling a WSL path may start that distribution. Do not select another user's folder. Additional roots have independent collection switches through the list. Remove a folder and save to stop monitoring it. No SSH or remote-container connection is opened.

Session and cumulative token identifiers prevent duplicate events when folders overlap. The client label comes from rollout metadata, with ambiguous IDE events grouped separately. WSL labels identify the first observed copy. Older records without accessible source logs may be unclassified. This does not give Token Cat per-conversation access to ordinary ChatGPT chats.

## Global usage and paired profiles

The local overview and Conversations show records in the built-in tracker. Global usage separates the Codex account snapshot from measured sessions. A shared login cannot identify a person. Assign a unique label to each device or OS profile and use separate profiles for separate people. The account connection reports lifetime tokens and the percentage left in the current weekly window when available. It does not provide an exact remaining token count. Today follows the viewing device’s local calendar. Weekly allowance resets do not erase usage.

For Google Drive or another synced folder, both participants must opt in.

1. Choose a dedicated private folder that syncs locally on both computers. Keep it separate from Codex logs and Token Cat preferences.
2. On the first computer, open **Sharing & sync → Google Drive → Set up folder**. Enable sharing, enter a label, select the folder and generate a pairing code. Transfer the code privately through a password manager. Select **OK**.
3. On the second computer use the same folder and code with a different label. Enable local Codex collection on each device. Reopen the dashboard from the tray and select **Global usage**.
4. Choose a device and date range. Only Global usage combines paired sessions. The widget shows this device’s tokens, activity chart, runs, cached tokens and estimates. Its allowance bar is account-wide. The account snapshot is never added to those totals. Budgets, API charges and the local ledger stay separate. Identical events count once. Conflicting measurements are excluded from combined totals and shown separately. Pricing discrepancies leave the cost unknown.

Reports contain the label, event times, pseudonymous session and event IDs, measured input and output tokens, and available estimated API equivalents for all recorded local Codex sessions, including earlier activity. There are no prompts, replies, project names or raw session IDs. Only the local tracker writes its own report. The tracker checks for changes every 30 seconds while polled. Folder sync can add delay. A report timestamp indicates the last publication. Missing or older reports can leave gaps.

Reports are encrypted with AES-256-GCM. The pairing code is a shared secret stored in local sources.json. Keep that file private. Anyone with the code and folder access can read and publish reports. Labels are self-assigned. Only pair trusted profiles. Disabling sharing stops updates and leaves existing files in the folder. To revoke access, remove folder permissions, retire the old folder and create a fresh code. Snapshots up to 50,000 events keep the existing format. Larger histories use an encrypted index and separate 4,096-event pages for up to 528,384 events. Upgrade both devices to v0.5.0 to read these. Keep all report files together. The app can show a cached report while pages are still arriving. Up to 12 other reports are read. Check the sharing status for skipped reports or unavailable folders.

## Updates

The packaged app checks the [latest stable GitHub release](https://github.com/Nullbytes-Ltd/token-cat/releases/latest) in the background once a day. It retries failed checks hourly while open. GitHub receives a standard network request, without your tracker credentials or usage records. Turn off **Automatically check for updates** in the cat menu to disable scheduled checks. **Check for updates…** works on demand.

From v0.3.0 the installed app verifies the Ed25519 signature on token-cat-update.json with the public key embedded in the app, before offering an update and again before downloading it. The signed release tag, file name, size and digest must match. A missing or invalid manifest blocks the update. The first install and upgrades from v0.2.3 still rely on a trusted download. Manifest signing is independent of Authenticode and Apple Developer ID.

Choose **Update and restart** to download the matching package. Token Cat checks its size and SHA-256 digest against GitHub release metadata, tests it using a temporary ledger, then quits. The updater makes a verified SQLite snapshot in the data folder under `backups` before replacing the app. It keeps your data and preferences in place. If startup fails, it attempts to restore the prior application. Reopen the dashboard from the cat menu. Manually entered remote connection settings last until restart.

Keep the app in its own writable installation folder, separate from the data directory. On Windows the updater replaces Token Cat.exe and _internal. On Mac it replaces Token Cat.app. If the folder is read-only, download the release manually and replace the old app after quitting. Protect your backups and remove older copies when you no longer need them. A remote server manages its own backups.

## Start at login

Open the cat menu and select **Start at login**. Select it again to turn it off. This setting applies to your user account. It is off by default. Launch from a permanent folder first.

- Windows creates a Token Cat shortcut in your Startup folder. If Windows has disabled it, check Settings → Apps → Startup. Turn this option off before moving the app and back on in the new location.
- macOS uses the native login item for Token Cat.app. If prompted, approve it in System Settings → General → Login Items & Extensions.

The old app was called nb-gpt. Quit it before opening Token Cat. The ledger paths below and the Mac bundle identifier remain unchanged for upgrades. Avoid starting both versions.

## Connect

Keep **Use built-in tracker** checked. Choose **Read local Codex session logs** to read recent logs under ~/.codex/sessions, then click **Connect**. Change this anytime in **Connection**. Turning collection off keeps your previous records. Codex logs are an unofficial source and can be missing. ChatGPT chats are unavailable. API-equivalent estimates are separate from billed costs. See Telemetry.txt or live.md for details on optional organization billing.

Use **Open dashboard** from the cat menu. Token Cat binds only to 127.0.0.1 on a random port and signs your browser in with a single-use link valid for 45 seconds. Reopen from the menu after a browser reload or app restart. **Quit Token Cat** stops collection and the local service. Demo mode shows labeled synthetic data and suppresses notifications.

## Data and upgrades

The ledger is usage.db under `%LOCALAPPDATA%\Nullbytes\nb-gpt` on Windows or `~/Library/Application Support/Nullbytes/nb-gpt` on macOS. Quit before backing up this folder. To upgrade, stop any older launcher and tracker using this ledger and start the new app directly. Existing usage.db in this folder is reused. Other servers and Docker volumes stay separate. To use an existing SQLite ledger elsewhere, set NB_DATA_DIR to its directory and stop the old server first. Keep backups private.

Advanced options include NB_CODEX_SESSIONS for a custom path (enables collection until a preference is saved) and CODEX_HOME for a nonstandard Codex home. For a shared tracker or stable API integration, uncheck the built-in option and enter a trusted address and tracker token. Remote hosts require HTTPS. To start in external mode, set TRACKER_URL and optionally TRACKER_TOKEN. Manual connection details last until quit. Never put an OpenAI key in the tracker token field.

## Token Cat

Drag the widget to position it. Click the diamond to pin or unpin it and the cross to hide it. Reopen from the tray or menu bar. Hover the total for exact measured usage, the bars for minute details, the costs for estimate coverage and the allowance for observation and reset times. The arrows refresh and the three dots open Connection. A token increase briefly replaces the run count.

## Refresh on demand

Click the circular arrow on the widget, choose **Refresh now** from the tray or menu bar, or use the dashboard refresh button. Wait for the spinning icon to stop. Hover over the arrow to see the last successful check. If a source fails, check the dashboard warning, correct that source and retry. A failed check keeps the previous successful time.

Refresh scans enabled session folders, requests fresh Codex limits if connected and checks your chosen sharing method. It leaves hourly billing imports on their schedule. Open **Global usage** to check the folder read time or each link's relay contact, receipts and waiting records. Keep both apps open until receipts arrive. The widget keeps showing personal usage.

## Reading the menu

Token Cat checks for changes every five seconds and on demand. A tracker restart triggers a full refresh. In Usage insights, choose an allowance cycle or select a local session to see its turn timeline. Purple indicates a connection, amber indicates budget alerts and gray indicates offline or connecting. Offline mode clears old figures. Measured tokens, runs and estimates for today roll over at local midnight. The chart always covers the last 30 minutes. Reported charges use UTC. A custom reporting timezone changes the personal day and budget boundaries. Agent token budgets otherwise use UTC. Estimated spending follows the personal day on the desktop. Billed API budgets always use UTC. Codex subscription windows use the provider’s reset time. They can include other devices and never clear local history. A dash means unavailable. API equivalents use known estimates only. Reported charges are separate, often arriving after the day ends. Token totals include explicitly reported totals without a breakdown. These cannot be priced.

Budget alerts cover all configured agents and their own calendar periods. The menu shows up to three alerts and three current subscription snapshots. New alerts request a system notification where supported. OS notification preferences apply. Use the dashboard for the complete list. Choose Quit Token Cat to stop polling.

## Backup and restore

Open **Backup & restore…** from the cat menu while using the built-in tracker. The integrity check displays how many records are in the local ledger. Backups contain that ledger, including usage, billing records, budgets, alert history, pseudonymous identifiers, import checkpoints and archived details. Treat them as private. Connection settings, Codex sign-in, pairing keys and received peer reports stay on the original device.

- **Create local snapshot** saves a verified, unencrypted copy in the data directory's `backups` folder. Keep this folder private. For automatic copies choose 1–90 daily snapshots and select **Save schedule**. Zero turns scheduling off. The app checks at startup and hourly while running and saves at most one scheduled copy per UTC day. Rotation affects daily copies only.
- **Export password-encrypted backup…** creates a new `.tcat` file from a ledger up to 512 MiB. Use a unique password of at least 12 characters and keep it separately. Token Cat cannot recover a lost password. Transfer the file privately to move your history between Windows and Mac.
- **Preview and restore a backup…** opens a portable file or a snapshot in the local backups folder. Use a trusted file. Verify the record counts before confirming. Cancel leaves the ledger alone. Confirming replaces the ledger, keeps a local safety copy and restarts the tracker. Reopen the dashboard. Existing collection and sharing settings resume and can publish eligible restored usage. On a new computer, set up sources and sharing separately.
- To reduce active history, select 30, 90 or 365 days and **Apply archive selection…**. This one-time operation moves older turn markers and allowance observations to a separate table in the ledger. It takes a safety copy first. Usage and cost totals stay available. Some past turn comparisons and forecast baselines will be unavailable until you choose **Bring all archived details back**. Re-importing logs can also restore old details. Archiving does not shrink the database file.

## Build from the repository

Install desktop/requirements.txt with Python 3.13. In frontend run `npm ci` and `npm run build` with Node 24. From the repository root run `python desktop/companion.py` or `python -m PyInstaller desktop/companion.spec`. Run `python -m unittest discover -s desktop` and `python desktop/companion.py --smoke` for isolated tests. To test external connections run `PYTHONPATH=. python desktop/check_connection.py` on macOS or set $env:PYTHONPATH to the repository root in PowerShell first.

## Distribution

Project code uses the MIT license. The desktop builds dynamically load Qt, PySide6 and Shiboken 6.12.1 under LGPLv3. Their source is available from [Qt](https://download.qt.io/archive/qt/6.12/6.12.1/submodules/) and [Qt for Python](https://code.qt.io/cgit/pyside/pyside-setup.git/tree/?h=v6.12.1). Shared libraries can be replaced with compatible builds in _internal or the Mac bundle. Rebuild and re-sign if needed. The package includes Python 3.13. See licenses for notices.
