"""Prepare a tagged CloudFormation change set for an existing Token Cat relay."""

import argparse
from uuid import uuid4

from relay.build_template import render


def plan_update(client, name):
    stack = client.describe_stacks(StackName=name)["Stacks"][0]
    parameters = {p["ParameterKey"] for p in stack.get("Parameters", [])}
    outputs = {o["OutputKey"] for o in stack.get("Outputs", [])}
    if "CreationKeyHash" not in parameters or "RelayUrl" not in outputs:
        raise ValueError("Expected an existing Token Cat relay stack")

    # CloudFormation replaces the stack's entire tag list when Tags is specified.
    tags = {t["Key"]: t["Value"] for t in stack.get("Tags", [])}
    tags["TokenCatRelay"] = stack["StackName"]
    return client.create_change_set(
        StackName=stack["StackId"],
        ChangeSetName=f"token-cat-{uuid4().hex}",
        ChangeSetType="UPDATE",
        TemplateBody=render(),
        Capabilities=["CAPABILITY_IAM"],
        Parameters=[
            {"ParameterKey": key, "UsePreviousValue": True}
            for key in sorted(parameters)
        ],
        Tags=[{"Key": key, "Value": value} for key, value in tags.items()],
    )["Id"]


if __name__ == "__main__":
    import boto3

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stack")
    parser.add_argument("--region", required=True)
    args = parser.parse_args()
    client = boto3.client("cloudformation", region_name=args.region)
    print("Review this change set in CloudFormation before executing it.")
    print(plan_update(client, args.stack))
