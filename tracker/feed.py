"""A restart-scoped cursor over transactionally indexed record changes."""

from collections import defaultdict
from datetime import datetime
import json
import secrets
from threading import Lock

from .domain import pricing_gap
from .insights import Calendar, forecast, evaluate
from sqlalchemy import Column, Table, String, Integer, select, and_
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.dialects.postgresql import insert as pg_insert


def revision_table(schema):
    return Table(
        "record_revisions",
        schema,
        Column("kind", String(24), primary_key=True),
        Column("identity", String(700), primary_key=True),
        Column("revision", Integer, nullable=False, index=True),
    )


def mark(conn, table, keys):
    # The counter row serializes commits even when several API workers write.
    insert = pg_insert if conn.dialect.name == "postgresql" else sqlite_insert
    key = [table.c.kind, table.c.identity]
    stmt = insert(table).values(kind="clock", identity="", revision=1)
    conn.execute(
        stmt.on_conflict_do_update(
            index_elements=key, set_={"revision": table.c.revision + 1}
        )
    )
    rev = conn.scalar(select(table.c.revision).where(table.c.kind == "clock"))
    stmt = insert(table).on_conflict_do_update(
        index_elements=key, set_={"revision": rev}
    )
    conn.execute(
        stmt,
        [dict(kind=kind, identity=identity, revision=rev) for kind, identity in keys],
    )


COUNTERS = (
    "skipped",
    "malformed",
    "repeats",
    "resets",
    "regressions",
    "inconsistent",
    "gaps",
    "inherited",
)


class Feed:
    def __init__(self, db, records, index, zone=None):
        self.calendar = Calendar(zone)
        self.samples = {}
        self.history_changed = True
        self.db = db
        self.records = records
        self.index = index
        self.epoch = secrets.token_hex(12)
        self.lock = Lock()
        self.version = -1
        self.rows = defaultdict(dict)
        self.event_versions = {}
        self.events = []
        self.diagnostics = {}

    def refresh(self):
        r, i = self.records, self.index
        with self.db.connect() as conn:
            end = conn.scalar(select(i.c.revision).where(i.c.kind == "clock")) or 0
            if end == self.version:
                return
            if self.version < 0:
                query = select(r.c.kind, r.c.identity, r.c.payload)
            else:
                query = (
                    select(r.c.kind, r.c.identity, r.c.payload)
                    .join(i, and_(r.c.kind == i.c.kind, r.c.identity == i.c.identity))
                    .where(i.c.revision > self.version)
                )
            changed = list(conn.execute(query.where(r.c.kind != "sample")))
        dirty = set()
        for kind, key, value in changed:
            if kind == "history":
                self.history_changed = True
            if kind == "checkpoint":
                value = {
                    **{k: value.get(k, 0) for k in COUNTERS},
                    "last_good": value.get("last_good", ""),
                    "last_issue": value.get("last_issue", ""),
                }
            self.rows[kind][key] = (end, value)
            if kind == "event":
                dirty.add((value["source"], value["id"]))
            elif kind == "origin":
                dirty.add(("Codex local", value["id"]))
        if dirty:
            buckets = set()
            for source, identity in dirty:
                key = json.dumps(
                    [source, identity], ensure_ascii=False, separators=(",", ":")
                )
                if key not in self.rows["event"]:
                    continue
                event = dict(self.rows["event"][key][1])
                origin = self.rows["origin"].get(
                    json.dumps(identity, ensure_ascii=False)
                )
                if source == "Codex local" and origin:
                    event.update(origin[1])
                if event.get("estimate") is None:
                    event["pricing_gap"] = pricing_gap(event)
                self.event_versions[(source, identity)] = (end, event)
                self.calendar.add(event, buckets)
            self.calendar.update(buckets)
            self.events = sorted(
                (r for _, r in self.event_versions.values()),
                key=lambda x: x["at"],
                reverse=True,
            )
        self.version = end

    def insights(self, limits, profile, charges, rules, now, compact):
        with self.lock:
            if self.history_changed:
                self.samples = sorted(
                    [
                        row
                        for _, row in self.rows["history"].values()
                        if row["window"] == "Weekly"
                    ],
                    key=lambda w: w["observed"],
                )
                self.history_changed = False
                self.forecast_key = None
            key = (profile, repr(limits), int(now.timestamp() / 60))
            if self.forecast_key != key or (
                self.projection
                and datetime.fromisoformat(self.projection["reset"]) <= now
            ):
                self.projection = forecast(self.samples, limits, profile, now)
                self.forecast_key = key
            balances, alerts = evaluate(
                rules, self.calendar, charges, self.projection, now
            )
            return (
                self.projection,
                balances,
                alerts,
                (self.calendar.compact(now) if compact else self.calendar.rollups(now)),
            )

    def read(
        self, since, widget, *, compact=False, cutoff=None, details=True, history=True
    ):
        with self.lock:
            self.refresh()
            epoch, _, seq = (since or "").partition(".")
            rev = (
                int(seq)
                if epoch == self.epoch
                and seq.isascii()
                and seq.isdigit()
                and len(seq) <= 15
                else -1
            )
            if rev > self.version:
                rev = -1

            def values(kind, after=-1):
                if after == self.version:
                    return []
                return [v for n, v in self.rows[kind].values() if n > after]

            events = (
                []
                if compact
                else self.events
                if rev < 0
                else [v for n, v in self.event_versions.values() if n > rev]
                if rev != self.version
                else []
            )
            if cutoff is not None:
                events = [r for r in events if r["at"][:10] >= cutoff]
            activity = [] if widget or not details else values("activity", rev)
            if cutoff:
                activity = [a for a in activity if a["at"][:10] >= cutoff]
            data = dict(
                cursor=f"{self.epoch}.{self.version}",
                incremental=rev >= 0,
                events=events,
                activity=activity,
                history=[]
                if widget or not details or not history
                else values("history", rev),
                diagnostics={
                    **{k: sum(r[k] for r in values("checkpoint")) for k in COUNTERS},
                    **{
                        k: max((r[k] for r in values("checkpoint")), default="") or None
                        for k in ("last_issue", "last_good")
                    },
                    "files": len(self.rows["checkpoint"]),
                },
            )
            return (
                self.events,
                values("charge"),
                values("limit"),
                values("budget"),
                data,
            )
