"""Exercise the actual inline Lambda handler using an in-process DynamoDB."""

import hashlib
import json
import httpx
import pytest

from relay.build_template import render


def test_generated_lambda(tmp_path, monkeypatch):
    moto = pytest.importorskip("moto")
    import boto3
    from cryptography.fernet import Fernet
    from desktop.sync_client import Sync
    import textwrap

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
        env = {}
        code = textwrap.dedent(
            render().split("InlineCode: |\n")[1].split("\n      MemorySize")[0]
        )
        exec(compile(code, "index.py", "exec"), env)

        assert json.loads(env["handle"]({"routeKey": "GET /health"}, None)["body"]) == {
            "ok": True
        }
        assert table.scan(TableName="TokenCatRelay")["Count"] == 0

        def handle(r):
            out = env["handle"](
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
            dict(
                id=str(i),
                source="Codex local",
                chat="fake",
                quality="measured",
                at="2026-03-01T22:00:00+00:00",
                input=10,
                output=2,
                estimate=None,
            )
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


def test_monitoring_probe_and_cost_scope(monkeypatch):
    from io import BytesIO
    import textwrap
    import urllib.request

    template = render()
    code = (
        template.split("  Probe:\n", 1)[1]
        .split("InlineCode: |\n", 1)[1]
        .split("\n      Events:", 1)[0]
    )
    env = {}
    exec(compile(textwrap.dedent(code), "index.py", "exec"), env)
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
    env["handle"]({}, None)
    for status, body in [
        (503, b'{"ok":true}'),
        (200, b'{"ok":false}'),
        (200, b"invalid"),
    ]:
        with pytest.raises((RuntimeError, ValueError)):
            env["handle"]({}, None)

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
