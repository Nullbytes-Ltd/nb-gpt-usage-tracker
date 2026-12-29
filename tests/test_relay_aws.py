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
    assert budget["FilterExpression"] == {
        "Tags": {"Key": "TokenCatRelay", "Values": [stack], "MatchOptions": ["EQUALS"]}
    }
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
        a.control("remove", link=k)
        a.tick([])
        b.tick([])
        assert table.scan(TableName="TokenCatRelay")["Count"] == 0 and not b.status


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
