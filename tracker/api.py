import json
import os
import secrets
from contextlib import asynccontextmanager
from . import collect
from datetime import UTC, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import JSON, Column, MetaData, String, Table, create_engine, select
from sqlalchemy.exc import IntegrityError

from .domain import Budget, Charge, Event, Limit, OpenAI, prices
from .mock import demo

schema = MetaData()
records = Table(
    "records",
    schema,
    Column("kind", String(24), primary_key=True),
    Column("identity", String(700), primary_key=True),
    Column("payload", JSON, nullable=False),
)


def assess(b, rows, now):
    today = now.date()
    start = {
        "daily": today,
        "weekly": today - timedelta(days=today.weekday()),
        "monthly": today.replace(day=1),
    }[b["period"]]
    selected = [
        r
        for r in rows
        if r["agent"] == b["agent"]
        and start.isoformat() <= r["at"]
        and datetime.fromisoformat(r["at"]) <= now
    ]
    known = [
        r["input"] + r["output"]
        for r in selected
        if r["quality"] == "measured" and None not in (r["input"], r["output"])
    ]
    used = sum(known) if known else None
    status = (
        "Unavailable"
        if used is None
        else "Exceeded"
        if used >= b["tokens"]
        else "Warning"
        if used * 100 >= b["warn"] * b["tokens"]
        else "Below threshold"
    )
    return dict(**b, used=used, status=status, excluded=len(selected) - len(known))


def create(
    url=None,
    token=None,
    *,
    desktop_router=None,
    sessions=None,
    extra=(),
    account=None,
    reports=None,
):
    status = {"Codex": "Off", "OpenAI billing": "Off"}

    @asynccontextmanager
    async def lifespan(app):
        shutdown = collect.start(
            ingest,
            record_limit,
            record_charge,
            status,
            sessions=sessions,
            extra=extra,
            origin=record_origin,
        )
        try:
            yield
        finally:
            shutdown()
            db.dispose()

    app = FastAPI(title="Token Cat", version="0.3.1", lifespan=lifespan)
    if desktop_router is not None:
        app.include_router(desktop_router)
    db = create_engine(url or os.getenv("DATABASE_URL", "sqlite:///usage.db"))
    schema.create_all(db)
    key = token if token is not None else os.getenv("TRACKER_TOKEN", "")
    if not key and (
        sessions
        or extra
        or account is not None
        or os.getenv("NB_CODEX_SESSIONS")
        or os.getenv("NB_OPENAI_ADMIN_KEY")
    ):
        raise ValueError(
            "Set TRACKER_TOKEN before enabling local telemetry or billing sync"
        )

    def authorize(request: Request):
        if key and not secrets.compare_digest(
            request.headers.get("authorization", "").encode(),
            ("Bearer " + key).encode(),
        ):
            raise HTTPException(401, "Tracker token required")

    auth = [Depends(authorize)]

    def put(kind, identity, payload, replace=False, automated=False):
        ident = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        if len(ident) > 700:
            raise HTTPException(422, "Identity too long")
        where = (records.c.kind == kind) & (records.c.identity == ident)
        try:
            with db.begin() as conn:
                old = conn.scalar(select(records.c.payload).where(where))
                if old is not None:
                    if old == payload:
                        return old
                    if automated and kind == "origin":
                        return old
                    if (
                        automated
                        and kind == "charge"
                        and old["reference"] != payload["reference"]
                    ):
                        raise ValueError("Manual charge exists")
                    if kind == "event" and all(
                        old.get(k) == v
                        for k, v in payload.items()
                        if k not in ("estimate", "version")
                    ):
                        return old
                    if kind == "limit" and datetime.fromisoformat(
                        old["observed"]
                    ) > datetime.fromisoformat(payload["observed"]):
                        if automated:
                            return old
                        raise HTTPException(409, "Outdated observation")
                    if not replace:
                        raise HTTPException(409, "Conflicting record")
                    conn.execute(records.update().where(where).values(payload=payload))
                else:
                    conn.execute(
                        records.insert().values(
                            kind=kind, identity=ident, payload=payload
                        )
                    )
        except IntegrityError:
            raise HTTPException(409, "Concurrent write, retry")
        return payload

    def record_origin(item, client):
        put("origin", item.id, {"id": item.id, "client": client}, automated=True)

    def record_limit(data):
        put(
            "limit",
            [data.source, data.window],
            data.model_dump(mode="json"),
            True,
            True,
        )

    def record_charge(data):
        put(
            "charge",
            [data.project, str(data.day)],
            data.model_dump(mode="json"),
            True,
            True,
        )

    @app.post("/api/events", dependencies=auth)
    def ingest(event: Event):
        return put("event", [event.source, event.id], event.snapshot())

    @app.post("/api/openai", dependencies=auth)
    def openai(data: OpenAI):
        try:
            event = data.normalize()
        except ValueError:
            raise HTTPException(422, "Inconsistent usage")
        return ingest(event)

    @app.put("/api/charges", dependencies=auth)
    def charge(data: Charge):
        return put(
            "charge", [data.project, str(data.day)], data.model_dump(mode="json"), True
        )

    @app.put("/api/limits", dependencies=auth)
    def limit(data: Limit):
        return put(
            "limit", [data.source, data.window], data.model_dump(mode="json"), True
        )

    @app.put("/api/budgets", dependencies=auth)
    def budget(data: Budget, demo_mode: bool = False):
        return put(
            "sample" if demo_mode else "budget", data.agent, data.model_dump(), True
        )

    @app.get("/api/dashboard", dependencies=auth)
    def dashboard(demo_mode: bool = False):
        now = datetime.now(UTC)
        buckets = {
            k: []
            for k in (
                ["sample"]
                if demo_mode
                else ["event", "charge", "budget", "limit", "origin"]
            )
        }
        with db.connect() as conn:
            for kind, row in conn.execute(
                select(records.c.kind, records.c.payload).where(
                    records.c.kind.in_(list(buckets))
                )
            ):
                buckets[kind].append(row)
        if demo_mode:
            events, charges, limits = demo(now)
            budgets = buckets["sample"]
            if not any(b["agent"] == "Code reviewer" for b in budgets):
                budgets.append(
                    dict(agent="Code reviewer", tokens=45000, warn=80, period="daily")
                )
        else:
            events, charges, limits, budgets = map(
                buckets.get, ["event", "charge", "limit", "budget"]
            )
            origins = {row["id"]: row["client"] for row in buckets["origin"]}
            for event in events:
                if event["source"] == "Codex local" and event["id"] in origins:
                    event["client"] = origins[event["id"]]
        profile = None if demo_mode or account is None else account()
        if profile and profile.get("windows"):
            limits = profile["windows"] + [
                row for row in limits if row["source"] != "Codex"
            ]
        return dict(
            now=now,
            account=profile,
            reports=reports(events) if reports and not demo_mode else None,
            scope="demo"
            if demo_mode
            else "device"
            if desktop_router is not None
            else "tracker",
            collectors={} if demo_mode else dict(status),
            events=sorted(events, key=lambda e: e["at"], reverse=True),
            charges=charges,
            limits=limits,
            budgets=[assess(b, events, now) for b in budgets],
            prices=prices,
            demo=demo_mode,
        )

    dist = Path(__file__).resolve().parents[1] / "frontend/dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
