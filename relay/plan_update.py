"""Prepare a tagged CloudFormation change set for an existing Token Cat relay."""

import argparse
from uuid import uuid4

from relay.build_template import render


def plan_update(client, name, budget_pause=None):
    stack = client.describe_stacks(StackName=name)["Stacks"][0]
    parameters = {p["ParameterKey"] for p in stack.get("Parameters", [])}
    outputs = {o["OutputKey"] for o in stack.get("Outputs", [])}
    if "CreationKeyHash" not in parameters or "RelayUrl" not in outputs:
        raise ValueError("Expected an existing Token Cat relay stack")

    values = [
        {"ParameterKey": key, "UsePreviousValue": True}
        for key in sorted(parameters)
        if key != "EnableBudgetPause" or budget_pause is None
    ]
    if budget_pause is not None:
        values.append(
            {
                "ParameterKey": "EnableBudgetPause",
                "ParameterValue": str(budget_pause).lower(),
            }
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
    args = parser.parse_args()
    client = boto3.client("cloudformation", region_name=args.region)
    print("Review this change set in CloudFormation before executing it.")
    print(plan_update(client, args.stack, args.budget_pause))
