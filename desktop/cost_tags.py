"""Read the same narrowly scoped relay tags that the IAM policy generator describes."""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

if __package__:
    from .aws_costs import ControlError, require
    from .cost_explorer import KEY
else:
    from aws_costs import ControlError, require
    from cost_explorer import KEY


@dataclass(frozen=True)
class TagRead:
    name: str
    service: str
    action: str
    parameter: str
    value: str
    permission: str
    resource: str


NO_TAGS = {"AWS::Lambda::Permission", "AWS::Lambda::EventInvokeConfig"}


def tag_reads(t, ids):
    a, r = t.account, t.region

    def arn(service, item):
        return f"arn:aws:{service}:{r}:{a}:{item}"

    def standard(name, service, resource, parameter="ResourceArn"):
        return TagRead(
            name,
            service,
            "list-tags-for-resource",
            parameter,
            resource,
            service + ":ListTagsForResource",
            resource,
        )

    api = f"arn:aws:apigateway:{r}::/apis/" + ids["Gateway"]
    table = arn("dynamodb", "table/" + ids["Mailboxes"])
    yield TagRead(
        "Mailboxes",
        "dynamodb",
        "list-tags-of-resource",
        "ResourceArn",
        table,
        "dynamodb:ListTagsOfResource",
        table,
    )
    for label, resource in (
        ("Gateway", api),
        ("GatewayApiGatewayDefaultStage", api + "/stages/$default"),
    ):
        yield TagRead(
            label,
            "apigatewayv2",
            "get-api" if label == "Gateway" else "get-stage",
            "ApiId",
            ids["Gateway"],
            "apigateway:GET",
            resource,
        )
    for name in ("Relay", "Probe"):
        resource = arn("lambda", "function:" + ids[name])
        yield TagRead(
            name,
            "lambda",
            "list-tags",
            "Resource",
            resource,
            "lambda:ListTags",
            resource,
        )
        role = name + "Role"
        yield TagRead(
            role,
            "iam",
            "list-role-tags",
            "RoleName",
            ids[role],
            "iam:ListRoleTags",
            f"arn:aws:iam::{a}:role/" + ids[role],
        )
    for name in ("Logs", "ProbeLogs"):
        yield standard(
            name, "logs", arn("logs", "log-group:" + ids[name]), "resourceArn"
        )
    for name in ("ApiErrors", "AvailabilityAlarm"):
        yield standard(
            name, "cloudwatch", arn("cloudwatch", "alarm:" + ids[name]), "ResourceARN"
        )
    yield standard("OperatorAlerts", "sns", ids["OperatorAlerts"])
    yield standard(
        "ProbeHeartbeat",
        "events",
        arn("events", "rule/" + ids["ProbeHeartbeat"]),
        "ResourceARN",
    )
    yield standard(
        "RelayBudget",
        "budgets",
        f"arn:aws:budgets::{a}:budget/{t.stack}-relay-{r}",
        "ResourceARN",
    )


def inventory(control, view):
    response = control.call(
        "cloudformation", "list-stack-resources", StackName=view.stack_id
    )
    rows = response["StackResourceSummaries"]
    require(
        not response.get("NextToken"),
        "Stack inventory is incomplete. Check CloudFormation.",
    )
    return {
        row["LogicalResourceId"]: row["PhysicalResourceId"]
        for row in rows
        if row["ResourceType"] not in NO_TAGS
    }


def audit(explorer):
    call = explorer.verify()
    ids = inventory(explorer.control, explorer.view)
    try:
        reads = list(tag_reads(explorer.target, ids))
    except KeyError:
        raise ControlError(
            "Expected relay resources are missing. Review the stack inventory."
        ) from None

    def check(spec):
        try:
            params = {spec.parameter: spec.value}
            if spec.action == "get-stage":
                params["StageName"] = "$default"
            doc = call(spec.service, spec.action, **params)
            if doc.get("NextToken") or doc.get("nextToken"):
                return "Unverified"
            tags = doc.get("Tags", doc.get("tags", doc.get("ResourceTags")))
            if isinstance(tags, list):
                tags = {item["Key"]: item["Value"] for item in tags}
            if isinstance(tags, dict):
                return (
                    "Matches"
                    if tags.get(KEY) == explorer.target.stack
                    else "Missing or different"
                )
        except (ControlError, KeyError, TypeError):
            pass
        return "Unverified"

    status = "Unverified"
    try:
        doc = call("ce", "list-cost-allocation-tags", TagKeys=[KEY])
        rows = [tag for tag in doc["CostAllocationTags"] if tag["TagKey"] == KEY]
        if len(rows) == 1 and rows[0].get("Status") in ("Active", "Inactive"):
            status = rows[0]["Status"]
        elif not rows and not doc.get("NextToken"):
            status = "Absent"
    except (ControlError, KeyError, TypeError):
        pass
    # Avoid concurrent control-plane reads against the same AWS service.
    groups = {}
    for spec in reads:
        groups.setdefault(spec.service, []).append(spec)

    def verify_service(specs):
        return [(s.name, check(s)) for s in specs]

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = dict(
            item
            for batch in pool.map(verify_service, groups.values())
            for item in batch
        )
    for extra in ids.keys() - results.keys():
        results[extra] = "Unverified"
    return status, results
