# AWS Cost Control Panel

Use the cat menu on Windows 11 or macOS to review your Token Cat Sync relay and its AWS budgets. Only the relay administrator needs this setup. Everyone else can use local tracking, Google Drive, or an invitation to Sync as usual.

![Sample AWS Cost Control Panel showing monthly relay, account and DynamoDB spend, relay health, capacity units, automatic pause and folder status](screenshots/aws-cost-panel.png)

*Both screenshots use sample data. The account and DynamoDB cards are optional. The three budgets can include the same charges. Never add them together.*

## Enable an administrator

1. Install [AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) in its standard location on the administrator computer. Use a trusted, named profile that assumes a dedicated role in the relay account. For [IAM Identity Center](https://docs.aws.amazon.com/cli/latest/userguide/cli-configure-sso.html), run the first command once, then sign in and check the identity.

   ```sh
   aws configure sso --profile relay-admin
   aws sso login --profile relay-admin
   aws sts get-caller-identity --profile relay-admin --query Arn --output text
   ```

2. Check the 12-digit account against your deployment records. In an ARN ending in `assumed-role/ExampleOperator/person`, the exact role name is `ExampleOperator`. Include the full generated suffix for an Identity Center role. The panel rejects direct IAM users and root sessions.
3. Have the stack owner [update the existing relay](sync.md#update-an-existing-relay-and-its-tags) with the **generated** [v0.7.2 template](https://github.com/Nullbytes-Ltd/token-cat/releases/download/v0.7.2/Token-Cat-Sync-AWS.yaml). Keep the existing key hash, tags and monitoring address. Confirm [monitoring, billing tag activation and cost warning](sync.md#optional-relay-monitoring) with `EnableCostWarning=true` and the stack tag `TokenCatRelay` set to the stack name. Set `CostAdminRoleName` to the verified role name. Leaving it blank disables panel access. This setting grants no AWS permissions.
4. Review the change set in CloudFormation before applying it. Stop if AWS would replace or remove existing resources. Verify the budget and health URL in the stack outputs. For an existing monitored stack, the deployment operator can prepare that same update from the repository with Boto3 and their deployment profile active.

   ```sh
   python -m relay.plan_update token-cat-sync --region us-east-1 --cost-admin-role ExampleOperator
   ```

   Substitute your stack, region and role. This command prepares a change set and preserves the existing pause setting. Execute the reviewed change set in CloudFormation. To withdraw panel access later, clear the parameter in CloudFormation and revoke the role's AWS access as appropriate.

## Connect from Token Cat

1. In standalone mode, right-click the cat in the Windows system tray or click the macOS menu bar cat. Choose **AWS Cost Control Panel**.
2. Enter the profile name, expected account ID, stack region and stack name. Optional fields take the exact names of existing monthly USD budgets for the whole account or the DynamoDB service. Leave both blank for relay-only access.
3. Select **Verify role and load costs**. Check the account suffix, region and stack at the top and the verified role on **Overview**. **Refresh** fetches a new snapshot on demand. Standard AWS request charges may apply.

![Example connection fields in the desktop app with a fictional account and role profile](screenshots/aws-cost-connect.png)

The optional **Remember** setting stores these names, region and account ID in local OS settings after verification. To clear them, disconnect, uncheck **Remember** and verify again. **Disconnect** locks the panel. Your AWS CLI session follows its own sign-in lifetime. The app uses that profile locally. Never paste passwords, access keys or the relay creation key into the panel. No browser dashboard, pairing code or folder report grants AWS access.

## Understand the readings

- **Monthly spend** uses the [AWS Budgets history](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_DescribeBudgetPerformanceHistory.html) entry dated to the current UTC month. If history omits the time unit, Token Cat checks the definition of the same budget. Conflicting periods, missing amounts and missing metrics show as unavailable. AWS billing can lag. Verify tag coverage separately in Cost Explorer. The relay card includes only the tagged charges AWS attributes to this stack.
- **Relay probe** and **API errors** show the two CloudWatch alarm states. An OK alarm cannot confirm delivery to a paired computer. Change alarm thresholds and SNS settings in CloudWatch.
- **DynamoDB** read and write units sum [CloudWatch capacity measurements](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/metrics-dimensions.html) for the mailbox table this month. They measure activity. The optional service budget covers DynamoDB across the account. It can include other tables.
- **Monthly pause** checks the reserved pause record when enabled. **Google Drive / synced folder** reports local folder status and remote report count. [Enable folder backup](sync.md#keep-a-google-drive-backup-with-sync) on each computer separately.

## Make a change

| Control | Effect |
|---|---|
| **Budget settings → Relay** | Set the monthly USD limit, enable automatic pause, and choose recovery on day one at 00:00, 00:15, 00:30 or 01:00 UTC. Upgrade both clients before choosing a delayed recovery. |
| **Budget settings → Account or DynamoDB** | Change a verified existing fixed monthly spending limit. These budgets cannot pause Sync. The panel excludes custom billing views, auto-adjusted budgets and mismatched filters. |
| **Email warnings** | Change the dollar amount or percentage of an existing email-only rule. The comparison, actual or forecast basis and recipients stay the same. Add recipients or manage mixed SNS rules in AWS Budgets. |

For relay settings, **Review budget changes** asks to prepare a [CloudFormation change set](https://docs.aws.amazon.com/cli/latest/reference/cloudformation/create-change-set.html) using the existing template. Check the before and after values and affected resources. Applying it requires a second confirmation. Cancel leaves the unexecuted change set in CloudFormation for inspection or deletion. The panel rejects replacements, unexpected resource changes and stale plans.

Other budget and warning changes call [UpdateBudget](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_UpdateBudget.html) or [UpdateNotification](https://docs.aws.amazon.com/aws-cost-management/latest/APIReference/API_budgets_UpdateNotification.html) after confirmation. A fixed-dollar email rule stays independent of the pause limit. Percentage rules follow the budget amount. Check manual notification changes during future template upgrades because CloudFormation [can replace the budget](https://docs.aws.amazon.com/AWSCloudFormation/latest/TemplateReference/aws-resource-budgets-budget.html) when its notification configuration changes.

**Charges can exceed the limit.** A scheduled check pauses exchanges when AWS reports that the relay reached its limit. Untagged or delayed charges, storage and monitoring can still increase the bill. Raising the limit or changing the recovery time leaves an existing pause in place. Clients that already saved a retry time retain it. See [monthly pause behavior](sync.md#automatic-monthly-pause).

## Administrator permissions and troubleshooting

AWS IAM enforces authorization. Grant only the actions and resources the operator needs.

- For identity and stack verification, the profile must return a valid STS caller identity and allow `cloudformation:DescribeStacks` and `cloudformation:ListStackResources` on the intended stack.
- Allow [`budgets:ViewBudget`](https://docs.aws.amazon.com/service-authorization/latest/reference/list_awsbudgetservice.html) for the specific budget ARNs. Only an operator authorized to edit them should have `budgets:ModifyBudget`. This is a broader AWS permission than editing a single threshold.
- To see health and capacity, allow `cloudwatch:DescribeAlarms` and `cloudwatch:GetMetricStatistics`. For pause status, restrict `dynamodb:GetItem` to the mailbox table with [`ForAllValues:StringEquals` on `dynamodb:LeadingKeys`](https://docs.aws.amazon.com/amazondynamodb/latest/developerguide/specifying-conditions.html) containing only `budget`. No table scan or access to paired reports is needed.
- For relay changes grant only trusted deployment operators `cloudformation:CreateChangeSet`, `cloudformation:DescribeChangeSet` and `cloudformation:ExecuteChangeSet` for the intended stack and its change sets. Scope the stack's execution permissions to the resources it manages. Keep a read-only role if the operator only needs monitoring.

If verification fails, check the CLI session, region, account, role name, permissions and stack version. Check optional budget names and remove them to isolate a scope mismatch. After a timeout or failed verification during a write, check the stack and budget in AWS before retrying. Refresh to confirm the saved state.
