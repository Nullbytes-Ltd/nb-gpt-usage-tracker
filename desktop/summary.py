"""Read-only projection of the v0.1.0 dashboard contract."""

from datetime import datetime, UTC
from decimal import Decimal
from urllib.parse import urlsplit


def origin(value):
    url = urlsplit(value)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or "\\" in value
        or any(c.isspace() for c in value)
        or url.port == 0
        or (
            url.scheme == "http"
            and url.hostname not in ("localhost", "127.0.0.1", "::1")
        )
    ):
        raise ValueError("Use a tracker HTTPS origin or local HTTP")
    return value.rstrip("/")


def total(values):
    known = [x for x in values if x is not None]
    return sum(known) if known else None


def money(n):
    if n is None:
        return "—"
    amount = Decimal(n) / 10**9
    return "$" + (f"{amount:,.4f}" if n >= 100000 else f"{amount:.9f}" if n else "0.00")


def count(n):
    return "—" if n is None else f"{n:,}"


def merge_events(previous, response):
    if not response.get("incremental"):
        previous = {}
    for row in response["events"]:
        previous[(row["source"], row["id"])] = row
    return previous


def countdown(reset, now=None):
    if now is None:
        now = datetime.now(UTC)
    import math

    remaining = math.ceil((datetime.fromisoformat(reset) - now).total_seconds())
    if remaining <= 0:
        return "Awaiting refresh"
    hours, secs = divmod(remaining, 3600)
    minutes, secs = divmod(secs, 60)
    if hours >= 24:
        return f"{hours // 24}d {hours % 24}h {minutes}m"
    return f"{hours:02}:{minutes:02}:{secs:02}"


def summary(data, zone=None):
    now = datetime.fromisoformat(data["now"]).astimezone(UTC)
    if zone is None and data.get("timezone"):
        from zoneinfo import ZoneInfo

        zone = ZoneInfo(data["timezone"])
    local = now.astimezone(zone)
    day = local.date()
    rows = [
        r
        for r in data["events"]
        if (at := datetime.fromisoformat(r["at"])) <= now
        and at.astimezone(zone).date() == day
    ]

    def amount(r):
        return (
            r["input"] + r["output"]
            if None not in (r["input"], r["output"])
            else r.get("reported_total")
        )

    complete = [r for r in rows if amount(r) is not None]
    measured = [r for r in complete if r["quality"] == "measured"]
    tokens = total(amount(r) for r in measured)
    estimates = total(amount(r) for r in complete if r["quality"] == "estimated")
    runs = len({(r["project"], r["agent"], r["execution"]) for r in rows})
    charges = [
        c["usd_nanos"] for c in data["charges"] if c["day"] == now.date().isoformat()
    ]
    equiv = [r["estimate"] for r in rows if r["estimate"] is not None]
    alerts = sorted(
        (b["agent"], b["status"])
        for b in data["budgets"]
        if b["status"] in ("Exceeded", "Warning")
    )
    windows = []
    allowance = None
    for limit in data["limits"]:
        if (
            datetime.fromisoformat(limit["observed"])
            <= now
            < datetime.fromisoformat(limit["reset"])
        ):
            windows.append(
                f"{limit['source']} · {limit['window']} · {limit['used_percent']:g}% used"
            )
            if limit["source"] in ("Codex", "Codex account") and (
                not allowance or limit["window"] == "Weekly"
            ):
                allowance = limit
    bars = [0] * 30
    for r in data["events"]:
        if r["quality"] != "measured" or amount(r) is None:
            continue
        at = datetime.fromisoformat(r["at"])
        minute = int(now.timestamp() // 60 - at.timestamp() // 60)
        if 0 <= minute < 30 and at <= now:
            bars[29 - minute] += amount(r)
    compact = data.get("compact")
    cached = total(r.get("cached") for r in measured)
    cost = total(equiv)
    record_count, measured_count, priced = len(rows), len(measured), len(equiv)
    if compact:
        record_count, measured_count, priced = (
            compact["records"],
            compact["measured"],
            compact["priced"],
        )
        runs, bars, cached = compact["runs"], compact["bars"], compact["cached"]
        tokens = compact["tokens"] if measured_count else None
        estimates = compact["estimated"]
        cost = compact["estimate"] if priced else None
    watch = data.get("watch")
    if watch is not None:
        alerts = [(a["name"], a["detail"]) for a in watch["active"]]
    values = [
        ("Measured · local sources", count(tokens)),
        ("Estimated tokens", count(estimates)),
        ("Executions", count(runs)),
        ("API cost (UTC day)", money(total(charges))),
        ("API equivalent (est.)", money(cost)),
    ]
    coverage = f"{measured_count}/{record_count} measured · {priced} priced · {len(charges)} project charges"
    refresh = data.get("refresh") or {}
    return dict(
        refreshing=bool(refresh.get("running")),
        issues=refresh.get("issues", []),
        last_success=refresh.get("success"),
        read_time=local.strftime("%H:%M:%S"),
        bars=bars,
        allowance=allowance,
        tokens=tokens,
        remaining=round(100 - allowance["used_percent"], 6) if allowance else None,
        runs=runs,
        priced=priced,
        records=record_count,
        watch=watch,
        forecast=data.get("forecast"),
        collector=data.get("collectors", {}).get("Codex", "Off"),
        account=" · ".join(
            str(x)
            for x in [
                (data.get("account") or {}).get(k) for k in ("state", "method", "plan")
            ]
            if x
        ),
        billing=data.get("collectors", {}).get("OpenAI billing", "Off"),
        cached=cached,
        cost=cost,
        actual=total(charges),
        values=values,
        coverage=coverage,
        alerts=alerts,
        windows=windows,
        zone=data.get("timezone") or "local",
        stamp=local.strftime("%d %b · %H:%M ") + (data.get("timezone") or "local"),
        day=day.isoformat(),
        device=data.get("scope") == "device",
        demo=data["demo"],
    )
