"""Scheduled HTTPS check and optional relay budget pause. Never read a mailbox."""

import json
import os
import urllib.request
from datetime import UTC, datetime, timedelta
from decimal import Decimal


def check_budget(budgets, table, now):
    start = now.astimezone(UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    end = (start + timedelta(days=32)).replace(day=1)
    reset = int(end.timestamp())
    name = os.environ["BUDGET_NAME"]
    table_name = os.environ["TABLE_NAME"]
    key = {"id": {"S": "budget"}}
    flag = table.get_item(TableName=table_name, Key=key, ConsistentRead=True)
    if int(flag.get("Item", {}).get("expires", {}).get("N", "0")) >= reset:
        return  # A downward correction must not reopen a paused month.

    # Monthly history covers the current and previous 12 months. A dated
    # actual prevents stale December spend from immediately pausing January.
    history = budgets.describe_budget_performance_history(
        AccountId=os.environ["ACCOUNT_ID"], BudgetName=name, MaxResults=100
    )["BudgetPerformanceHistory"]
    if (
        history["BudgetName"] != name
        or history["TimeUnit"] != "MONTHLY"
        or history["BudgetType"] != "COST"
    ):
        raise RuntimeError("Unexpected relay budget")
    for record in history.get("BudgetedAndActualAmountsList", []):
        if record["TimePeriod"]["Start"] != start:
            continue
        actual = record.get("ActualAmount")
        if not actual:
            break
        amount = Decimal(actual["Amount"])
        if actual["Unit"] != "USD" or not amount.is_finite():
            raise RuntimeError("Invalid relay cost")
        if amount >= Decimal("2.00"):
            try:
                table.put_item(
                    TableName=table_name,
                    Item={
                        **key,
                        "expires": {"N": str(reset)},
                        "body": {"S": json.dumps({"expires": reset})},
                    },
                    ConditionExpression="attribute_not_exists(id) OR #ttl < :reset",
                    ExpressionAttributeNames={"#ttl": "expires"},
                    ExpressionAttributeValues={":reset": {"N": str(reset)}},
                )
            except table.exceptions.ConditionalCheckFailedException:
                pass  # Another invocation already paused this month or a later one.
        return
    print("Current month relay spend not yet reported")


def handle(event, context):
    if os.environ.get("BUDGET_NAME"):
        import boto3

        check_budget(
            boto3.client("budgets", region_name="us-east-1"),
            boto3.client("dynamodb"),
            datetime.now(UTC),
        )
    target = os.environ["TARGET"]
    with urllib.request.urlopen(target, timeout=10) as res:
        if (
            res.url != target
            or res.status != 200
            or json.loads(res.read(256)) != {"ok": True}
        ):
            raise RuntimeError("Unexpected relay response")
