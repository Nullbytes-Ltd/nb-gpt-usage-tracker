"""Manual relay reporting. No timers, credentials, or writes to AWS."""

import json
import re
from dataclasses import dataclass, replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from hashlib import sha256

if __package__:
    from .aws_costs import AwsCli, ControlError, require
else:
    from aws_costs import AwsCli, ControlError, require


AUDITOR = "TokenCatCostAuditor"
KEY = "TokenCatRelay"
INVALID = "Unexpected Cost Explorer data. No total was saved."


def money(n):
    if n is None:
        return "Unavailable"
    if 0 < abs(n) < Decimal("0.00000001"):
        return "Under $0.00000001" if n > 0 else "Credit under $0.00000001"
    return (
        f"${n:,.2f}"
        if n == n.quantize(Decimal(".01"))
        else "$" + format(n, ",.12f").rstrip("0")
    )


def amount(value):
    require(
        isinstance(value, str) and re.fullmatch(r"-?\d{1,15}(?:\.\d{1,12})?", value),
        INVALID,
    )
    return Decimal(value)


def service_name(value):
    require(
        isinstance(value, str)
        and 0 < len(value) <= 180
        and value.isprintable()
        and value.strip() == value,
        INVALID,
    )
    return value


def period(now, previous):
    today = now.astimezone(UTC).date()
    first = today.replace(day=1)
    if previous:
        return (first - timedelta(days=1)).replace(day=1), first
    return first, today + timedelta(days=1)


@dataclass(frozen=True)
class Report:
    fetched: datetime
    start: date
    end: date
    last: date | None
    estimated: bool
    services: dict

    @property
    def total(self):
        return sum(self.services.values(), Decimal(0)) if self.services else None

    @property
    def dynamo(self):
        return self.services.get("Amazon DynamoDB", self.services.get("DynamoDB"))

    def notes(self, view, now):
        result = []
        if now - self.fetched >= timedelta(hours=24):
            result.append("Over 24 hours old. Refresh for a newer snapshot.")
        if self.total is None:
            result.append("No tagged service rows returned. Spending is unknown.")
        elif self.last != self.end - timedelta(days=1):
            result.append("Recent days have no tagged rows.")
        if self.dynamo is None:
            result.append(
                "No tagged DynamoDB row. Check the mailbox tag and billing delay."
            )
        elif self.dynamo == 0:
            result.append("DynamoDB reported zero. This cannot confirm full coverage.")
        if self.start == period(now, False)[0] == period(view.checked, False)[0]:
            relay = view.budgets.get("Relay", {}).get("actual")
            db = view.budgets.get("DynamoDB", {}).get("actual")
            if relay is not None and self.total is not None and relay != self.total:
                result.append(
                    "Relay budget and report differ. Check the dates and AWS billing delays."
                )
            if db is not None and db > 0 and (self.dynamo is None or db > self.dynamo):
                result.append(
                    "The account DynamoDB budget shows more. Other tables, delayed or untagged costs may explain the gap."
                )
        return result

    def encode(self):
        return json.dumps(
            [
                self.fetched.isoformat(),
                self.start.isoformat(),
                self.end.isoformat(),
                self.last.isoformat() if self.last else None,
                self.estimated,
                {k: format(v, "f") for k, v in self.services.items()},
            ]
        )

    @classmethod
    def decode(cls, raw, now, previous):
        try:
            if not isinstance(raw, str) or len(raw) > 65536:
                return None
            stamp, start, end, last, estimated, items = json.loads(raw)
            stamp = datetime.fromisoformat(stamp)
            start, end = date.fromisoformat(start), date.fromisoformat(end)
            last = date.fromisoformat(last) if last is not None else None
            if (
                stamp.utcoffset() != timedelta(0)
                or stamp > now
                or now - stamp > timedelta(days=7)
                or start != period(now, previous)[0]
                or end > period(now, previous)[1]
                or (start, end) != period(stamp, previous)
                or type(estimated) is not bool
                or not isinstance(items, dict)
                or bool(items) != (last is not None)
                or (last and not start <= last < end)
            ):
                return None
            return cls(
                stamp,
                start,
                end,
                last,
                estimated,
                {service_name(k): amount(v) for k, v in items.items()},
            )
        except (ValueError, TypeError, OverflowError, ControlError):
            return None


def parse_report(data, now, previous=False):
    """Reject incomplete pages and conflicting day or currency boundaries."""
    start, end = period(now, previous)
    require(isinstance(data, dict), INVALID)
    require(
        not data.get("NextPageToken"),
        "AWS returned multiple pages. No partial total was saved. Check the full report in AWS.",
    )
    expected = [{"Type": "DIMENSION", "Key": "SERVICE"}]
    require(data.get("GroupDefinitions", expected) == expected, INVALID)
    rows = data.get("ResultsByTime")
    require(isinstance(rows, list), INVALID)
    seen = set()
    totals = {}
    last = None
    estimated = False
    try:
        for row in rows:
            day = date.fromisoformat(row["TimePeriod"]["Start"])
            require(
                start <= day < end
                and day not in seen
                and row["TimePeriod"]["End"] == (day + timedelta(days=1)).isoformat(),
                INVALID,
            )
            seen.add(day)
            require(
                type(row.get("Estimated")) is bool and isinstance(row["Groups"], list),
                INVALID,
            )
            estimated |= row["Estimated"]
            daily = set()
            for group in row["Groups"]:
                keys = group["Keys"]
                require(isinstance(keys, list) and len(keys) == 1, INVALID)
                service = service_name(keys[0])
                metric = group["Metrics"]["UnblendedCost"]
                require(metric["Unit"] == "USD" and service not in daily, INVALID)
                daily.add(service)
                totals[service] = totals.get(service, Decimal(0)) + amount(
                    metric["Amount"]
                )
                last = max(last or day, day)
    except (ValueError, TypeError, KeyError, AttributeError):
        raise ControlError(INVALID) from None
    require(not ("Amazon DynamoDB" in totals and "DynamoDB" in totals), INVALID)
    require(
        not totals or len(seen) == (end - start).days,
        "AWS returned incomplete daily data. No partial total was saved.",
    )
    return Report(now, start, end, last, estimated, totals)


class Explorer:
    def __init__(self, control, view, profile, billing_view="", call=None):
        self.control = control
        self.view = view
        self.target = replace(control.target, profile=profile)
        t = self.target
        require(
            profile != control.target.profile, "Choose the separate auditor profile."
        )
        require(
            not billing_view
            or re.fullmatch(
                rf"arn:aws:billing::{t.account}:billingview/custom-[a-zA-Z0-9-]+",
                billing_view,
            ),
            "Use a custom billing view ARN from the expected account or leave it blank for the primary view.",
        )
        self.billing_view = billing_view
        self.call = call

    def cache_key(self, previous=False):
        scope = [
            self.view.stack_id,
            self.view.principal,
            self.target.profile,
            self.billing_view,
            previous,
        ]
        return "explorer/" + sha256(json.dumps(scope).encode()).hexdigest()

    def verify(self):
        self.control.verify(self.view)
        if self.call is None:
            self.call = AwsCli(self.target)
        who = self.call("sts", "get-caller-identity")
        a = self.target.account
        require(
            who.get("Account") == a
            and re.fullmatch(
                rf"arn:aws:sts::{a}:assumed-role/{AUDITOR}/[^/]+", who.get("Arn", "")
            ),
            "Use the TokenCatCostAuditor role in the verified relay account.",
        )
        return self.call

    def refresh(self, previous=False):
        call = self.verify()
        now = datetime.now(UTC)
        start, end = period(now, previous)
        args = {
            "TimePeriod": {"Start": start.isoformat(), "End": end.isoformat()},
            "Granularity": "DAILY",
            "Metrics": ["UnblendedCost"],
            "GroupBy": [{"Type": "DIMENSION", "Key": "SERVICE"}],
            "Filter": {
                "And": [
                    {
                        "Tags": {
                            "Key": KEY,
                            "Values": [self.target.stack],
                            "MatchOptions": ["EQUALS"],
                        }
                    },
                    {
                        "Dimensions": {
                            "Key": "LINKED_ACCOUNT",
                            "Values": [self.target.account],
                        }
                    },
                ]
            },
        }
        args["BillingViewArn"] = (
            self.billing_view
            or f"arn:aws:billing::{self.target.account}:billingview/primary"
        )
        return parse_report(call("ce", "get-cost-and-usage", **args), now, previous)
