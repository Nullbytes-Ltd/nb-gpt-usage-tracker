"""Prepare a tagged CloudFormation change set for an existing Token Cat relay."""

import argparse
import re
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from relay.build_template import render


def monthly_amount(value):
    try:
        amount = Decimal(str(value))
        if (
            amount.is_finite()
            and amount >= Decimal("0.01")
            and amount == amount.quantize(Decimal("0.01"))
        ):
            return format(amount, ".2f")
    except InvalidOperation:
        pass
    raise ValueError("Enter a positive USD amount in whole cents.")


def plan_update(
    client, name, budget_pause=None, monthly_budget_usd=None, *, cost_admin_role=None
):
    stack = client.describe_stacks(StackName=name)["Stacks"][0]
    parameters = {p["ParameterKey"] for p in stack.get("Parameters", [])}
    outputs = {o["OutputKey"] for o in stack.get("Outputs", [])}
    if "CreationKeyHash" not in parameters or "RelayUrl" not in outputs:
        raise ValueError("Expected an existing Token Cat relay stack")

    overrides = {}
    if cost_admin_role is not None:
        if not re.fullmatch(r"[a-zA-Z0-9+=,.@_-]{0,64}", cost_admin_role):
            raise ValueError(
                "Use the exact IAM role name or an empty string to disable access."
            )
        overrides["CostAdminRoleName"] = cost_admin_role
    if budget_pause is not None:
        overrides["EnableBudgetPause"] = str(budget_pause).lower()
    if monthly_budget_usd is not None:
        overrides["MonthlyBudgetUSD"] = monthly_amount(monthly_budget_usd)
    values = [
        {"ParameterKey": key, "UsePreviousValue": True}
        for key in sorted(parameters - overrides.keys())
    ]
    values.extend(
        {"ParameterKey": key, "ParameterValue": value}
        for key, value in overrides.items()
    )

    # CloudFormation replaces the stack's entire tag list when Tags is specified.
    tags = {t["Key"]: t["Value"] for t in stack.get("Tags", [])}
    tags["TokenCatRelay"] = stack["StackName"]
    return client.create_change_set(
        StackName=stack["StackId"],
        ChangeSetName=f"token-cat-{uuid4().hex}",
        ChangeSetType="UPDATE",
        TemplateBody=render(),
        Capabilities=["CAPABILITY_IAM"],
        Parameters=values,
        Tags=[{"Key": key, "Value": value} for key, value in tags.items()],
    )["Id"]


if __name__ == "__main__":
    import boto3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stack")
    parser.add_argument("--region", required=True)
    parser.add_argument(
        "--budget-pause", action=argparse.BooleanOptionalAction, default=None
    )
    parser.add_argument(
        "--monthly-budget-usd",
        type=monthly_amount,
        help="Set the relay budget in USD, e.g. 2.50",
    )
    parser.add_argument(
        "--cost-admin-role",
        help="Set the desktop panel's IAM role name. An empty value disables access.",
    )
    args = parser.parse_args()
    client = boto3.client("cloudformation", region_name=args.region)
    print("Review this change set in CloudFormation before executing it.")
    print(
        plan_update(
            client,
            args.stack,
            args.budget_pause,
            args.monthly_budget_usd,
            cost_admin_role=args.cost_admin_role,
        )
    )
