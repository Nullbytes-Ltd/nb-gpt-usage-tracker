# Token Cat Sync · private relay setup

Choose **Sharing & sync…** in the Windows tray or macOS menu bar. Google Drive is the recommended first-run option. It uses your existing storage allowance and requires no AWS resources. **Just this computer** disables both transports. Use **Token Cat Sync** if you prefer a relay. Both laptops must use the same method.

## Device diagnostics

Open **Global usage** on the built-in tracker. **Simulate second device** exercises the same reconciliation logic on synthetic data in memory. Expect 120 tokens, one duplicate ignored and one conflict excluded. The simulation makes no relay requests and saves no records. Successful simulation checks reconciliation only. Confirm real delivery by checking the peer receipts on both computers after pairing.

Device diagnostics reports the most recent report time, number of events received before merging, days without measurements between the first and last UTC activity dates, duplicates, conflicting IDs and price disagreements. A day without records may simply be an idle day. Select **Export diagnostics** to download a JSON summary containing only schema and application versions, counts and report presence. No device labels, identifiers, times, usage totals, addresses or credentials are included.

Version hints are self-reported. Desktop v0.6.0 includes its version inside the encrypted device label when the combined length fits the existing 36-character limit. Older clients may show the suffix. Folder reports reflect publication time. Relay versions reflect pairing time, so previously paired devices and long labels can show an unknown version. Existing links remain usable.

## Host an AWS relay once

One person operates the relay. The other person only needs Token Cat and an invitation. The included template is intended for a private deployment. No shared public relay is included.

1. Choose **Token Cat Sync → Open Global usage → Link a device**. Expand **Setting up a new AWS relay?** and click **Generate a creation key**. Save the private creation key securely. It lets its holder create new links and incur usage charges. Copy only **CreationKeyHash** into AWS. Leave the setup tab open.
2. Get `Token-Cat-Sync-AWS.yaml` from the CI artifact, or run `python relay/build_template.py Token-Cat-Sync-AWS.yaml` from the repository. The generated file embeds the Lambda code. The source template in the relay folder is incomplete on its own.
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

Probes, alarms, notifications and logs may add charges beyond the polling estimate below. To remove the monitoring resources, set `EnableCostWarning` to false and clear `MonitoringEmail` in a stack update. This keeps the relay available.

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
4. Keep both apps running while the first batches arrive. Look for **Linked**, last relay check, pending batches, report update times and any warnings. Existing folder history is sent only if each device opts in to share its own earlier records. A device does not forward peer reports.
5. Under **Global usage** select a device or **All linked devices**. Choose the same reporting timezone on both devices under **Codex account & sources…** for comparable date boundaries. Each device has its own personal widget and ledger.

## Privacy and recovery

- Each pair has independent PyNaCl Box keys. Out-of-band verification binds both public keys and the link ID. Approval, reports and acknowledgements are encrypted and authenticated. A report contains a label, pseudonymous event and session references, event timestamps, token counts and available API-equivalent estimates. Prompts, replies, paths, account credentials and complete ledgers stay off the relay. The relay sees public keys, link IDs, network and timing metadata, ciphertext sizes and sequence numbers. Device labels are self-chosen. This design has not undergone independent security review.
- The private link configuration is encrypted locally with a key protected by Windows DPAPI or macOS Keychain. The local sync cache includes readable usage records, like the personal ledger. Protect the OS account and local backups. Never share sync.db, sync.vault, sources.json or the tracker data directory.
- The relay holds at most four batches per direction with up to 128 events per batch. Acknowledged batches are removed. A packet expires after seven days and an open link after 90 days without activity. Access expiry is checked on requests. Expired packets are pruned on contact. [DynamoDB TTL](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/TTL.html) may take additional days to physically remove expired link items. The sender retains unacknowledged batches locally and retries after reconnect. Longer backlogs require both devices to reconnect. Polling is periodic, so figures can lag.
- The combined view counts matching IDs once. Conflicting counts are excluded and shown with both versions. If only estimates disagree, tokens count once and pricing remains unknown. Personal history never changes because a peer sent different data.
- **Disconnect** deletes local peer rows and drops that link’s private key. Wait for removal to complete online before changing modes or quitting. An offline removal retries when Sync runs again. The relay deletes the mailbox and the other app clears the link on contact. Previous copies and backups cannot be recalled. To rotate keys, disconnect and pair again. Switching modes alone pauses sharing and keeps settings. On resume, activity from the pause can be sent.
- If the creation key leaks, update the CloudFormation parameter with a newly generated hash. This disables the old key for new links. Disconnect and re-pair affected devices separately. For teardown, disconnect devices and delete the stack. This deletes the relay table. Check for retained resources and uploaded template files. Your personal usage.db remains on each device.

## Alternative self-hosting

A Linux host with Python 3.13 can run the same protocol with SQLite. Install the root requirements, provide a private writable directory for RELAY_DB and set RELAY_CREATE_KEY to a random secret of at least 32 characters through a service secret store. Run `python -m uvicorn relay.server:factory --factory --host 127.0.0.1 --port 8088 --no-access-log` from the repository root. Expose only POST /v1 through a trusted HTTPS reverse proxy on port 443. Limit requests to 42 KB, throttle traffic and disable request body and authorization logging. Keep the tracker itself on loopback. The default local relay limit is 32 pairs. Use a dedicated hostname with a valid certificate and no path prefix.
