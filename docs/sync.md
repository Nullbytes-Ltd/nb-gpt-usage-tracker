# Token Cat Sync · private relay setup

Choose **Sharing & sync…** in the Windows tray or macOS menu bar. Google Drive is the recommended first-run option. It uses your existing storage allowance and requires no AWS resources. **Just this computer** disables both transports. Use **Token Cat Sync** if you prefer a relay. For each sharing method, both computers need access to the same folder or relay.

## Keep a Google Drive backup with Sync

Use Token Cat v0.7.0 or later on both computers. The optional monthly pause also requires a relay update. Existing installations keep their current sharing choices.

1. For Drive alone, select **Google Drive → Set up folder…**. No AWS account, relay or invitation is required. To use both methods instead, install Google Drive for desktop on each computer and follow the [private folder instructions](../README.md#option-1--google-drive-or-another-private-synced-folder).
2. On each computer, open **Sharing & sync… → Token Cat Sync**. Check **Also keep an encrypted Google Drive backup** and select **Set up backup folder…**. Confirm the shared folder and pairing code, or set them up once. Use different labels for the two devices. The Drive code and the relay invitation are separate.
3. In **Dashboard → Global usage**, verify the folder check and open the other device’s report. A successful local read cannot prove that Drive delivered the file. Compare the latest event on the receiving computer. The folder remains active if the relay is unreachable on either computer.
4. To stop folder sharing, clear the backup checkbox and save. Disconnecting a relay link leaves folder sharing active. Revoke folder access separately if needed. Copies already shared may remain.

The backup is a continuous encrypted usage report. It includes all measured local Codex sessions, even when a relay link shares new activity only or no link exists. Anyone with the folder and code can read or publish these reports. Keep both private. Reports do not contain messages, sign-in credentials or other devices’ history. Use the separate **Backup & restore…** feature for a restorable copy of your own database.

The two methods have independent identities. A profile can have two reports. Global usage counts a matching event once, preferring the personal ledger, then the folder, then Sync. Only additional events contribute to the Sync row in this view. Conflicting measurements stay excluded. Folder copies never acknowledge or remove pending relay batches.

<img src="screenshots/sync-drive-backup.png" width="460" alt="Sharing and sync with Token Cat Sync selected and the encrypted Google Drive backup enabled">

## Device diagnostics

Open **Global usage** on the built-in tracker. **Simulate second device** exercises the same reconciliation logic on synthetic data in memory. Expect 120 tokens, one duplicate ignored and one conflict excluded. The simulation makes no relay requests and saves no records. Successful simulation checks reconciliation only. Confirm real delivery by checking the peer receipts on both computers after pairing.

Device diagnostics reports the most recent report time, number of events received before merging, days without measurements between the first and last UTC activity dates, duplicates, conflicting IDs and price disagreements. A day without records may simply be an idle day. Select **Export diagnostics** to download a JSON summary containing only schema and application versions, counts and report presence. No device labels, identifiers, times, usage totals, addresses or credentials are included.

Version hints are self-reported. Desktop v0.6.0 includes its version inside the encrypted device label when the combined length fits the existing 36-character limit. Older clients may show the suffix. Folder reports reflect publication time. Relay versions reflect pairing time, so previously paired devices and long labels can show an unknown version. Existing links remain usable.

## Host an AWS relay once

One person operates the relay. The other person only needs Token Cat and an invitation. The included template is intended for a private deployment. No shared public relay is included.

1. Choose **Token Cat Sync → Open Global usage → Link a device**. Expand **Setting up a new AWS relay?** and click **Generate a creation key**. Save the private creation key securely. It lets its holder create new links and incur usage charges. Copy only **CreationKeyHash** into AWS. Leave the setup tab open.
2. Get `Token-Cat-Sync-AWS.yaml` from the [v0.7.2 release](https://github.com/Nullbytes-Ltd/token-cat/releases/download/v0.7.2/Token-Cat-Sync-AWS.yaml) or the CI artifact, or run `python relay/build_template.py Token-Cat-Sync-AWS.yaml` from the repository. The generated file embeds the Lambda code. The source template in the relay folder is incomplete on its own.
3. In the [AWS CloudFormation console](https://console.aws.amazon.com/cloudformation), choose your region, then **Create stack → With new resources → Choose an existing template → Upload a template file**. Upload the generated YAML. [AWS instructions](https://docs.aws.amazon.com/AWSCloudFormation/latest/UserGuide/cfn-console-create-stack.html)
4. Name the stack `token-cat-sync`. Paste **CreationKeyHash** into the matching parameter. Under **Configure stack options → Tags**, add the key `TokenCatRelay` with the exact stack name as its value, for example `token-cat-sync`. Review the resources and acknowledge IAM role creation and the serverless transform if prompted. The stack creates an HTTP API, one Lambda function, an execution role, a DynamoDB table and seven-day log retention. Use a deployment identity with permission to provision and tag these resources. No AWS credentials go into Token Cat.
5. After **CREATE_COMPLETE**, copy **Outputs → RelayUrl**. In the setup tab enter the URL without /v1, the private creation key if needed, and a device label. Only use a relay you control or trust. The creation key is sent to that relay over HTTPS. No domain registration, permanent server or public access to your laptop is required.
6. Review [optional relay monitoring](#optional-relay-monitoring) to set up alerts. Monitor API Gateway request counts, Lambda errors and DynamoDB consumption even if alerts are disabled.

## Update an existing relay and its tags

CloudFormation manages [stack tags](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-properties-resource-tags.html) separately from template resource tags. The template uses the stack name for resource tags and for the optional budget filter. Each relay needs its own stack name.

1. Select the existing stack in its original region. Choose **Update stack** and upload the new generated YAML. Keep the existing parameters, including **Use previous value** for `CreationKeyHash`.
2. Under **Configure stack options → Tags**, keep existing tags and set `TokenCatRelay` to the exact stack name. Review the change set. A tag-only upgrade from v0.5.1 should preserve the table, API, schedule, alarms and budget. Stop if AWS proposes a removal or replacement.
3. After **UPDATE_COMPLETE**, check the tag on the stack and its resources in AWS Resource Explorer. With monitoring and the budget enabled, expect 14 tagged resources plus the stack. Three Lambda permissions and one asynchronous invocation configuration have no separate tags. Verify **Outputs → HealthUrl** still returns `{"ok":true}`.

Alternatively, with Boto3 installed and AWS credentials configured for the intended account, run the following from the repository root to prepare an update. This command embeds the current relay code, preserves existing parameters and unrelated stack tags, and sets the stack tag automatically. Review the returned change set in CloudFormation and execute it there.

```sh
python -m relay.plan_update token-cat-sync --region us-east-1
```

In either workflow, [activate the cost allocation key](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/activating-tags.html) in Billing once it appears. AWS allows up to 24 hours for discovery and another 24 hours for reporting to refresh after activation. Some charges may lack resource-level cost allocation even on tagged resources.

## Optional relay monitoring

The v0.5.1 template adds a public `GET /health` check that reads a reserved DynamoDB key and returns only `{"ok":true}` on success. It never writes a mailbox or returns usage data. Updating the desktop app alone leaves AWS unchanged.

1. For an existing relay, follow the [console update steps](#update-an-existing-relay-and-its-tags) and change only the monitoring parameters below. Never enter the private creation key in CloudFormation. For a new relay, use the same monitoring parameters during creation.
2. Enter an operator address under `MonitoringEmail`. Leave `EnableCostWarning` false initially. Review the change set before applying it. Stop if AWS would replace the existing Mailboxes table or Gateway. Confirm the SNS subscription by email.
3. Open **Outputs → HealthUrl** and check for the success response. In CloudWatch, verify the availability and API error alarms after two five-minute periods. A scheduled Lambda probes the HTTPS endpoint every five minutes. Two failed or missing periods trigger the availability alarm. A server error in one five-minute period triggers the API alarm. SNS sends alarm and recovery messages. Neither alarm verifies peer delivery.
4. In **Billing and Cost Management → Cost allocation tags**, [activate the user-defined tag](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/activating-tags.html) `TokenCatRelay`. Allow time for the tag to appear and become active. Use a distinct stack name per relay to separate costs.
5. Update the same stack with `EnableCostWarning` set to true, retaining the email and key hash. In [AWS Budgets](https://console.aws.amazon.com/billing/home#/budgets), verify the budget named in **Outputs → RelayBudgetName**. It emails the operator when actual monthly unblended costs tagged with this stack name exceed **USD 2**. It is separate from any account-wide budget. Billing data can lag. Untagged costs, unsupported resources and earlier usage may be missing. Alerts do not cap spending.

Probes, alarms, notifications and logs may add charges beyond the polling estimate below. To remove the monitoring resources, set `EnableBudgetPause` and `EnableCostWarning` to false and clear `MonitoringEmail` in a stack update. This keeps the relay available.

## Automatic monthly pause

The relay operator can pause exchanges across all clients at the **monthly relay budget**, which defaults to USD 2.00. This option starts off. It uses the stack’s tagged unblended-cost budget, separately from any account or service-wide alarms. The default email warning triggers **above** USD 2. With the default budget the pause includes exactly USD 2.

1. Set up monitoring and verify the allocation tag and budget above. Confirm the budget covers the intended relay, including the DynamoDB mailbox table. Check actual billing coverage in Cost Explorer as charges appear. Tags alone cannot guarantee coverage.
2. Update the existing stack with the generated template. Retain the original key hash and operator email. Set `EnableCostWarning` and `EnableBudgetPause` to `true` and check `MonthlyBudgetUSD`. With monitoring and the cost warning already on, this command prepares a change set without executing it.

```sh
python -m relay.plan_update token-cat-sync --region us-east-1 --budget-pause
```

3. Review the change set in CloudFormation. Keep the existing table and gateway. The scheduled probe needs read access to that budget and read/write access to the reserved `budget` item only. After applying, check the probe logs, alarms and health URL. You can prepare an update with `--no-budget-pause` to disable enforcement. Devices that already saved the pause will wait until the scheduled reset.

Every five minutes, the existing probe reads [AWS Budgets monthly performance history](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_DescribeBudgetPerformanceHistory.html) for the current UTC month. In v0.7.2, if AWS omits the time unit or type from the report, the probe verifies the monthly cost budget using its definition. Once the reported actual reaches the threshold, the probe stores the next recovery time in DynamoDB. A later credit cannot lift that month’s pause. The relay declines new pairing and data exchanges with HTTP 402, `monthly_budget` and `resume_at` in Unix seconds. Health checks and authenticated link removal remain available. At recovery, the relay ignores expired markers even if DynamoDB has yet to delete them. The default is **00:00 UTC on the first of the month**. With the v0.7.1 relay and clients, the operator can set `RecoveryDelayMinutes` to 0, 15, 30 or 60 for future pauses. A prior month’s balance cannot pause the new month.

Updated desktops save the restart time, show it in local time and skip polling even after a restart or manual Refresh. They resume on the next active check after the boundary. During a network outage or server error, the app retries automatically at increasing intervals up to five minutes. Refresh can retry an outage. If the folder is also offline, each device continues recording locally. Keep both apps running again for pending batches and newly recorded events to catch up. Expired invitations must be created again. Existing links still have the 90-day inactivity limit described below.

**Charges can exceed the selected budget.** [AWS billing updates can be delayed](https://docs.aws.amazon.com/cost-management/latest/userguide/budgets-managing-costs.html). Missing or untagged usage may never appear in the budget. With no current amount the probe logs that reporting is pending and leaves the relay open. Probe errors feed the availability alarm. A pause reduces traffic, while storage, monitoring, revocations and incoming requests can still cost money. Older apps may keep polling during a pause. The optional check adds one small strongly consistent read per normal exchange and a scheduled check. It uses no paid Cost Explorer polling loop.

To verify rollover without changing a live budget, run `python -m pytest tests/test_relay_aws.py tests/test_sync.py` with the relay CI dependencies. Tests use synthetic usage, stubbed budgets and an in-process DynamoDB.

## Adjust the budgets

With v0.7.1, administrators can use the [AWS Cost Control Panel](aws-cost-panel.md) in the desktop cat menu. Enable it by setting `CostAdminRoleName` on the updated stack. Only the administrator needs AWS CLI v2. The dashboard retains personal controls and links to the AWS console.

- **Agent token limits** — Open **Dashboard → Budgets & alerts**, choose **Edit budget** on an agent row and change the daily, weekly or monthly period, token limit and warning percentage. **Save changes** updates the existing allowance. **Cancel** discards your edits. Recorded usage stays intact.
- **Personal cost alerts** — Change the USD fields under **Personal spending & usage alerts** and choose **Save alerts**. Billed API charges and estimated equivalents have independent limits. Zero disables a personal alert.
- **Shared relay pause** — The operator opens the existing [CloudFormation stack](https://console.aws.amazon.com/cloudformation/home), chooses **Update stack** with the current deployed template (v0.7.0 or later) and edits `MonthlyBudgetUSD`. Keep the key hash and other parameters. Use at least USD 0.01. To disable the pause, use `EnableBudgetPause=false`. Review and apply the change set, then verify the amount in [AWS Budgets](https://console.aws.amazon.com/billing/home#/budgets). To prepare the same change from the repository, run `python -m relay.plan_update token-cat-sync --region us-east-1 --monthly-budget-usd 2.50` with your stack, region and desired amount.
- **Email warnings** — In AWS Budgets, select the intended budget, choose **Edit** and review the notification threshold separately. The relay email starts at an absolute USD 2. Changing the budget amount alone leaves that warning unchanged. AWS [requires replacement](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-budgets-budget.html) for CloudFormation changes to `NotificationsWithSubscribers`. Preserve any manual notification edits when planning future stack updates. Account-wide and DynamoDB budgets are separate.

The probe compares reported actual cost with the AWS budget amount for the current UTC month. If the monthly report omits the budgeted amount, the probe reads the budget limit directly. A lower amount can pause sharing on the next check once AWS reports it. Raising a limit during an active pause keeps this month paused until rollover. Paired clients cannot alter the operator’s AWS settings.

### Monthly estimate in US East (N. Virginia)

Two devices checking one link every 30 seconds for 30 days make approximately 172,800 polls. Representative list-price calculation before tax and credits, assuming 256 MB Lambda memory and 100 ms average execution time:

| Item | Approximate cost |
|---|---:|
| [API Gateway HTTP API](https://aws.amazon.com/api-gateway/pricing/) at $1 per million requests | $0.173 |
| [Lambda](https://aws.amazon.com/lambda/pricing/) requests and compute | $0.107 |
| [DynamoDB](https://aws.amazon.com/dynamodb/pricing/) one strongly consistent 4 KB read per poll | $0.022 |
| Idle polling subtotal | $0.302 |

Allow roughly **$0.30–$1/month** for a lightly used pair. This is a planning estimate. Size-dependent reads, conditional writes, retries, queued reports, logs, transfer, S3 template storage, additional pairs, regional prices and unwanted requests can raise the bill. A full mailbox consumes more read units. Eligible free usage can reduce it. A private relay has a public HTTPS endpoint. Unauthenticated requests also incur charges. Keep the creation key private.

## Connect the laptops

1. The host chooses **Create invitation** and privately sends the invitation to the other person. Paste it in Token Cat, rather than opening it as a website. Do not put it in a shared folder or issue. Invitations expire in ten minutes and work once.
2. On the other laptop choose **Sharing & sync… → Token Cat Sync → Open Global usage → Join with invitation**. Enter a different device label. Check the displayed relay address before requesting pairing.
3. Each side independently chooses whether to include history. The default cutoff is when that device starts pairing. Compare all words and digits over a separate trusted channel. Approve on both screens only if they match. Cancel on any mismatch.
4. Keep both apps running while the first batches arrive. Look for **Linked**, last relay check, pending batches, report update times and any warnings. A relay link sends earlier records only when the sender chooses to include history. The optional folder backup has its own full-history consent. A device does not forward peer reports.
5. Under **Global usage** select a device or **All linked devices**. Choose the same reporting timezone on both devices under **Codex account & sources…** for comparable date boundaries. Each device has its own personal widget and ledger.

## Privacy and recovery

- Each pair has independent PyNaCl Box keys. Out-of-band verification binds both public keys and the link ID. Approval, reports and acknowledgements are encrypted and authenticated. A report contains a label, pseudonymous event and session references, event timestamps, token counts and available API-equivalent estimates. Prompts, replies, paths, account credentials and complete ledgers stay off the relay. The relay sees public keys, link IDs, network and timing metadata, ciphertext sizes and sequence numbers. Device labels are self-chosen. This design has not undergone independent security review.
- The private link configuration is encrypted locally with a key protected by Windows DPAPI or macOS Keychain. The local sync cache includes readable usage records, like the personal ledger. Protect the OS account and local backups. Never share sync.db, sync.vault, sources.json or the tracker data directory.
- The relay holds at most four batches per direction with up to 128 events per batch. Acknowledged batches are removed. A packet expires after seven days and an open link after 90 days without activity. Access expiry is checked on requests. Expired packets are pruned on contact. [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html) may take additional days to physically remove expired link items. The sender retains unacknowledged batches locally and retries after reconnect. Longer backlogs require both devices to reconnect. Polling is periodic, so figures can lag.
- The combined view counts matching IDs once. Conflicting counts are excluded and shown with both versions. If only estimates disagree, tokens count once and pricing remains unknown. Personal history never changes because a peer sent different data.
- **Disconnect** deletes local peer rows and drops that link’s private key. Wait for removal to complete online before changing modes or quitting. An offline removal retries when Sync runs again. The relay deletes the mailbox and the other app clears the link on contact. Previous copies and backups cannot be recalled. To rotate keys, disconnect and pair again. Switching to local-only mode pauses both methods and keeps settings. On resume, activity from the pause can be sent.
- If the creation key leaks, update the CloudFormation parameter with a newly generated hash. This disables the old key for new links. Disconnect and re-pair affected devices separately. For teardown, disconnect devices and delete the stack. This deletes the relay table. Check for retained resources and uploaded template files. Your personal usage.db remains on each device.

## Alternative self-hosting

A Linux host with Python 3.13 can run the same protocol with SQLite. Install the root requirements, provide a private writable directory for RELAY_DB and set RELAY_CREATE_KEY to a random secret of at least 32 characters through a service secret store. Run `python -m uvicorn relay.server:factory --factory --host 127.0.0.1 --port 8088 --no-access-log` from the repository root. Expose only POST /v1 through a trusted HTTPS reverse proxy on port 443. Limit requests to 42 KB, throttle traffic and disable request body and authorization logging. Keep the tracker itself on loopback. The default local relay limit is 32 pairs. Use a dedicated hostname with a valid certificate and no path prefix.
