"""Exercise the actual inline Lambda handler using an in-process DynamoDB."""

import hashlib
import json
import runpy
import textwrap

import httpx
import pytest

from relay.build_template import render
from relay.plan_update import plan_update


def test_root_stack_tag_preserves_existing_options():
    from unittest.mock import Mock

    client = Mock()
    stack = {
        "StackId": "stack-id",
        "StackName": "custom-relay",
        "Parameters": [
            {"ParameterKey": name, "ParameterValue": "previous"}
            for name in ("CreationKeyHash", "EnableCostWarning", "MonitoringEmail")
        ],
        "Outputs": [{"OutputKey": "RelayUrl"}],
        "Tags": [
            {"Key": "Owner", "Value": "team"},
            {"Key": "TokenCatRelay", "Value": "old"},
        ],
    }
    client.describe_stacks.return_value = {"Stacks": [stack]}
    client.create_change_set.return_value = {"Id": "plan"}
    assert plan_update(client, "custom-relay") == "plan"
    request = client.create_change_set.call_args.kwargs
    assert request["StackName"] == stack["StackId"]
    assert request["ChangeSetType"] == "UPDATE"
    assert request["TemplateBody"] == render()
    assert request["Tags"] == [
        {"Key": "Owner", "Value": "team"},
        {"Key": "TokenCatRelay", "Value": "custom-relay"},
    ]
    assert request["Parameters"] == [
        {"ParameterKey": p["ParameterKey"], "UsePreviousValue": True}
        for p in stack["Parameters"]
    ]
    client.execute_change_set.assert_not_called()
    stack["Outputs"] = []
    with pytest.raises(ValueError):
        plan_update(client, "other")
    client.create_change_set.assert_called_once()


def test_expanded_relay_cost_tags(monkeypatch):
    """Audit the deployable resources, including roles and stages created by SAM."""
    pytest.importorskip("samtranslator")  # Installed in the relay CI job.
    from samtranslator.parser.parser import Parser
    from samtranslator.translator.translator import Translator
    from samtranslator.yaml_helper import yaml_parse

    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    template = yaml_parse(render())
    # Do not rely on translator-specific defaults for generated resources.
    for name in ("Gateway", "Relay", "Probe"):
        assert template["Resources"][name]["Properties"]["PropagateTags"] is True, name
    expanded = Translator({}, Parser()).translate(template, parameter_values={})
    resources = expanded["Resources"]
    stack = {"Ref": "AWS::StackName"}
    # Only these Lambda configurations lack independent tag support.
    exceptions = {
        "RelayExchangePermission": "AWS::Lambda::Permission",
        "RelayHealthPermission": "AWS::Lambda::Permission",
        "ProbeHeartbeatPermission": "AWS::Lambda::Permission",
        "ProbeEventInvokeConfig": "AWS::Lambda::EventInvokeConfig",
    }
    assert exceptions.keys() <= resources.keys()
    assert {
        "GatewayApiGatewayDefaultStage",
        "RelayRole",
        "ProbeRole",
    } <= resources.keys()
    for name, resource in resources.items():
        kind = resource["Type"]
        if name in exceptions:
            assert kind == exceptions[name]
            continue
        props = resource["Properties"]
        if kind == "AWS::ApiGatewayV2::Api":
            # SAM embeds API tags in OpenAPI. Stage tags use a normal map.
            tags = [
                t.get("x-amazon-apigateway-tag-value")
                for t in props["Body"].get("tags", [])
                if t["name"] == "TokenCatRelay"
            ]
        else:
            raw = props.get(
                "ResourceTags" if kind == "AWS::Budgets::Budget" else "Tags", []
            )
            if isinstance(raw, dict):
                tags = [raw.get("TokenCatRelay")]
            else:
                tags = [t["Value"] for t in raw if t["Key"] == "TokenCatRelay"]
        assert tags == [stack], f"{name} ({kind}) needs TokenCatRelay = stack name"

    budget = resources["RelayBudget"]["Properties"]["Budget"]
    assert budget["BudgetLimit"]["Amount"] == {"Ref": "MonthlyBudgetUSD"}
    parameter = template["Parameters"]["MonthlyBudgetUSD"]
    assert (
        parameter["Type"] == "Number"
        and parameter["Default"] == 2
        and parameter["MinValue"] == 0.01
    )
    assert budget["FilterExpression"] == {
        "Tags": {"Key": "TokenCatRelay", "Values": [stack], "MatchOptions": ["EQUALS"]}
    }
    policy = resources["ProbeRole"]["Properties"]["Policies"][0]["Fn::If"]
    assert policy[0] == "BudgetPause" and policy[2] == {"Ref": "AWS::NoValue"}
    view, marker = policy[1]["PolicyDocument"]["Statement"]
    assert view["Action"] == "budgets:ViewBudget"
    assert view["Resource"]["Fn::Sub"].endswith(":budget/${RelayBudget}")
    assert marker["Action"] == ["dynamodb:GetItem", "dynamodb:PutItem"]
    assert marker["Condition"] == {
        "ForAllValues:StringEquals": {"dynamodb:LeadingKeys": ["budget"]}
    }
    assert template["Parameters"]["EnableBudgetPause"]["Default"] == "false"
    assert template["Parameters"]["CostAdminRoleName"]["Default"] == ""
    assert template["Parameters"]["RecoveryDelayMinutes"]["AllowedValues"] == [
        "0",
        "15",
        "30",
        "60",
    ]
    assert resources["Probe"]["Properties"]["Environment"]["Variables"][
        "RECOVERY_DELAY"
    ] == {"Ref": "RecoveryDelayMinutes"}
    rule = resources["ProbeHeartbeat"]
    assert rule["Condition"] == "Monitoring"
    assert rule["Properties"]["ScheduleExpression"] == "rate(5 minutes)"
    assert rule["Properties"]["Targets"] == [
        {"Arn": {"Fn::GetAtt": ["Probe", "Arn"]}, "Id": "ProbeHeartbeatLambdaTarget"}
    ]
    permission = resources["ProbeHeartbeatPermission"]
    assert permission["Condition"] == "Monitoring"
    assert permission["Properties"] == {
        "Action": "lambda:InvokeFunction",
        "FunctionName": {"Ref": "Probe"},
        "Principal": "events.amazonaws.com",
        "SourceArn": {"Fn::GetAtt": ["ProbeHeartbeat", "Arn"]},
    }


def inline_handler(template, resource, tmp_path):
    """Load the generated Python block without relying on the next property name."""
    block = template.split(f"  {resource}:\n", 1)[1].split("InlineCode: |\n", 1)[1]
    lines = []
    for line in block.splitlines():
        if line.strip() and not line.startswith("        "):
            break
        lines.append(line)
    script = tmp_path / "index.py"
    script.write_text(textwrap.dedent("\n".join(lines)), encoding="utf-8")
    return runpy.run_path(str(script))["handle"]


def test_generated_lambda(tmp_path, monkeypatch):
    moto = pytest.importorskip("moto")

    import boto3
    from cryptography.fernet import Fernet

    from desktop.sync_client import Sync

    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "TokenCatRelay")
    admin = "a" * 64
    monkeypatch.setenv("ADMIN_HASH", hashlib.sha256(admin.encode()).hexdigest())
    with moto.mock_aws():
        table = boto3.client("dynamodb")
        table.create_table(
            TableName="TokenCatRelay",
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        handler = inline_handler(render(), "Relay", tmp_path)

        assert json.loads(handler({"routeKey": "GET /health"}, None)["body"]) == {
            "ok": True
        }
        assert table.scan(TableName="TokenCatRelay")["Count"] == 0

        def handle(r):
            out = handler(
                {"headers": dict(r.headers), "body": r.content.decode()}, None
            )
            return httpx.Response(out["statusCode"], json=json.loads(out["body"]))

        clients = []
        for name in ("Windows", "Mac"):
            d = tmp_path / name
            d.mkdir()
            clients.append(
                Sync(
                    d,
                    httpx.Client(transport=httpx.MockTransport(handle)),
                    Fernet(Fernet.generate_key()),
                )
            )
        a, b = clients
        invite = a.control(
            "create", name="PC", url="https://test.example.org", key=admin, history=True
        )["invitation"]
        b.control("join", name="Mac", invitation=invite, history=True)
        a.tick([])
        k = next(iter(a.status))
        for c in clients:
            c.control(
                "approve", link=k, words=a.status[k]["words"] or b.status[k]["words"]
            )
        events = [
            {
                "id": str(i),
                "source": "Codex local",
                "chat": "fake",
                "quality": "measured",
                "at": "2026-03-01T22:00:00+00:00",
                "input": 10,
                "output": 2,
                "estimate": None,
            }
            for i in range(600)
        ]
        a.tick(events)
        assert a.status[k]["pending"] == 4
        b.tick(events)
        assert len(b.peers[0]["rows"]) == 128
        a.tick(events)
        assert len(a.peers[0]["rows"]) == 128
        # A pause still lets a device revoke the link.
        from desktop.sync_client import next_month

        monkeypatch.setenv("BUDGET_PAUSE", "true")
        table.put_item(
            TableName="TokenCatRelay",
            Item={
                "id": {"S": "budget"},
                "body": {"S": json.dumps({"expires": next_month()})},
            },
        )
        b.tick(events)
        assert b.status[k]["paused_until"] == next_month()
        a.control("remove", link=k)
        a.tick([])
        assert not a.status
        assert table.scan(TableName="TokenCatRelay")["Items"][0]["id"]["S"] == "budget"
        from types import SimpleNamespace

        import desktop.sync_client as client

        resume = b.status[k]["paused_until"]
        clock = SimpleNamespace(time=lambda: resume)
        monkeypatch.setitem(handler.__globals__, "time", clock)
        monkeypatch.setattr(client, "time", clock)
        b.tick([])
        assert not b.status


def test_monitoring_probe_and_cost_scope(tmp_path, monkeypatch):
    import urllib.request
    from io import BytesIO

    template = render()
    probe = inline_handler(template, "Probe", tmp_path)
    target = "https://relay.example.org/health"
    monkeypatch.setenv("TARGET", target)

    def respond(url, timeout):
        assert url == target and timeout == 10
        result = BytesIO(body)
        result.url = url
        result.status = status
        return result

    monkeypatch.setattr(urllib.request, "urlopen", respond)
    status, body = 200, b'{"ok":true}'
    probe({}, None)
    for status, body in [
        (503, b'{"ok":true}'),
        (200, b'{"ok":false}'),
        (200, b"invalid"),
    ]:
        with pytest.raises((RuntimeError, ValueError)):
            probe({}, None)

    assert "TreatMissingData: breaching" in template
    assert "MetricName: 5xx" in template
    budget = template.split("  RelayBudget:\n", 1)[1].split("Outputs:", 1)[0]
    for setting in (
        "Condition: CostWarning",
        "TimeUnit: MONTHLY",
        "Unit: USD",
        "Key: TokenCatRelay",
        "Values: [!Ref AWS::StackName]",
        "NotificationType: ACTUAL",
        "Threshold: 2\n",
        "ThresholdType: ABSOLUTE_VALUE",
        "Address: !Ref MonitoringEmail",
    ):
        assert setting in budget


def test_pause_change_set_preserves_other_settings():
    from unittest.mock import Mock

    client = Mock()
    stack = {
        "StackId": "id",
        "StackName": "relay",
        "Parameters": [
            {"ParameterKey": "CreationKeyHash"},
            {"ParameterKey": "EnableCostWarning"},
        ],
        "Outputs": [{"OutputKey": "RelayUrl"}],
    }
    client.describe_stacks.return_value = {"Stacks": [stack]}
    client.create_change_set.return_value = {"Id": "plan"}
    for choice in (True, None, False):
        plan_update(client, "relay", choice)
        params = sorted(
            client.create_change_set.call_args.kwargs["Parameters"],
            key=lambda p: p["ParameterKey"] == "EnableBudgetPause",
        )
        assert len(params) == 3 and all(p["UsePreviousValue"] for p in params[:2])
        assert params[-1] == {
            "ParameterKey": "EnableBudgetPause",
            **(
                {"UsePreviousValue": True}
                if choice is None
                else {"ParameterValue": str(choice).lower()}
            ),
        }
        if choice is True:
            stack["Parameters"].append({"ParameterKey": "EnableBudgetPause"})
    stack["Parameters"].append({"ParameterKey": "MonthlyBudgetUSD"})
    for amount in (None, "0.50", 5):
        plan_update(client, "relay", monthly_budget_usd=amount)
        params = client.create_change_set.call_args.kwargs["Parameters"]
        matches = [p for p in params if p["ParameterKey"] == "MonthlyBudgetUSD"]
        assert matches == [
            {
                "ParameterKey": "MonthlyBudgetUSD",
                **(
                    {"UsePreviousValue": True}
                    if amount is None
                    else {"ParameterValue": f"{float(amount):.2f}"}
                ),
            }
        ]
    for role in ("RelayBilling", None, ""):
        plan_update(client, "relay", cost_admin_role=role)
        params = client.create_change_set.call_args.kwargs["Parameters"]
        assert [p for p in params if p["ParameterKey"] == "CostAdminRoleName"] == [
            {
                "ParameterKey": "CostAdminRoleName",
                **(
                    {"UsePreviousValue": True}
                    if role is None
                    else {"ParameterValue": role}
                ),
            }
        ]
        if role:
            stack["Parameters"].append({"ParameterKey": "CostAdminRoleName"})
    with pytest.raises(ValueError):
        plan_update(client, "relay", cost_admin_role="role/name")
    for bad in (0, -1, "1.003", "NaN", "x", "inf"):
        with pytest.raises(ValueError):
            plan_update(client, "relay", monthly_budget_usd=bad)
    client.execute_change_set.assert_not_called()


def test_monthly_pause_on_reported_spend(tmp_path, monkeypatch):
    """Run both generated functions against mock AWS services across New Year."""
    moto = pytest.importorskip("moto")
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import boto3
    from botocore.stub import Stubber

    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", "TokenCatRelay")
    monkeypatch.setenv("BUDGET_NAME", "relay-budget")
    monkeypatch.setenv("BUDGET_PAUSE", "true")
    monkeypatch.setenv("ACCOUNT_ID", "123456789012")
    monkeypatch.setenv("ADMIN_HASH", hashlib.sha256(b"admin").hexdigest())
    december = datetime(2026, 12, 1, tzinfo=UTC)
    january = datetime(2027, 1, 1, tzinfo=UTC)
    february = datetime(2027, 2, 1, tzinfo=UTC)
    with moto.mock_aws():
        table = boto3.client("dynamodb")
        table.create_table(
            TableName="TokenCatRelay",
            AttributeDefinitions=[{"AttributeName": "id", "AttributeType": "S"}],
            KeySchema=[{"AttributeName": "id", "KeyType": "HASH"}],
            BillingMode="PAY_PER_REQUEST",
        )
        relay = inline_handler(render(), "Relay", tmp_path)
        check = inline_handler(render(), "Probe", tmp_path).__globals__["check_budget"]
        budgets = boto3.client("budgets", region_name="us-east-1")
        clock = SimpleNamespace(time=lambda: january.timestamp() - 1)
        monkeypatch.setitem(relay.__globals__, "time", clock)
        poll = {
            "headers": {"authorization": "Bearer token"},
            "body": json.dumps({"action": "poll", "link": "f" * 64}),
        }

        def report(date, end, amount, unit="USD", limit="2.00"):
            record = {"TimePeriod": {"Start": date, "End": end}}
            if limit is not None:
                record["BudgetedAmount"] = {"Amount": limit, "Unit": "USD"}
            if amount is not None:
                record["ActualAmount"] = {"Amount": amount, "Unit": unit}
            return {
                "BudgetPerformanceHistory": {
                    "BudgetName": "relay-budget",
                    "TimeUnit": "MONTHLY",
                    "BudgetType": "COST",
                    "BudgetedAndActualAmountsList": [record],
                }
            }

        with Stubber(budgets) as stub:
            # Real AWS responses for tagged budgets may omit TimeUnit.
            history = report(december, january, "1.5")
            del history["BudgetPerformanceHistory"]["TimeUnit"]
            for unit in ("DAILY", "MONTHLY"):
                stub.add_response("describe_budget_performance_history", history)
                stub.add_response(
                    "describe_budget",
                    {
                        "Budget": {
                            "BudgetName": "relay-budget",
                            "TimeUnit": unit,
                            "BudgetType": "COST",
                            "BudgetLimit": {"Amount": "2", "Unit": "USD"},
                        }
                    },
                )
            with pytest.raises(RuntimeError, match="Unexpected relay budget"):
                check(budgets, table, december)
            check(budgets, table, december)
            for doc in [
                report(december, january, None),
                report(december, january, "1.999999"),
                report(december, january, "2.00"),
                report(december, january, "3"),
                report(january, february, "3", "EUR"),
                report(january, february, "3", limit="0"),
                report(january, february, "2.001", limit="4.25"),
                report(january, february, "0.50", limit=None),
            ]:
                if (
                    doc["BudgetPerformanceHistory"]["BudgetedAndActualAmountsList"][
                        0
                    ].get("BudgetedAmount")
                    is None
                ):
                    del doc["BudgetPerformanceHistory"]["TimeUnit"]
                stub.add_response(
                    "describe_budget_performance_history",
                    doc,
                    {
                        "BudgetName": "relay-budget",
                        "AccountId": "123456789012",
                        "MaxResults": 100,
                    },
                )
            stub.add_response(
                "describe_budget",
                {
                    "Budget": {
                        "BudgetName": "relay-budget",
                        "TimeUnit": "MONTHLY",
                        "BudgetType": "COST",
                        "BudgetLimit": {"Amount": "0.50", "Unit": "USD"},
                    }
                },
                {"AccountId": "123456789012", "BudgetName": "relay-budget"},
            )
            for _ in range(2):
                check(budgets, table, december)
                assert relay(poll, None)["statusCode"] == 410
            check(budgets, table, december)
            check(
                budgets, table, december
            )  # Latched, no more billing calls this month.
            blocked = relay(poll, None)
            assert blocked["statusCode"] == 402
            assert json.loads(blocked["body"]) == {
                "error": "monthly_budget",
                "resume_at": int(january.timestamp()),
            }
            assert relay({"routeKey": "GET /health"}, None)["statusCode"] == 200
            assert table.scan(TableName="TokenCatRelay")["Count"] == 1
            clock.time = lambda: january.timestamp()
            # Both the warm Lambda cache and an expired DynamoDB marker are ignored.
            assert relay(poll, None)["statusCode"] == 410
            check(budgets, table, january)
            assert relay(poll, None)["statusCode"] == 410
            with pytest.raises(RuntimeError, match="Invalid relay cost"):
                check(budgets, table, january)
            with pytest.raises(RuntimeError, match="Invalid monthly relay budget"):
                check(budgets, table, january)
            check(budgets, table, january)
            assert relay(poll, None)["statusCode"] == 410  # Raised to USD 4.25
            monkeypatch.setenv("RECOVERY_DELAY", "30")
            check(budgets, table, january)  # Lowered to USD 0.50
            assert json.loads(relay(poll, None)["body"])["resume_at"] == int(
                february.timestamp() + 1800
            )
            stub.assert_no_pending_responses()
