"""Local aggregates, allowance observations and opt-in budget rules."""

import itertools
from collections import defaultdict
from datetime import UTC, date, datetime, timedelta
from statistics import median

from pydantic import BaseModel, ConfigDict, Field, field_validator

DAY = 86400
parse = datetime.fromisoformat


def amount(row):
    if None not in (row["input"], row["output"]):
        return row["input"] + row["output"]
    return row.get("reported_total")


def week(day):
    return day - timedelta(days=day.weekday())


class Calendar:
    """Rebuild from the ledger on startup. Recompute only changed buckets."""

    def __init__(self, zone):
        self.zone = zone
        self.days = defaultdict(dict)
        self.daily = {}
        self.weekly = {}
        self.latest = None

    def add(self, event, dirty):
        at = parse(event["at"])
        day = at.astimezone(self.zone).date()
        self.days[day][event["source"], event["id"]] = (at, event)
        dirty.add(day)
        self.latest = max(at, self.latest or at)

    @staticmethod
    def totals(rows):
        result = {"records": 0, "measured": 0, "tokens": 0, "priced": 0, "estimate": 0}
        for row in rows:
            result["records"] += 1
            n = amount(row)
            if row["quality"] == "measured" and n is not None:
                result["measured"] += 1
                result["tokens"] += n
            if row["estimate"] is not None:
                result["priced"] += 1
                result["estimate"] += row["estimate"]
        return result

    def update(self, dirty):
        for day in dirty:
            self.daily[day] = self.totals(r for _, r in self.days[day].values())
        for start in {week(d) for d in dirty}:
            days = [self.daily.get(start + timedelta(days=i), {}) for i in range(7)]
            self.weekly[start] = {
                k: sum(d.get(k, 0) for d in days) for k in next(d for d in days if d)
            }

    def since(self, start, now):
        for day, entries in self.days.items():
            if day >= start:
                for at, row in entries.values():
                    if at <= now:
                        yield row

    def rollups(self, now):
        today = now.astimezone(self.zone).date()

        def series(index, start, step):
            out = []
            for key, totals in sorted(index.items()):
                if key < start or key > today:
                    continue
                if self.latest > now and key + timedelta(days=step) > today:
                    totals = self.totals(self.since(key, now))
                out.append(dict(day=key.isoformat(), **totals))
            return out

        return {
            "daily": series(self.daily, today - timedelta(days=34), 1),
            "weekly": series(self.weekly, week(today) - timedelta(weeks=7), 7),
        }

    def compact(self, now):
        today = now.astimezone(self.zone).date()
        bars = [0] * 30
        runs = set()
        cached, estimated = [], []
        rows = []
        minute = int(now.timestamp() // 60)
        for day in {today, (now - timedelta(minutes=30)).astimezone(self.zone).date()}:
            for at, r in self.days.get(day, {}).values():
                if at > now:
                    continue
                n = amount(r)
                age = minute - int(at.timestamp() // 60)
                if r["quality"] == "measured" and n is not None and 0 <= age < 30:
                    bars[29 - age] += n
                if day != today:
                    continue
                rows.append(r)
                runs.add((r["project"], r["agent"], r["execution"]))
                if r["quality"] == "estimated" and n is not None:
                    estimated.append(n)
                if (
                    r["quality"] == "measured"
                    and n is not None
                    and r.get("cached") is not None
                ):
                    cached.append(r["cached"])
        return dict(
            **self.totals(rows),
            runs=len(runs),
            bars=bars,
            cached=sum(cached) if cached else None,
            estimated=sum(estimated) if estimated else None,
        )


def cycles(samples):
    """Anchor skew to the first reading. Never chain drift across resets."""
    groups = []
    anchor = prior_reset = None
    for row in sorted(samples, key=lambda x: parse(x["observed"])):
        observed, reset = parse(row["observed"]), parse(row["reset"])
        if observed >= reset:
            continue
        if (
            anchor is None
            or prior_reset is None
            or abs((reset - anchor).total_seconds()) > 5
            or observed >= prior_reset
            or row["used_percent"] < groups[-1][-1]["used_percent"]
        ):
            groups.append([])
            anchor = reset
        groups[-1].append(row)
        prior_reset = reset
    return groups


def forecast(history, limits, profile, now):
    live = next(
        (
            w
            for w in limits
            if w["source"] in ("Codex account", "Codex")
            and w["window"] == "Weekly"
            and parse(w["observed"]) <= now < parse(w["reset"])
        ),
        None,
    )
    if not live:
        return None
    source = live["source"]
    if source == "Codex account" and profile:
        source += " · " + profile
    samples = [
        s
        for s in history
        if s["source"] == source
        and s["window"] == "Weekly"
        and parse(s["observed"]) <= parse(live["observed"])
    ]
    if not samples or parse(samples[-1]["observed"]) != parse(live["observed"]):
        samples.append(dict(live, source=source))
    series = cycles(samples)
    if not series:
        return None
    current = series[-1]
    end = parse(live["observed"])
    reset = parse(live["reset"])
    left = 100 - live["used_percent"]
    span = (end - parse(current[0]["observed"])).total_seconds()

    # Sparse observations can support a sustainable daily target, not a projection.
    def rate(g):
        seconds = (parse(g[-1]["observed"]) - parse(g[0]["observed"])).total_seconds()
        if len(g) < 3 or seconds < 3600:
            return None
        return (g[-1]["used_percent"] - g[0]["used_percent"]) * DAY / seconds

    previous = [
        rate(g)
        for g in series[:-1]
        if parse(g[-1]["reset"]) <= parse(current[0]["observed"])
    ]
    previous = [v for v in previous if v is not None][-4:]
    base = median(previous) if previous else None
    stale = (now - end).total_seconds() > 3600
    pace = None if stale else rate(current)
    eta = None
    if pace and left / pace < (reset - end).total_seconds() / DAY:
        eta = (end + timedelta(days=left / pace)).isoformat()
    recent = [
        s for s in current if (end - parse(s["observed"])).total_seconds() <= 6 * 3600
    ]
    gaps = [
        (parse(b["observed"]) - parse(a["observed"])).total_seconds()
        for a, b in itertools.pairwise(current)
    ]
    confidence = (
        "Stale"
        if stale
        else "Insufficient"
        if pace is None
        else "Low"
        if span < 6 * 3600 or max(gaps, default=0) > 6 * 3600
        else "High"
        if span >= DAY and len(current) >= 24 and max(gaps, default=0) <= 3600
        else "Moderate"
    )
    return {
        "observed": live["observed"],
        "reset": live["reset"],
        "left": left,
        "daily_target": None
        if stale
        else min(left, left * DAY / (reset - now).total_seconds()),
        "pace": pace,
        "recent": None if stale else rate(recent),
        "previous": base,
        "weeks": len(previous),
        "exhaustion": eta,
        "confidence": confidence,
        "samples": len(current),
    }


class Rules(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    # Limits in USD cents. Zero is explicitly off.
    actual: list[int] = Field(
        default_factory=lambda: [0, 0, 0], min_length=3, max_length=3
    )
    equivalent: list[int] = Field(
        default_factory=lambda: [0, 0, 0], min_length=3, max_length=3
    )
    notifications: bool = True
    cooldown: int = Field(default=60, ge=1, le=1440)
    spike: int = Field(default=0, ge=0, le=1000000000000)
    acceleration: int = Field(default=0, ge=0, le=1000)
    low: int = Field(default=0, ge=0, le=100)

    @field_validator("actual", "equivalent")
    @classmethod
    def limits(cls, values):
        if not all(0 <= v <= 100000000 for v in values):
            raise ValueError("Invalid USD limit")
        return values


def evaluate(rules, cal, charges, forecast, now):
    conditions = []
    balances = []
    for basis, zone in (("actual", UTC), ("equivalent", cal.zone)):
        today = now.astimezone(zone).date()
        for label, start, limit in zip(
            ("Daily", "Weekly", "Monthly"),
            (today, week(today), today.replace(day=1)),
            rules[basis],
        ):
            if not limit:
                continue
            missing = 0
            if basis == "actual":
                amounts = [
                    c["usd_nanos"]
                    for c in charges
                    if start <= date.fromisoformat(c["day"]) <= today
                ]
            else:
                amounts = []
                for d, entry in cal.daily.items():
                    if not start <= d <= today:
                        continue
                    if cal.latest > now:
                        entry = cal.totals(
                            r for at, r in cal.days[d].values() if at <= now
                        )
                    if entry["priced"]:
                        amounts.append(entry["estimate"])
                    missing += entry["records"] - entry["priced"]
            value = sum(amounts) if amounts else None
            name = label + (" billed API" if basis == "actual" else " API equivalent")
            reached = value is not None and value >= limit * 10000000
            balances.append(
                {
                    "name": name,
                    "value": value,
                    "limit": limit,
                    "missing": missing,
                    "reached": reached,
                }
            )
            if reached:
                conditions.append(
                    (name, str(start), f"${value / 1e9:,.2f} of ${limit / 100:,.2f}")
                )
    if rules["spike"]:
        start = now - timedelta(minutes=15)
        n = sum(
            amount(r) or 0
            for r in cal.since(start.astimezone(cal.zone).date(), now)
            if parse(r["at"]) > start and r["quality"] == "measured"
        )
        if n >= rules["spike"]:
            conditions.append(
                ("Usage spike", "rolling", f"{n:,} measured tokens in 15 min")
            )
    if forecast and forecast["confidence"] != "Stale":
        f = forecast
        if rules["low"] and f["left"] <= rules["low"]:
            conditions.append(("Weekly allowance", "weekly", f"{f['left']:g}% left"))
        base = f["previous"] if f["previous"] is not None else f["pace"]
        if (
            rules["acceleration"]
            and base
            and f["recent"] is not None
            and f["recent"] >= base * (1 + rules["acceleration"] / 100)
        ):
            conditions.append(
                ("Faster allowance use", "weekly", f"{f['recent']:.1f} points/day")
            )
    return balances, conditions
