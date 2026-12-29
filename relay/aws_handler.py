"""AWS HTTP API v2 adapter. The runtime supplies boto3."""

import base64
import json
import os
import boto3
from mailbox_api import exchange, Declined


class Dynamo:
    def __init__(self):
        self.table = boto3.client("dynamodb")
        self.name = os.environ["TABLE_NAME"]

    def read(self, link):
        result = self.table.get_item(
            TableName=self.name, Key={"id": {"S": link}}, ConsistentRead=True
        )
        if "Item" in result:
            return json.loads(result["Item"]["body"]["S"])

    def write(self, link, version, row):
        options = dict(
            TableName=self.name, ConditionExpression="attribute_not_exists(id)"
        )
        if version:
            options.update(
                ConditionExpression="revision = :v",
                ExpressionAttributeValues={":v": {"S": version}},
            )
        try:
            if row:
                self.table.put_item(
                    **options,
                    Item={
                        "id": {"S": link},
                        "revision": {"S": row["version"]},
                        "expires": {"N": str(row["expires"])},
                        "body": {"S": json.dumps(row, separators=(",", ":"))},
                    },
                )
            else:
                self.table.delete_item(**options, Key={"id": {"S": link}})
        except self.table.exceptions.ConditionalCheckFailedException:
            raise Declined(409)


store = Dynamo()


def handle(event, context):
    if event.get("routeKey") == "GET /health":
        # No link identifiers or user data. Check a reserved, non-link key.
        store.read("health")
        return {
            "statusCode": 200,
            "headers": {
                "cache-control": "no-store",
                "content-type": "application/json",
            },
            "body": '{"ok":true}',
        }
    try:
        body = event.get("body") or ""
        if event.get("isBase64Encoded"):
            body = base64.b64decode(body)
        result = exchange(
            store,
            os.environ["ADMIN_HASH"],
            event["headers"].get("authorization", ""),
            body,
        )
        status = 200
    except Declined as error:
        status = error.args[0]
        result = {"error": "Request declined"}
    return {
        "statusCode": status,
        "headers": {"content-type": "application/json", "cache-control": "no-store"},
        "body": json.dumps(result),
    }
