"""Synthetic cost and permission checks. These tests never contact AWS."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from desktop.aws_costs import AwsCli, ControlError, Target
from desktop.cost_explorer import Explorer, Report, money, parse_report, period
from desktop.cost_tags import audit, tag_reads
from relay.auditor_policy import documents

ACCOUNT = "123456789012"
TARGET = Target("admin", ACCOUNT, "eu-west-1", "sample")
PRIMARY = f"arn:aws:billing::{ACCOUNT}:billingview/primary"
CUSTOM = f"arn:aws:billing::{ACCOUNT}:billingview/custom-example"
STACK = f"arn:aws:cloudformation:eu-west-1:{ACCOUNT}:stack/sample/id"
WHEN = datetime(2027, 1, 1, 2, 0, tzinfo=UTC)
WHO = {
    "Account": ACCOUNT,
    "Arn": f"arn:aws:sts::{ACCOUNT}:assumed-role/TokenCatCostAuditor/operator",
}
IDS = {
    k: k
    for k in (
        "Mailboxes",
        "Gateway",
        "Relay",
        "RelayRole",
        "Probe",
        "ProbeRole",
        "Logs",
        "ProbeLogs",
        "AvailabilityAlarm",
        "ApiErrors",
        "ProbeHeartbeat",
        "RelayBudget",
    )
}
IDS.update(
    OperatorAlerts=f"arn:aws:sns:eu-west-1:{ACCOUNT}:sample",
    GatewayApiGatewayDefaultStage="$default",
)


def fake():
    c = Mock(target=TARGET)
    v = SimpleNamespace(
        stack_id=STACK,
        principal="operator",
        checked=WHEN,
        budgets={
            "DynamoDB": {"actual": Decimal("0.2")},
            "Relay": {"actual": Decimal("0.03")},
        },
    )
    return c, v


def group(service, amount):
    return {
        "Keys": [service],
        "Metrics": {"UnblendedCost": {"Unit": "USD", "Amount": amount}},
    }


def data():
    return {
        "ResultsByTime": [
            {
                "TimePeriod": {"Start": "2027-01-01", "End": "2027-01-02"},
                "Estimated": True,
                "Groups": [
                    group("Amazon DynamoDB", "0.00000001"),
                    group("AWS Lambda", "0.01"),
                    group("Credit", "-0.002"),
                ],
            }
        ]
    }


def test_amounts_include_subcent_and_credits():
    report = parse_report(data(), WHEN)
    assert report.total == Decimal("0.00800001") and report.estimated
    assert money(report.dynamo) == "$0.00000001"
    assert money(report.total) == "$0.00800001"
    assert report.last == WHEN.date()
    assert len(report.notes(fake()[1], WHEN)) == 2
    assert Report.decode(report.encode(), WHEN, False) == report
    assert Report.decode(report.encode(), WHEN - timedelta(seconds=1), False) is None
    assert Report.decode(report.encode(), WHEN + timedelta(days=8), False) is None
    assert Report.decode(report.encode(), WHEN.replace(month=2), False) is None
    assert Report.decode("invalid", WHEN, False) is None
    assert (
        Report.decode(report.encode().replace("AWS Lambda", "bad\\nname"), WHEN, False)
        is None
    )


def test_empty_zero_missing_and_partial_are_distinct():
    empty = parse_report({"ResultsByTime": []}, WHEN)
    assert empty.total is None and empty.last is None
    assert "unknown" in " ".join(empty.notes(fake()[1], WHEN))
    r = data()
    r["ResultsByTime"][0].update(Groups=[group("AWS Lambda", "0")], Estimated=False)
    report = parse_report(r, WHEN)
    assert report.total == 0 and report.dynamo is None and not report.estimated
    assert money(None) == "Unavailable"
    assert "No tagged DynamoDB" in " ".join(report.notes(fake()[1], WHEN))
    r["ResultsByTime"][0]["Groups"].append(group("Amazon DynamoDB", "0"))
    assert parse_report(r, WHEN).dynamo == 0
    with pytest.raises(ControlError, match="incomplete"):
        parse_report(r, WHEN.replace(day=2))
    r["ResultsByTime"].append(
        {
            "TimePeriod": {"Start": "2027-01-02", "End": "2027-01-03"},
            "Estimated": True,
            "Groups": [],
        }
    )
    report = parse_report(r, WHEN.replace(day=2))
    assert report.last == WHEN.date() and report.estimated
    assert "Recent days" in " ".join(report.notes(fake()[1], WHEN.replace(day=2)))


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "", None, "a1", "-1e5", "1" * 30])
def test_bad_usd(bad):
    r = data()
    r["ResultsByTime"][0]["Groups"][0] = group("DynamoDB", bad)
    with pytest.raises(ControlError):
        parse_report(r, WHEN)


@pytest.mark.parametrize(
    "kind",
    [
        "duplicate",
        "week",
        "unit",
        "date",
        "flag",
        "dimension",
        "bad_sequence",
        "wrong_group",
        "page",
    ],
)
def test_untrusted_or_truncated_response(kind):
    r = data()
    row = r["ResultsByTime"][0]
    if kind == "duplicate":
        row["Groups"].append(group("Credit", "3"))
    if kind == "week":
        row["TimePeriod"]["End"] = "2027-01-08"
    if kind == "unit":
        row["Groups"][0]["Metrics"]["UnblendedCost"]["Unit"] = "EUR"
    if kind == "date":
        row["TimePeriod"] = {"Start": "2026-12-31", "End": "2027-01-01"}
    if kind == "flag":
        row["Estimated"] = "false"
    if kind == "dimension":
        r["GroupDefinitions"] = [{"Type": "TAG", "Key": "project"}]
    if kind == "bad_sequence":
        r["ResultsByTime"].append(row)
    if kind == "wrong_group":
        row["Groups"][0]["Keys"] = ["a", "b"]
    if kind == "page":
        r["NextPageToken"] = "more"
    with pytest.raises(ControlError):
        parse_report(r, WHEN)


def test_one_tagged_request_without_secondary_pages():
    c, v = fake()
    for billing in ("", CUSTOM):
        aws = Mock(side_effect=[WHO, {"ResultsByTime": [], "NextPageToken": "next"}])
        client = Explorer(c, v, "audit", billing, aws)
        assert not aws.called
        with pytest.raises(ControlError, match="multiple pages"):
            client.refresh(previous=True)
        assert aws.call_count == 2
        call = aws.call_args
        assert call.args == ("ce", "get-cost-and-usage")
        assert call.kwargs["BillingViewArn"] == (billing or PRIMARY)
        assert call.kwargs["GroupBy"] == [{"Type": "DIMENSION", "Key": "SERVICE"}]
        assert call.kwargs["Filter"] == {
            "And": [
                {
                    "Tags": {
                        "Key": "TokenCatRelay",
                        "Values": ["sample"],
                        "MatchOptions": ["EQUALS"],
                    }
                },
                {"Dimensions": {"Key": "LINKED_ACCOUNT", "Values": [ACCOUNT]}},
            ]
        }
        assert call.kwargs["Granularity"] == "DAILY" and call.kwargs["Metrics"] == [
            "UnblendedCost"
        ]
    assert tuple(map(str, period(WHEN, True))) == ("2026-12-01", "2027-01-01")
    assert tuple(map(str, period(WHEN, False))) == ("2027-01-01", "2027-01-02")


def test_no_charged_retry_or_output_leak():
    with (
        patch("desktop.aws_costs.Path.is_file", return_value=True),
        patch("desktop.aws_costs.subprocess.run") as run,
    ):
        run.return_value = SimpleNamespace(returncode=1, stderr=b"private")
        with pytest.raises(ControlError) as err:
            AwsCli(TARGET)("ce", "get-cost-and-usage")
        assert "private" not in str(err.value)
        assert (
            run.call_count == 1
            and run.call_args.kwargs["env"]["AWS_MAX_ATTEMPTS"] == "1"
        )
        argv = run.call_args.args[0]
        assert (
            "--no-paginate" in argv and argv[argv.index("--region") + 1] == "us-east-1"
        )


def test_reject_other_identities_or_changed_admin_before_queries():
    c, v = fake()
    for who in [
        {},
        dict(WHO, Account="000000000000"),
        dict(WHO, Arn=WHO["Arn"].replace("Auditor", "Admin")),
        dict(WHO, Arn=f"arn:aws:iam::{ACCOUNT}:root"),
    ]:
        aws = Mock(return_value=who)
        with pytest.raises(ControlError):
            Explorer(c, v, "audit", call=aws).refresh()
        aws.assert_called_once_with("sts", "get-caller-identity")
    c.verify.side_effect = ControlError("Changed")
    aws = Mock()
    with pytest.raises(ControlError):
        Explorer(c, v, "audit", call=aws).refresh()
    aws.assert_not_called()
    for profile, view in [
        ("admin", ""),
        ("audit", CUSTOM.replace(ACCOUNT, "000000000000")),
        ("bad name", ""),
    ]:
        with pytest.raises(ControlError):
            Explorer(c, v, profile, view)


def test_scope_and_cache_are_isolated():
    c, v = fake()
    client = Explorer(c, v, "audit")
    keys = {
        client.cache_key(),
        client.cache_key(True),
        Explorer(c, v, "other").cache_key(),
        Explorer(c, v, "audit", CUSTOM).cache_key(),
    }
    v.principal = "other-role"
    keys.add(client.cache_key())
    v.stack_id = "new"
    keys.add(client.cache_key())
    assert len(keys) == 6 and all(ACCOUNT not in k for k in keys)


def test_permission_generation_is_relay_scoped():
    trust, policy = documents(TARGET, "operator", STACK, IDS, CUSTOM)
    assert trust["Statement"] == [
        {
            "Effect": "Allow",
            "Principal": {"AWS": f"arn:aws:iam::{ACCOUNT}:user/operator"},
            "Action": "sts:AssumeRole",
            "Condition": {"Bool": {"aws:MultiFactorAuthPresent": "true"}},
        }
    ]
    rules = policy["Statement"]
    assert [r["Action"] for r in rules if r["Resource"] == "*"] == [
        "ce:ListCostAllocationTags"
    ]
    assert all(
        r["Action"].split(":")[1].startswith(("List", "Get", "GET")) for r in rules
    )
    assert len(rules) == 16 and rules[0]["Resource"] == CUSTOM
    assert not any(
        word in json.dumps(rules)
        for word in (
            "GetItem",
            "Modify",
            "Put",
            "GetRole",
            "AssumeRole",
            "Create",
            "Delete",
            "Update",
        )
    )
    for user, ids, billing in [
        ("op*", IDS, CUSTOM),
        ("op", IDS, PRIMARY),
        ("op", dict(IDS, Mailboxes="*"), CUSTOM),
        ("op", IDS, CUSTOM.replace(ACCOUNT, "000000000000")),
    ]:
        with pytest.raises(ControlError):
            documents(TARGET, user, STACK, ids, billing)
    assert (
        documents(TARGET, "operator", STACK, IDS, PRIMARY, allow_primary=True)[1][
            "Statement"
        ][0]["Resource"]
        == PRIMARY
    )
    spec = next(s for s in tag_reads(TARGET, IDS) if s.name == "Mailboxes")
    assert (
        spec.action == "list-tags-of-resource"
        and spec.permission == "dynamodb:ListTagsOfResource"
    )
    assert spec.resource.endswith(":table/Mailboxes")
    api = [s for s in tag_reads(TARGET, IDS) if s.service == "apigatewayv2"]
    assert [s.resource for s in api] == [
        f"arn:aws:apigateway:eu-west-1::/apis/Gateway{suffix}"
        for suffix in ("", "/stages/$default")
    ]


def test_tag_coverage_separate_from_costs():
    c, v = fake()
    rows = [
        {"LogicalResourceId": k, "ResourceType": "example", "PhysicalResourceId": i}
        for k, i in IDS.items()
    ]
    rows.extend(
        {"LogicalResourceId": ty, "ResourceType": ty, "PhysicalResourceId": "ignored"}
        for ty in ["AWS::Lambda::Permission", "AWS::Lambda::EventInvokeConfig"]
    )
    c.call.return_value = {"StackResourceSummaries": rows}

    def fake_aws(service, op, **params):
        if service == "sts":
            return WHO
        if service == "ce":
            assert op == "list-cost-allocation-tags" and params == {
                "TagKeys": ["TokenCatRelay"]
            }
            return {
                "CostAllocationTags": [{"TagKey": "TokenCatRelay", "Status": "Active"}]
            }
        if service == "apigatewayv2":
            assert (op, params) in [
                ("get-stage", {"ApiId": "Gateway", "StageName": "$default"}),
                ("get-api", {"ApiId": "Gateway"}),
            ]
        if service == "dynamodb":
            return {"Tags": []}
        if service == "iam":
            raise ControlError("Access denied")
        if service == "logs":
            return {"tags": {"TokenCatRelay": "sample"}}
        return {"Tags": [{"Key": "TokenCatRelay", "Value": "sample"}]}

    client = Explorer(c, v, "audit", call=fake_aws)
    status, result = audit(client)
    assert (
        status == "Active"
        and len(result) == 14
        and result["Mailboxes"] == "Missing or different"
    )
    assert result["RelayRole"] == "Unverified" and result["ProbeLogs"] == "Matches"
    c.call.return_value["NextToken"] = "next"
    with pytest.raises(ControlError, match="incomplete"):
        audit(client)
