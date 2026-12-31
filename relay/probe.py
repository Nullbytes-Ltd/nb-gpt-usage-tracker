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
    boundary = int(end.timestamp())
    delay = int(os.environ.get("RECOVERY_DELAY", "0"))
    if delay not in (0, 15, 30, 60):
        raise RuntimeError("Unexpected recovery delay")
    reset = boundary + delay * 60
    name = os.environ["BUDGET_NAME"]
    table_name = os.environ["TABLE_NAME"]
    key = {"id": {"S": "budget"}}
    flag = table.get_item(TableName=table_name, Key=key, ConsistentRead=True)
    if int(flag.get("Item", {}).get("expires", {}).get("N", "0")) >= boundary:
        return  # A downward correction must not reopen a paused month.

    # Monthly history covers the current and previous 12 months. A dated
    # actual prevents stale December spend from immediately pausing January.
    history = budgets.describe_budget_performance_history(
        AccountId=os.environ["ACCOUNT_ID"], BudgetName=name, MaxResults=100
    )["BudgetPerformanceHistory"]
    # AWS can omit TimeUnit on the history of a FilterExpression budget.
    # Validate missing metadata against the actual budget, never infer it.
    definition = None
    if not history.get("TimeUnit") or not history.get("BudgetType"):
        definition = budgets.describe_budget(
            AccountId=os.environ["ACCOUNT_ID"], BudgetName=name
        )["Budget"]
    if (
        history.get("BudgetName") != name
        or history.get("TimeUnit", "MONTHLY") != "MONTHLY"
        or history.get("BudgetType", "COST") != "COST"
        or (
            definition is not None
            and (
                definition.get("BudgetName") != name
                or definition.get("TimeUnit") != "MONTHLY"
                or definition.get("BudgetType") != "COST"
            )
        )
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
        # Read the operator's budget, never a limit supplied by a paired device.
        # AWS may omit BudgetedAmount in a new period.
        budgeted = record.get("BudgetedAmount")
        if not budgeted:
            if definition is None:
                definition = budgets.describe_budget(
                    AccountId=os.environ["ACCOUNT_ID"], BudgetName=name
                )["Budget"]
            budgeted = definition["BudgetLimit"]
        limit = Decimal(budgeted["Amount"])
        if budgeted["Unit"] != "USD" or not limit.is_finite() or limit <= 0:
            raise RuntimeError("Invalid monthly relay budget")
        if amount >= limit:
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
