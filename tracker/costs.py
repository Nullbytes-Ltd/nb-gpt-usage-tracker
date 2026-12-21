"""Convert one completed, project-grouped OpenAI Costs bucket to PUT bodies."""

import json
import sys
from datetime import UTC, datetime
from decimal import Decimal

from .domain import Charge


def convert(bucket):
    start = bucket["start_time"]
    if (
        start % 86400
        or bucket["end_time"] != start + 86400
        or bucket["end_time"] > datetime.now(UTC).timestamp()
    ):
        raise ValueError("Expected a completed UTC day")
    totals = {}
    for row in bucket["results"]:
        project = row["project_id"]
        amount = row["amount"]
        if not project or amount["currency"].lower() != "usd":
            raise ValueError("Expected project-grouped USD")
        n = Decimal(str(amount["value"])) * 10**9
        if not n.is_finite() or n != n.to_integral_value():
            raise ValueError("Unsupported precision")
        totals[project] = totals.get(project, 0) + int(n)
    return [
        Charge(
            project=k,
            day=datetime.fromtimestamp(start, UTC).date(),
            usd_nanos=v,
            reference=f"OpenAI Costs {start}",
        )
        for k, v in totals.items()
    ]


if __name__ == "__main__":
    for charge in convert(json.load(sys.stdin, parse_float=Decimal)):
        print(charge.model_dump_json())
