"""Generate reviewable, relay-specific IAM documents. Never applies them."""

import argparse
import json
import re
from pathlib import Path
from types import SimpleNamespace

from desktop.aws_costs import AwsCli, Target, require
from desktop.cost_explorer import AUDITOR, KEY
from desktop.cost_tags import inventory, tag_reads


def documents(target, user, stack_id, ids, billing_view, *, allow_primary=False):
    a = target.account
    r = target.region
    require(
        re.fullmatch(r"[\w+=,.@-]{1,64}", user, re.ASCII),
        "Use an IAM user name without a path.",
    )
    require(
        re.fullmatch(
            rf"arn:aws:cloudformation:{r}:{a}:stack/{target.stack}/[a-zA-Z0-9-]+",
            stack_id,
        ),
        "Wrong stack.",
    )
    require(
        (allow_primary and billing_view == f"arn:aws:billing::{a}:billingview/primary")
        or re.fullmatch(
            rf"arn:aws:billing::{a}:billingview/custom-[a-zA-Z0-9-]+", billing_view
        ),
        "Supply a dedicated custom billing view in the same account.",
    )
    require(
        all(re.fullmatch(r"[-a-zA-Z0-9_/:+=.@$]+", item) for item in ids.values()),
        "Unexpected resource identifier.",
    )
    require(
        ids["OperatorAlerts"].startswith(f"arn:aws:sns:{r}:{a}:"), "Unexpected topic."
    )
    require(
        ids["GatewayApiGatewayDefaultStage"].endswith("$default"),
        "Check the API stage.",
    )
    reads = list(tag_reads(target, ids))
    require(
        {s.name for s in reads} == set(ids),
        "Review the stack inventory before granting access.",
    )
    trust = {
        "Version": "2012-10-17",
        "Statement": [
            {
                "Effect": "Allow",
                "Principal": {"AWS": f"arn:aws:iam::{a}:user/{user}"},
                "Action": "sts:AssumeRole",
                "Condition": {"Bool": {"aws:MultiFactorAuthPresent": "true"}},
            }
        ],
    }

    def read(action, resource):
        return {"Effect": "Allow", "Action": action, "Resource": resource}

    statements = [
        read("ce:GetCostAndUsage", billing_view),
        read("ce:ListCostAllocationTags", "*"),
    ]
    statements.extend(read(s.permission, s.resource) for s in reads)
    return trust, {"Version": "2012-10-17", "Statement": statements}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "profile",
        "account",
        "region",
        "stack",
        "user",
        "billing-view",
        "out",
    ):
        parser.add_argument("--" + name, required=True)
    parser.add_argument(
        "--allow-primary",
        action="store_true",
        help="Allow read access to all costs in this account's primary billing view",
    )
    args = parser.parse_args()
    t = Target(args.profile, args.account, args.region, args.stack)
    call = AwsCli(t)
    require(
        call("sts", "get-caller-identity")["Account"] == t.account, "Wrong AWS account."
    )
    stack = call("cloudformation", "describe-stacks", StackName=t.stack)["Stacks"][0]
    require(
        {"Key": KEY, "Value": t.stack} in stack["Tags"], "Expected relay tag missing."
    )
    view = call("billing", "get-billing-view", arn=args.billing_view)["billingView"]
    require(
        view["arn"] == args.billing_view
        and (
            (args.allow_primary and view["billingViewType"] == "PRIMARY")
            or (
                view["billingViewType"] == "CUSTOM"
                and view["sourceViewCount"] == 1
                and view["dataFilterExpression"]
                == {"tags": {"key": KEY, "values": [t.stack]}}
            )
        ),
        "Check the custom billing view filter and source.",
    )
    ids = inventory(
        SimpleNamespace(call=call), SimpleNamespace(stack_id=stack["StackId"])
    )
    trust, policy = documents(
        t,
        args.user,
        stack["StackId"],
        ids,
        args.billing_view,
        allow_primary=args.allow_primary,
    )
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=False)
    for name, doc in (("trust", trust), ("policy", policy)):
        (out / (name + ".json")).write_text(
            json.dumps(doc, indent=2) + "\n", encoding="utf-8"
        )
    print(f"Review both IAM documents for {AUDITOR} locally. No AWS changes made.")


if __name__ == "__main__":
    main()
