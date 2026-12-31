"""Synthetic operator workflow. No AWS credentials, network or real budgets."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest

from desktop.aws_costs import (
    AwsCli,
    Control,
    ControlError,
    Policy,
    Target,
    active_folder,
    usd,
)

ACCOUNT = "123456789012"
STACK = "cats"
REGION = "us-east-1"
ARN = f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:stack/{STACK}/example"
ROLE = f"arn:aws:sts::{ACCOUNT}:assumed-role/RelayAdmin/test"
NAME = f"{STACK}-relay-{REGION}"
TARGET = Target("test", ACCOUNT, REGION, STACK, "all-services", "table-service")
PLAN = f"arn:aws:cloudformation:{REGION}:{ACCOUNT}:changeSet/test/abc"


class Cloud:
    def __init__(self):
        self.calls = []
        self.params = {
            "EnableCostWarning": "true",
            "CostAdminRoleName": "RelayAdmin",
            "MonthlyBudgetUSD": "2",
            "EnableBudgetPause": "true",
            "CreationKeyHash": "****",
            "RecoveryDelayMinutes": "0",
            "MonitoringEmail": "test@example.org",
        }
        self.caller = {"Arn": ROLE, "Account": ACCOUNT, "UserId": "opaque:test"}
        self.data = {}
        for name, amount in [
            (NAME, "2"),
            ("all-services", "50"),
            ("table-service", "0.5"),
        ]:
            self.data[name] = {
                "BudgetName": name,
                "TimeUnit": "MONTHLY",
                "BudgetType": "COST",
                "BudgetLimit": {"Amount": amount, "Unit": "USD"},
                "Metrics": ["UnblendedCost"],
                "CalculatedSpend": {"ActualSpend": {"Amount": "99", "Unit": "USD"}},
                "TimePeriod": {
                    "Start": "2026-01-01T00:00:00Z",
                    "End": "2040-01-01T00:00:00Z",
                },
            }
        self.data[NAME]["FilterExpression"] = {
            "Tags": {
                "Key": "TokenCatRelay",
                "Values": [STACK],
                "MatchOptions": ["EQUALS"],
            }
        }
        self.data["table-service"]["FilterExpression"] = {
            "Dimensions": {"Key": "SERVICE", "Values": ["Amazon DynamoDB"]}
        }
        self.notice = {
            "NotificationType": "ACTUAL",
            "ComparisonOperator": "GREATER_THAN",
            "ThresholdType": "ABSOLUTE_VALUE",
            "Threshold": 2,
        }
        self.email = "operator@example.org"
        self.revision = "start"
        self.stack_status = "UPDATE_COMPLETE"
        self.history = True
        self.change = {
            "LogicalResourceId": "RelayBudget",
            "ResourceType": "AWS::Budgets::Budget",
            "Action": "Modify",
            "Replacement": "False",
            "Scope": ["Properties"],
            "Details": [{"Target": {"Name": "Budget", "RequiresRecreation": "Never"}}],
        }
        self.services = None
        try:
            import botocore.session
        except ImportError:
            pass
        else:
            self.services = botocore.session.get_session()

    def __call__(self, svc, op, **p):
        if self.services:
            from botocore.validate import validate_parameters

            model = self.services.get_service_model(svc)
            action = next(
                s for s in model.operation_names if s.lower() == op.replace("-", "")
            )
            validate_parameters(p, model.operation_model(action).input_shape)
        self.calls.append((op, p))
        return deepcopy(self.reply(op, p))

    def reply(self, op, p):
        if op == "get-caller-identity":
            return self.caller
        if op == "describe-stacks":
            return {
                "Stacks": [
                    {
                        "StackId": ARN,
                        "StackName": STACK,
                        "StackStatus": self.stack_status,
                        "LastUpdatedTime": self.revision,
                        "ChangeSetId": PLAN,
                        "Tags": [{"Key": "TokenCatRelay", "Value": STACK}],
                        "Parameters": [
                            {"ParameterKey": k, "ParameterValue": v}
                            for k, v in self.params.items()
                        ],
                        "Outputs": [
                            {"OutputKey": k, "OutputValue": v}
                            for k, v in [
                                ("RelayBudgetName", NAME),
                                ("HealthUrl", "https://example.org/health"),
                                ("RelayUrl", "https://example.org"),
                            ]
                        ],
                    }
                ]
            }
        if op == "list-stack-resources":
            return {
                "StackResourceSummaries": [
                    {"LogicalResourceId": s, "PhysicalResourceId": s + "-id"}
                    for s in ("Mailboxes", "AvailabilityAlarm", "ApiErrors")
                ]
            }
        if op == "describe-budget":
            return {"Budget": self.data[p["BudgetName"]]}
        if op == "describe-budget-performance-history":
            current = datetime.now(UTC).replace(
                day=1, hour=0, minute=0, second=0, microsecond=0
            )
            rows = [
                {
                    "TimePeriod": {"Start": (current - timedelta(days=1)).isoformat()},
                    "ActualAmount": {"Amount": "99", "Unit": "USD"},
                }
            ]
            if self.history:
                rows.append(
                    {
                        "TimePeriod": {"Start": current.isoformat()},
                        "ActualAmount": {"Amount": "0.015", "Unit": "USD"},
                    }
                )
            return {
                "BudgetPerformanceHistory": {
                    "BudgetName": p["BudgetName"],
                    "TimeUnit": "MONTHLY",
                    "BudgetedAndActualAmountsList": rows,
                }
            }
        if op == "describe-notifications-for-budget":
            return {"Notifications": [dict(self.notice, NotificationState="OK")]}
        if op == "describe-subscribers-for-notification":
            return {
                "Subscribers": [{"SubscriptionType": "EMAIL", "Address": self.email}]
            }
        if op == "describe-alarms":
            return {
                "MetricAlarms": [
                    {
                        "AlarmName": n,
                        "AlarmActions": ["example"],
                        "ActionsEnabled": True,
                        "StateValue": "OK",
                    }
                    for n in p["AlarmNames"]
                ]
            }
        if op == "get-item":
            assert (
                p["Key"] == {"id": {"S": "budget"}} and p["TableName"] == "Mailboxes-id"
            )
            return {"Item": {"expires": {"N": "4086134400"}}}
        if op == "get-metric-statistics":
            assert p["Dimensions"] == [{"Name": "TableName", "Value": "Mailboxes-id"}]
            return {
                "Datapoints": [{"Sum": 5}, {"Sum": 0.5}]
                if "Read" in p["MetricName"]
                else []
            }
        if op == "update-budget":
            self.data[p["NewBudget"]["BudgetName"]] = p["NewBudget"]
            return {}
        if op == "update-notification":
            assert p["OldNotification"] == self.notice
            self.notice = p["NewNotification"]
            return {}
        if op == "create-change-set":
            assert (
                p["UsePreviousTemplate"]
                and p["StackName"] == ARN
                and p["ChangeSetType"] == "UPDATE"
            )
            self.proposed = {
                x["ParameterKey"]: x["ParameterValue"]
                for x in p["Parameters"]
                if "ParameterValue" in x
            }
            assert self.proposed == {
                "EnableBudgetPause": "false",
                "MonthlyBudgetUSD": "3.50",
                "RecoveryDelayMinutes": "15",
            }
            assert all(
                x.get("UsePreviousValue") is True
                for x in p["Parameters"]
                if x["ParameterKey"] not in self.proposed
            )
            return {"Id": PLAN, "StackId": ARN}
        if op == "describe-change-set":
            return {
                "StackId": ARN,
                "ChangeSetId": PLAN,
                "ExecutionStatus": "AVAILABLE",
                "Status": "CREATE_COMPLETE",
                "Parameters": [
                    {"ParameterKey": k, "ParameterValue": v}
                    for k, v in self.proposed.items()
                ],
                "Changes": [{"ResourceChange": self.change}],
            }
        if op == "execute-change-set":
            assert p == {"StackName": ARN, "ChangeSetName": PLAN}
            self.revision = "updated"
            self.params.update(self.proposed)
            self.data[NAME]["BudgetLimit"]["Amount"] = self.proposed["MonthlyBudgetUSD"]
            return {}
        raise AssertionError(op)


def test_missing_history_time_unit_uses_verified_definition():
    service = Cloud()

    def call(svc, op, **args):
        data = service(svc, op, **args)
        if op == "describe-budget-performance-history":
            h = data["BudgetPerformanceHistory"]
            del h["TimeUnit"]
            if args["BudgetName"] == "all-services":
                h["TimeUnit"] = "DAILY"
            elif args["BudgetName"] == "table-service":
                h["BudgetType"] = "USAGE"
        return data

    state = Control(TARGET, call).refresh()
    assert str(state.budgets["Relay"]["actual"]) == "0.015"
    assert state.budgets["Account"]["actual"] is None
    assert state.budgets["DynamoDB"]["actual"] is None


def test_missing_history_metadata_distinguishes_reported_zero_from_no_report():
    service = Cloud()

    def call(svc, op, **args):
        data = service(svc, op, **args)
        if op == "describe-budget-performance-history":
            h = data["BudgetPerformanceHistory"]
            del h["TimeUnit"]
            row = h["BudgetedAndActualAmountsList"][-1]
            start = datetime.fromisoformat(row["TimePeriod"]["Start"])
            row["TimePeriod"]["Start"] = start.astimezone(
                timezone(timedelta(hours=2))
            ).isoformat()
            row["ActualAmount"]["Amount"] = "0"
            if args["BudgetName"] == "all-services":
                del row["ActualAmount"]
            elif args["BudgetName"] == "table-service":
                h["BudgetName"] = "other"

        return data

    state = Control(TARGET, call).refresh()
    assert state.budgets["Relay"]["actual"] == 0
    assert state.budgets["Account"]["actual"] is None
    assert state.budgets["DynamoDB"]["actual"] is None


def test_current_budget_health_and_activity():
    service = Cloud()
    control = Control(TARGET, service)
    state = control.refresh()
    assert state.policy == Policy("2.00", True, 0)
    assert state.budgets["DynamoDB"]["limit"] == "0.50"
    assert state.budgets["Account"]["limit"] == "50.00"
    assert str(state.budgets["Relay"]["actual"]) == "0.015"
    assert state.status["Gate"].startswith("Paused until")
    assert state.status["Probe"] == state.status["API errors"] == "OK"
    assert state.status["Reads"] == 5.5 and "Writes" not in state.status
    assert "****" not in repr(state)
    service.history = False
    service.params["EnableBudgetPause"] = "false"
    state = control.refresh()
    assert (
        state.budgets["Relay"]["actual"] is None
        and state.status["Gate"] == "Warning only"
    )


@pytest.mark.parametrize(
    "role,account",
    [
        (ROLE, "000000000000"),
        (ROLE.replace("RelayAdmin", "Reader"), ACCOUNT),
        ("arn:aws:iam::123456789012:root", ACCOUNT),
        ("arn:aws:iam::123456789012:user/RelayAdmin", ACCOUNT),
    ],
)
def test_wrong_role_or_account_cannot_read_billing(role, account):
    cloud = Cloud()
    cloud.caller.update(Arn=role, Account=account)
    with pytest.raises(ControlError):
        Control(TARGET, cloud).refresh()
    assert set(op for op, _ in cloud.calls) <= {
        "get-caller-identity",
        "describe-stacks",
    }


def test_disabled_and_scope_mismatch():
    cloud = Cloud()
    c = Control(TARGET, cloud)
    cloud.params["CostAdminRoleName"] = ""
    with pytest.raises(ControlError):
        c.refresh()
    cloud.params["CostAdminRoleName"] = "RelayAdmin"
    cloud.data["all-services"]["CostFilters"] = {"Service": ["Amazon EC2"]}
    cloud.data["table-service"]["FilterExpression"]["Dimensions"]["Values"] = [
        "Amazon S3"
    ]
    assert list(c.refresh().budgets) == ["Relay"]
    cloud.data[NAME]["FilterExpression"]["Tags"]["Values"] = ["other"]
    with pytest.raises(ControlError):
        c.refresh()


def test_custom_billing_views_and_mixed_subscribers_are_not_editable():
    cloud = Cloud()
    cloud.data["table-service"]["BillingViewArn"] = "custom"

    def call(service, action, **args):
        reply = cloud(service, action, **args)
        if action == "describe-subscribers-for-notification":
            reply["Subscribers"].append({"SubscriptionType": "SNS", "Address": "topic"})
        return reply

    c = Control(TARGET, call)
    view = c.refresh()
    assert "DynamoDB" not in view.budgets
    assert view.budgets["Relay"]["alerts"] == []
    with pytest.raises(ControlError):
        c.update_alert(view, "Relay", 0, "1.90")
    assert not any(op.startswith("update-") for op, _ in cloud.calls)


def test_warning_preserves_recipient_and_budget_changes_keep_filters():
    cloud = Cloud()
    c = Control(TARGET, cloud)
    state = c.refresh()
    c.update_alert(state, "Relay", 0, "1.75")
    assert cloud.notice["Threshold"] == 1.75 and cloud.email == "operator@example.org"
    before = deepcopy(state.budgets["DynamoDB"]["config"])
    c.update_limit(state, "DynamoDB", "0.75")
    before["BudgetLimit"]["Amount"] = "0.75"
    assert cloud.data["table-service"] == before
    assert cloud.data[NAME]["BudgetLimit"]["Amount"] == "2"
    assert cloud.data["all-services"]["BudgetLimit"]["Amount"] == "50"
    with pytest.raises(ControlError):
        c.update_limit(state, "Relay", "0.15")


def test_percentage_change_retains_forecast_and_recipients():
    cloud = Cloud()
    cloud.notice.update(
        NotificationType="FORECASTED", ThresholdType="PERCENTAGE", Threshold=100
    )
    control = Control(TARGET, cloud)
    view = control.refresh()
    old = deepcopy(cloud.notice)
    control.update_alert(view, "Account", 0, "85.50")
    assert cloud.notice == dict(old, Threshold=85.5)
    assert cloud.data["all-services"]["BudgetLimit"]["Amount"] == "50"
    assert cloud.email == "operator@example.org"


def test_stale_config_and_permissions_fail_closed():
    cloud = Cloud()
    c = Control(TARGET, cloud)
    view = c.refresh()
    cloud.email = "changed@example.org"
    with pytest.raises(ControlError):
        c.update_alert(view, "Relay", 0, "1.25")
    cloud.data["all-services"]["BudgetLimit"]["Amount"] = "100"
    with pytest.raises(ControlError):
        c.update_limit(view, "Account", "30")
    cloud.caller["UserId"] = "other:identity"
    with pytest.raises(ControlError):
        c.review(view, Policy("3.50", False, 15))
    assert not any(
        op.startswith(("update-", "create-", "execute-")) for op, _ in cloud.calls
    )


def test_review_and_apply():
    cloud = Cloud()
    c = Control(TARGET, cloud)
    view = c.refresh()
    settings = Policy("3.50", False, 15)
    plan = c.review(view, settings)
    assert plan == (PLAN, ("RelayBudget",))
    assert cloud.params["MonthlyBudgetUSD"] == "2"
    with patch("desktop.aws_costs.time.sleep"):
        c.execute(view, settings, plan)
    assert c.refresh().policy == settings


@pytest.mark.parametrize(
    "change",
    [
        {"Replacement": "True"},
        {"Replacement": "Conditional"},
        {"Action": "Remove"},
        {"LogicalResourceId": "Mailboxes"},
        {
            "Details": [
                {
                    "Target": {
                        "Name": "NotificationsWithSubscribers",
                        "RequiresRecreation": "Always",
                    }
                }
            ]
        },
    ],
)
def test_review_cannot_execute_an_unsafe_or_changed_plan(change):
    cloud = Cloud()
    c = Control(TARGET, cloud)
    view = c.refresh()
    settings = Policy("3.50", False, 15)
    proposal = c.review(view, settings)
    cloud.change.update(change)
    with pytest.raises(ControlError):
        c.execute(view, settings, proposal)
    assert not any(op == "execute-change-set" for op, _ in cloud.calls)


def test_cli_sanitizes_errors_and_uses_no_shell(monkeypatch):
    from types import SimpleNamespace

    args_seen = []

    def invoke(args, **kw):
        assert "shell" not in kw and "AWS_ACCESS_KEY_ID" not in kw["env"]
        assert kw["env"]["AWS_IGNORE_CONFIGURED_ENDPOINT_URLS"] == "true"
        assert kw["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"
        assert not any("private" in arg for arg in args)
        path = Path(args[-1].removeprefix("file://"))
        args_seen.append(path)
        assert json.loads(path.read_text()) == {"BudgetName": "private"}
        return SimpleNamespace(returncode=1, stderr=b"secret", stdout=b"secret")

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "secret")
    with (
        patch.object(Path, "is_file", return_value=True),
        patch("desktop.aws_costs.subprocess.run", side_effect=invoke),
    ):
        with pytest.raises(ControlError) as err:
            AwsCli(TARGET)("budgets", "describe-budget", BudgetName="private")
        assert "secret" not in str(err.value)
    assert not args_seen[0].exists()


def test_validation_and_fallback():
    from types import SimpleNamespace

    for value in ("0", "-3", "NaN", "3.141", "Infinity"):
        with pytest.raises(ControlError):
            usd(value)
    with pytest.raises(ControlError):
        Target("--debug", ACCOUNT, REGION, STACK)
    local = SimpleNamespace(sync=True, sharing=None)
    assert active_folder(local) == "Backup off"
    local.sharing = SimpleNamespace(result={"state": "Sharing on", "peers": [{}]})
    assert "Backup · Sharing on" in active_folder(local)
    local.sharing.result["state"] = "Folder offline"
    assert "offline" in active_folder(local)
