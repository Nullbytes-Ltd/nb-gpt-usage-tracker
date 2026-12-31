"""Relay administration over a named AWS CLI v2 profile. Never exposed by the tracker API."""

import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


class ControlError(Exception):
    """Only these sanitized messages may reach the UI."""


def require(condition, message):
    if not condition:
        raise ControlError(message)


def usd(value):
    try:
        n = Decimal(str(value))
        if n.is_finite() and n >= Decimal("0.01") and n == n.quantize(Decimal("0.01")):
            return format(n, ".2f")
    except InvalidOperation:
        pass
    raise ControlError("Enter a positive USD amount in whole cents.")


@dataclass(frozen=True)
class Target:
    profile: str
    account: str
    region: str
    stack: str
    account_budget: str = ""
    dynamo_budget: str = ""

    def __post_init__(self):
        for value, pattern, message in [
            (
                self.profile,
                r"[a-zA-Z0-9_][a-zA-Z0-9_.@+=-]{0,127}",
                "Choose a named AWS CLI profile.",
            ),
            (self.account, r"[0-9]{12}", "Enter the 12-digit AWS account ID."),
            (
                self.region,
                r"[a-z]{2}-[a-z]+-[0-9]+",
                "Enter a commercial AWS region, for example us-east-1.",
            ),
            (
                self.stack,
                r"[A-Za-z][A-Za-z0-9-]{0,127}",
                "Check the CloudFormation stack name.",
            ),
        ]:
            require(re.fullmatch(pattern, value), message)
        for name in (self.account_budget, self.dynamo_budget):
            require(
                not name or (name.isprintable() and len(name) <= 100),
                "Check the optional budget name.",
            )
        require(
            not self.account_budget or self.account_budget != self.dynamo_budget,
            "Use distinct names for the account and DynamoDB budgets.",
        )


class AwsCli:
    def __init__(self, target):
        self.target = target
        # The GUI on macOS has a minimal PATH. Never run a binary from the
        # working directory, a shared folder or a path supplied by a peer.
        paths = (
            [
                Path(os.environ.get("ProgramFiles", r"C:\Program Files"))
                / "Amazon/AWSCLIV2/aws.exe"
            ]
            if sys.platform == "win32"
            else [
                Path("/usr/local/bin/aws"),
                Path("/opt/homebrew/bin/aws"),
                Path("/usr/bin/aws"),
            ]
        )
        self.binary = next((p for p in paths if p.is_absolute() and p.is_file()), None)
        require(
            self.binary,
            "Install AWS CLI v2 on the administrator computer and sign in to a named profile.",
        )

    def __call__(self, service, action, **params):
        region = (
            "us-east-1"
            if service in ("budgets", "ce", "billing", "iam")
            else self.target.region
        )
        env = {k: v for k, v in os.environ.items() if not k.startswith("AWS_")}
        env.update(
            PYINSTALLER_RESET_ENVIRONMENT="1",
            AWS_IGNORE_CONFIGURED_ENDPOINT_URLS="true",
            AWS_EC2_METADATA_DISABLED="true",
            AWS_RETRY_MODE="standard",
            AWS_MAX_ATTEMPTS="1" if service == "ce" else "2",
            AWS_CLI_FILE_ENCODING="UTF-8",
            AWS_PAGER="",
            AWS_CLI_AUTO_PROMPT="off",
        )
        # CLI input can contain an operator address. Keep it off process listings.
        with TemporaryDirectory() as folder:
            payload = Path(folder) / "request.json"
            with payload.open("x", encoding="utf-8") as file:
                payload.chmod(0o600)
                json.dump(params, file)
            try:
                result = subprocess.run(
                    [
                        str(self.binary),
                        service,
                        action,
                        "--profile",
                        self.target.profile,
                        "--region",
                        region,
                        "--output",
                        "json",
                        "--no-cli-pager",
                        "--no-cli-auto-prompt",
                        "--no-paginate",
                        "--cli-input-json",
                        "file://" + str(payload),
                    ],
                    capture_output=True,
                    stdin=subprocess.DEVNULL,
                    timeout=35,
                    env=env,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except (OSError, subprocess.TimeoutExpired):
                raise ControlError(
                    "AWS CLI unavailable or timed out. Refresh to verify before retrying."
                ) from None
        if result.returncode:
            raise ControlError(
                f"AWS {service} {action} failed. Check your CLI sign-in and IAM permissions, then refresh."
            )
        try:
            return json.loads(result.stdout or b"{}")
        except ValueError:
            raise ControlError(
                "The AWS CLI response was unreadable. Refresh to verify."
            ) from None


def normalize_alert(item):
    return {
        k: item[k]
        for k in (
            "NotificationType",
            "ComparisonOperator",
            "ThresholdType",
            "Threshold",
        )
    }


def scope_matches(budget, kind, stack):
    if budget.get("BillingViewArn"):
        return False
    expr = budget.get("FilterExpression") or {}
    filters = budget.get("CostFilters") or {}
    if kind == "Relay":
        tag = expr.get("Tags", {})
        return (
            set(expr) == {"Tags"}
            and tag.get("Key") == "TokenCatRelay"
            and tag.get("Values") == [stack]
            and tag.get("MatchOptions", ["EQUALS"]) == ["EQUALS"]
            and not filters
            and budget.get("Metrics") == ["UnblendedCost"]
        )
    if kind == "Account":
        return not expr and not filters
    services = (["Amazon DynamoDB"], ["DynamoDB"])
    if not expr:
        return set(filters) == {"Service"} and filters["Service"] in services
    dimension = expr.get("Dimensions", {})
    return (
        set(expr) == {"Dimensions"}
        and not filters
        and dimension.get("Key") == "SERVICE"
        and dimension.get("Values") in services
        and dimension.get("MatchOptions", ["EQUALS"]) == ["EQUALS"]
    )


def month_cost(rows, now):
    start = now.astimezone(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    for row in rows:
        date = datetime.fromisoformat(row["TimePeriod"]["Start"])
        actual = row.get("ActualAmount") or {}
        if date == start and actual.get("Unit") == "USD":
            cost = Decimal(actual["Amount"])
            if cost.is_finite():
                return cost
    return None


def active_folder(local):
    if not local.sharing:
        return "Backup off" if local.sync else "Local only"
    folder = local.sharing.result
    mode = "Backup" if local.sync else "Folder only"
    count = len(folder["peers"])
    return f"{mode} · {folder['state']} · {count} remote report" + (
        "" if count == 1 else "s"
    )


@dataclass(frozen=True)
class Policy:
    amount: str
    enabled: bool
    delay: int

    def parameters(self):
        require(
            type(self.enabled) is bool
            and type(self.delay) is int
            and self.delay in (0, 15, 30, 60),
            "Check the pause and recovery settings.",
        )
        return {
            "MonthlyBudgetUSD": usd(self.amount),
            "EnableBudgetPause": str(self.enabled).lower(),
            "RecoveryDelayMinutes": str(self.delay),
        }


@dataclass
class Snapshot:
    stack_id: str
    revision: str
    principal: str
    role: str
    parameters: tuple
    policy: Policy
    names: dict
    budgets: dict
    status: dict
    checked: datetime


class Control:
    def __init__(self, target, call=None):
        self.target = target
        self.call = call or AwsCli(target)

    def verify(self, prior=None):
        t = self.target
        who = self.call("sts", "get-caller-identity")
        role = re.fullmatch(
            rf"arn:aws:sts::{t.account}:assumed-role/([\w+=,.@-]+)/[^/]+",
            who.get("Arn", ""),
        )
        require(
            who.get("Account") == t.account and role,
            "Use a signed-in role in the specified account. Root and IAM user sessions cannot connect.",
        )
        stack = self.call("cloudformation", "describe-stacks", StackName=t.stack)[
            "Stacks"
        ][0]
        sid = stack["StackId"]
        require(
            sid.startswith(
                f"arn:aws:cloudformation:{t.region}:{t.account}:stack/{t.stack}/"
            )
            and stack.get("StackName") == t.stack
            and any(
                tag["Key"] == "TokenCatRelay" and tag["Value"] == t.stack
                for tag in stack.get("Tags", [])
            ),
            "Check the region, stack and TokenCatRelay tag.",
        )
        params = {
            p["ParameterKey"]: p.get("ParameterValue") for p in stack["Parameters"]
        }
        require(
            params.get("CostAdminRoleName") == role[1],
            "Access restricted. Set CostAdminRoleName on the relay to the authorized IAM role.",
        )
        require(
            stack["StackStatus"]
            in ("CREATE_COMPLETE", "UPDATE_COMPLETE", "UPDATE_ROLLBACK_COMPLETE"),
            "The stack is busy or needs attention. Check CloudFormation and refresh.",
        )
        outputs = {o["OutputKey"]: o["OutputValue"] for o in stack["Outputs"]}
        name = outputs.get("RelayBudgetName")
        require(
            params.get("EnableCostWarning") == "true"
            and name == f"{t.stack}-relay-{t.region}"
            and "HealthUrl" in outputs
            and "RelayUrl" in outputs
            and "RecoveryDelayMinutes" in params,
            "Enable monitoring and the cost warning on the Token Cat stack first.",
        )
        names = {"Relay": name}
        if t.account_budget:
            names["Account"] = t.account_budget
        if t.dynamo_budget:
            names["DynamoDB"] = t.dynamo_budget
        require(
            len(set(names.values())) == len(names),
            "Choose separate AWS budgets for each scope.",
        )
        policy = Policy(
            usd(params["MonthlyBudgetUSD"]),
            params["EnableBudgetPause"] == "true",
            int(params["RecoveryDelayMinutes"]),
        )
        policy.parameters()
        revision = stack.get("LastUpdatedTime") or stack["CreationTime"]
        view = Snapshot(
            sid,
            revision,
            who["UserId"],
            role[1],
            tuple(sorted(params)),
            policy,
            names,
            {},
            {},
            datetime.now(UTC),
        )
        if prior:
            require(
                (view.stack_id, view.principal, view.revision, view.policy, view.names)
                == (
                    prior.stack_id,
                    prior.principal,
                    prior.revision,
                    prior.policy,
                    prior.names,
                ),
                "The identity or stack changed. Refresh before editing.",
            )
        return view

    def billing(self, action, name, **kwargs):
        return self.call(
            "budgets", action, AccountId=self.target.account, BudgetName=name, **kwargs
        )

    def budget(self, view, kind):
        name = view.names[kind]
        b = self.billing("describe-budget", name)["Budget"]
        require(
            b["BudgetName"] == name
            and b["BudgetType"] == "COST"
            and b["TimeUnit"] == "MONTHLY"
            and b.get("BudgetLimit", {}).get("Unit") == "USD"
            and not any(
                b.get(k)
                for k in (
                    "PlannedBudgetLimits",
                    "AutoAdjustData",
                    "BudgetLimitDimensions",
                    "SpendAttributions",
                )
            )
            and scope_matches(b, kind, self.target.stack),
            f"{kind} budget scope does not match. Check its filters, type and currency.",
        )
        usd(b["BudgetLimit"]["Amount"])
        return {
            key: value
            for key, value in b.items()
            if key
            not in (
                "CalculatedSpend",
                "LastUpdatedTime",
                "HealthStatus",
                "SpendSummary",
            )
        }

    def alerts(self, name):
        response = self.billing("describe-notifications-for-budget", name)
        require(
            not response.get("NextToken"), "Review additional warnings in AWS Budgets."
        )
        warnings = []
        for item in response["Notifications"]:
            if item.get("ThresholdType") not in ("ABSOLUTE_VALUE", "PERCENTAGE"):
                continue
            alert = normalize_alert(item)
            contacts = self.billing(
                "describe-subscribers-for-notification", name, Notification=alert
            )
            emails = [
                s["Address"]
                for s in contacts["Subscribers"]
                if s["SubscriptionType"] == "EMAIL"
            ]
            if (
                emails
                and len(emails) == len(contacts["Subscribers"])
                and not contacts.get("NextToken")
            ):
                warnings.append((alert, sorted(emails)))
        return warnings

    def read_budget(self, view, kind):
        config = self.budget(view, kind)
        name = view.names[kind]
        record = {
            "config": config,
            "limit": usd(config["BudgetLimit"]["Amount"]),
            "actual": None,
            "alerts": None,
        }
        try:
            rows = self.billing(
                "describe-budget-performance-history", name, MaxResults=100
            )["BudgetPerformanceHistory"]
            # AWS may omit TimeUnit in history. budget() has already checked
            # this exact budget's definition and monthly USD cost scope.
            if (
                rows.get("BudgetName") == name
                and rows.get("TimeUnit", config["TimeUnit"]) == "MONTHLY"
                and rows.get("BudgetType", config["BudgetType"]) == "COST"
            ):
                record["actual"] = month_cost(
                    rows.get("BudgetedAndActualAmountsList", []), view.checked
                )
        except (ControlError, KeyError, ValueError, InvalidOperation):
            pass
        try:
            record["alerts"] = self.alerts(name)
        except (ControlError, KeyError):
            pass
        return record

    def monitor(self, view):
        data = view.status
        try:
            stack = self.call(
                "cloudformation", "list-stack-resources", StackName=view.stack_id
            )
            resources = {
                r["LogicalResourceId"]: r["PhysicalResourceId"]
                for r in stack["StackResourceSummaries"]
            }
            table = resources["Mailboxes"]
            alarms = [resources[k] for k in ("AvailabilityAlarm", "ApiErrors")]
        except (ControlError, KeyError):
            return
        try:
            state = self.call("cloudwatch", "describe-alarms", AlarmNames=alarms)
            for alarm in state["MetricAlarms"]:
                if alarm["AlarmName"] in alarms:
                    label = ("Probe", "API errors")[alarms.index(alarm["AlarmName"])]
                    data[label] = alarm["StateValue"] + (
                        ""
                        if alarm["ActionsEnabled"] and alarm.get("AlarmActions")
                        else " · notifications off"
                    )
        except (ControlError, KeyError):
            pass
        if not view.policy.enabled:
            data["Gate"] = "Warning only"
        else:
            try:
                entry = self.call(
                    "dynamodb",
                    "get-item",
                    TableName=table,
                    Key={"id": {"S": "budget"}},
                    ProjectionExpression="#exp",
                    ExpressionAttributeNames={"#exp": "expires"},
                    ConsistentRead=True,
                )
                until = int(entry["Item"]["expires"]["N"]) if "Item" in entry else 0
                data["Gate"] = (
                    "Paused until "
                    + datetime.fromtimestamp(until, UTC).strftime("%d %b %H:%M UTC")
                    if until > view.checked.timestamp()
                    else "Open · pause enabled"
                )
            except (ControlError, KeyError, ValueError, OverflowError, OSError):
                pass
        for label, metric in (
            ("Reads", "ConsumedReadCapacityUnits"),
            ("Writes", "ConsumedWriteCapacityUnits"),
        ):
            try:
                result = self.call(
                    "cloudwatch",
                    "get-metric-statistics",
                    Namespace="AWS/DynamoDB",
                    MetricName=metric,
                    Dimensions=[{"Name": "TableName", "Value": table}],
                    Statistics=["Sum"],
                    Period=86400,
                    StartTime=view.checked.replace(
                        day=1, hour=0, minute=0, second=0, microsecond=0
                    ).isoformat(),
                    EndTime=view.checked.isoformat(),
                )
                if result["Datapoints"]:
                    data[label] = sum(row["Sum"] for row in result["Datapoints"])
            except (ControlError, KeyError):
                pass

    def refresh(self):
        view = self.verify()
        for kind in view.names:
            try:
                view.budgets[kind] = self.read_budget(view, kind)
            except ControlError as error:
                if kind == "Relay":
                    raise
                view.status[kind] = str(error)
        self.monitor(view)
        return view

    def unchanged(self, view, kind):
        self.verify(view)
        prior = view.budgets[kind]
        require(
            prior["config"] == self.budget(view, kind),
            "This budget changed. Refresh and review it again.",
        )
        return prior

    def update_limit(self, view, kind, value):
        require(
            kind in ("Account", "DynamoDB"), "Use relay settings for the shared budget."
        )
        value = usd(value)
        prior = self.unchanged(view, kind)
        require(value != prior["limit"], "Enter a different budget amount.")
        cfg = dict(prior["config"], BudgetLimit={"Unit": "USD", "Amount": value})
        self.call(
            "budgets", "update-budget", AccountId=self.target.account, NewBudget=cfg
        )
        saved = self.budget(view, kind)
        require(
            usd(saved["BudgetLimit"]["Amount"]) == value,
            "Budget update sent. Refresh to confirm the amount.",
        )

    def update_alert(self, view, kind, index, threshold):
        require(kind in view.names, "Unknown budget.")
        alerts = self.unchanged(view, kind)["alerts"]
        name = view.names[kind]
        require(
            alerts and self.alerts(name) == alerts,
            "Email warnings changed. Refresh before editing.",
        )
        old, emails = alerts[index]
        new = dict(old, Threshold=float(usd(threshold)))
        require(
            Decimal(str(new["Threshold"])) == Decimal(str(threshold)) and new != old,
            "Enter a different warning threshold in whole cents or hundredths of a percent.",
        )
        self.billing(
            "update-notification", name, OldNotification=old, NewNotification=new
        )
        require(
            (new, emails) in self.alerts(name),
            "Warning update sent. Refresh to verify the threshold and recipients.",
        )

    def review(self, view, policy):
        record = self.unchanged(view, "Relay")
        require(
            record["limit"] == view.policy.amount,
            "Relay budget differs from the stack. Reconcile it in AWS first.",
        )
        require(policy != view.policy, "No relay settings changed.")
        changes = policy.parameters()
        params = [
            {
                "ParameterKey": k,
                **(
                    {"ParameterValue": changes[k]}
                    if k in changes
                    else {"UsePreviousValue": True}
                ),
            }
            for k in view.parameters
        ]
        response = self.call(
            "cloudformation",
            "create-change-set",
            StackName=view.stack_id,
            UsePreviousTemplate=True,
            ChangeSetName="token-cat-controls-" + uuid4().hex,
            ChangeSetType="UPDATE",
            Parameters=params,
            Capabilities=["CAPABILITY_IAM"],
        )
        identifier = response["Id"]
        require(
            response["StackId"] == view.stack_id,
            "Unexpected change set target. Check CloudFormation.",
        )
        for _ in range(25):
            plan = self.describe(view, identifier)
            if plan["Status"] not in ("CREATE_PENDING", "CREATE_IN_PROGRESS"):
                return self.validate_plan(view, identifier, policy, plan)
            time.sleep(2)
        raise ControlError(
            "The change set is still being prepared. Review it in CloudFormation. Nothing was executed."
        )

    def describe(self, view, identifier):
        return self.call(
            "cloudformation",
            "describe-change-set",
            StackName=view.stack_id,
            ChangeSetName=identifier,
        )

    @staticmethod
    def validate_plan(view, identifier, policy, plan):
        require(
            plan.get("Status") == "CREATE_COMPLETE"
            and plan.get("ExecutionStatus") == "AVAILABLE"
            and plan["StackId"] == view.stack_id
            and plan["ChangeSetId"] == identifier
            and not plan.get("NextToken")
            and not plan.get("IncludeNestedStacks")
            and plan.get("Changes"),
            "No executable change set. Check the stack in CloudFormation.",
        )
        expected = policy.parameters()
        values = {
            x["ParameterKey"]: x.get("ParameterValue") for x in plan["Parameters"]
        }
        require(
            all(
                values.get(k) == v
                or (k == "MonthlyBudgetUSD" and usd(values.get(k)) == v)
                for k, v in expected.items()
            ),
            "The proposed settings differ from your request.",
        )
        allowed = {
            "RelayBudget": ("AWS::Budgets::Budget", "Budget"),
            "ProbeRole": ("AWS::IAM::Role", "Policies"),
            "Relay": ("AWS::Lambda::Function", "Environment"),
            "Probe": ("AWS::Lambda::Function", "Environment"),
        }
        affected = []
        for item in plan["Changes"]:
            r = item["ResourceChange"]
            name = r["LogicalResourceId"]
            require(
                name in allowed
                and r["ResourceType"] == allowed[name][0]
                and r["Action"] == "Modify"
                and r.get("Replacement") == "False"
                and r.get("Scope") == ["Properties"]
                and r.get("Details")
                and all(
                    d["Target"].get("Name") == allowed[name][1]
                    and d["Target"].get("RequiresRecreation") == "Never"
                    for d in r["Details"]
                ),
                "Unexpected changes or replacement. Nothing executed. Inspect CloudFormation.",
            )
            affected.append(name)
        return (identifier, tuple(sorted(affected)))

    def execute(self, view, policy, reviewed):
        self.unchanged(view, "Relay")
        identifier = reviewed[0]
        require(
            reviewed
            == self.validate_plan(
                view, identifier, policy, self.describe(view, identifier)
            ),
            "Change set changed. Review it in CloudFormation.",
        )
        self.call(
            "cloudformation",
            "execute-change-set",
            StackName=view.stack_id,
            ChangeSetName=identifier,
        )
        for _ in range(60):
            time.sleep(3)
            stack = self.call(
                "cloudformation", "describe-stacks", StackName=view.stack_id
            )["Stacks"][0]
            status = stack["StackStatus"]
            if status == "UPDATE_COMPLETE" and stack.get("ChangeSetId") == identifier:
                new = self.verify()
                require(
                    new.stack_id == view.stack_id
                    and new.policy == policy
                    and usd(self.budget(new, "Relay")["BudgetLimit"]["Amount"])
                    == usd(policy.amount),
                    "Stack updated. Refresh and verify the budget before making another change.",
                )
                return
            if "ROLLBACK" in status or "FAILED" in status:
                raise ControlError(
                    "AWS reported an update failure or rollback. Check CloudFormation."
                )
        raise ControlError(
            "Update sent. Check CloudFormation for completion before retrying."
        )
