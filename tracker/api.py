import json
import os
import secrets
from contextlib import asynccontextmanager, contextmanager
import threading
from . import collect
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import JSON, Column, MetaData, String, Table, create_engine, select
from sqlalchemy.exc import IntegrityError

from .domain import Budget, Charge, Event, Limit, OpenAI, prices
from .mock import demo
from .refresh import Refresh
from .feed import Feed, mark, revision_table
from .insights import Rules

schema = MetaData()
records = Table(
    "records",
    schema,
    Column("kind", String(24), primary_key=True),
    Column("identity", String(700), primary_key=True),
    Column("payload", JSON, nullable=False),
)


revisions = revision_table(schema)


def assess(b, rows, now, zone=UTC):
    today = now.astimezone(zone).date()
    start = {
        "daily": today,
        "weekly": today - timedelta(days=today.weekday()),
        "monthly": today.replace(day=1),
    }[b["period"]]
    selected = [
        r
        for r in rows
        if r["agent"] == b["agent"]
        and start <= datetime.fromisoformat(r["at"]).astimezone(zone).date()
        and datetime.fromisoformat(r["at"]) <= now
    ]
    known = [
        r["input"] + r["output"]
        if None not in (r["input"], r["output"])
        else r["reported_total"]
        for r in selected
        if r["quality"] == "measured"
        and (
            None not in (r["input"], r["output"]) or r.get("reported_total") is not None
        )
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
    on_poll=None,
    on_refresh=None,
    timezone=None,
):
    zone_name = timezone if timezone is not None else os.getenv("TRACKER_TIMEZONE", "")
    zone = ZoneInfo(zone_name) if zone_name else UTC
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
            activity=record_activity,
            checkpoints=checkpoint,
            batch=transaction,
        )
        app.state.backfill = shutdown.backfill
        app.state.refresh = Refresh(
            shutdown.refresh,
            (lambda: on_refresh(feed.read(None, True)[0])) if on_refresh else None,
        )
        try:
            yield
        finally:
            app.state.refresh.close()
            shutdown()
            db.dispose()

    app = FastAPI(title="Token Cat", version="0.7.1", lifespan=lifespan)
    if desktop_router is not None:
        app.include_router(desktop_router)
    db = create_engine(url or os.getenv("DATABASE_URL", "sqlite:///usage.db"))
    schema.create_all(db)
    feed = Feed(
        db, records, revisions, zone if zone_name or desktop_router is None else None
    )
    watch_lock = threading.Lock()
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

    pending = threading.local()

    @contextmanager
    def transaction():
        if getattr(pending, "connection", None) is not None:
            yield pending.connection
            return
        with db.begin() as conn:
            pending.connection = conn
            pending.keys = set()
            try:
                yield conn
                if pending.keys:
                    mark(conn, revisions, pending.keys)
            finally:
                pending.connection = None
                pending.keys.clear()

    def put(kind, identity, payload, replace=False, automated=False):
        ident = json.dumps(identity, ensure_ascii=False, separators=(",", ":"))
        if len(ident) > 700:
            raise HTTPException(422, "Identity too long")
        where = (records.c.kind == kind) & (records.c.identity == ident)
        try:
            with transaction() as conn:
                old = conn.scalar(select(records.c.payload).where(where))
                if old is not None:
                    if old == payload:
                        return old
                    if automated and kind == "origin":
                        if "background" in old:
                            return old
                        payload["client"] = old["client"]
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
                if kind != "sample":
                    pending.keys.add((kind, ident))
        except IntegrityError:
            raise HTTPException(409, "Concurrent write, retry")
        return payload

    def record_origin(item, client, window, background):
        put(
            "origin",
            item.id,
            dict(
                id=item.id, client=client, context_window=window, background=background
            ),
            True,
            True,
        )

    def checkpoint(key, state=None):
        if state is not None:
            return put("checkpoint", key, state, True, True)
        with db.connect() as conn:
            return conn.scalar(
                select(records.c.payload).where(
                    records.c.kind == "checkpoint",
                    records.c.identity == json.dumps(key),
                )
            )

    def record_activity(row):
        put("activity", row["id"], row, True, True)

    def observe(data):
        row = data.model_dump(mode="json")
        row["observed"] = data.observed.astimezone(UTC).isoformat()
        row["reset"] = data.reset.astimezone(UTC).isoformat()
        key = [data.source, data.window, row["observed"]]
        put("history", key, row, True, True)

    def record_limit(data):
        observe(data)
        put(
            "limit",
            [data.source, data.window],
            data.model_dump(mode="json"),
            True,
            True,
        )

    def account_windows(profile):
        for window in profile.get("windows", []):
            tag = profile.get("profile")
            observe(
                Limit.model_validate(
                    dict(window, source="Codex account · " + tag) if tag else window
                )
            )

    app.state.account_windows = account_windows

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
        result = put(
            "limit", [data.source, data.window], data.model_dump(mode="json"), True
        )

        observe(data)
        return result

    @app.put("/api/budgets", dependencies=auth)
    def budget(data: Budget, demo_mode: bool = False):
        return put(
            "sample" if demo_mode else "budget", data.agent, data.model_dump(), True
        )

    if desktop_router is not None:

        @app.post("/api/desktop/history", dependencies=auth)
        def history(archives: bool = False):
            if not app.state.backfill(archives):
                raise HTTPException(
                    409, "Enable a local source or wait for the import to finish."
                )
            return {"status": "Running"}

    @app.post("/api/refresh", dependencies=auth, status_code=202)
    def refresh_sources(request: Request):
        if desktop_router is not None and request.headers.get(
            "origin", str(request.base_url).rstrip("/")
        ) != str(request.base_url).rstrip("/"):
            raise HTTPException(403, "Use the local dashboard.")
        if not hasattr(app.state, "refresh"):
            raise HTTPException(503, "Tracker is starting.")
        return app.state.refresh.start()

    def config(kind, default):
        with db.connect() as conn:
            return (
                conn.scalar(
                    select(records.c.payload).where(
                        records.c.kind == kind, records.c.identity == '"local"'
                    )
                )
                or default
            )

    @app.put("/api/alerts", dependencies=auth)
    def alerts(data: Rules):
        with watch_lock:
            return put("watch", "local", data.model_dump(), True)

    def evaluate_alerts(limits, profile, charges, budgets, now, compact):
        with watch_lock:
            rules = config("watch", Rules().model_dump())
            projection, balances, active, stats = feed.insights(
                limits, profile, charges, rules, now, compact
            )
            for b in budgets:
                if b["status"] in ("Warning", "Exceeded"):
                    day = now.astimezone(zone).date()
                    start = {
                        "daily": day,
                        "weekly": day - timedelta(days=day.weekday()),
                        "monthly": day.replace(day=1),
                    }[b["period"]]
                    active.append(
                        (
                            b["agent"] + " · " + b["status"],
                            str(start),
                            f"{b['used']:,} tokens",
                        )
                    )
            state = config("notices", dict(keys=[], history=[]))
            keys = []
            history = list(state["history"])
            for name, period, detail in active:
                ident = [name, period]
                keys.append(ident)
                if ident in state["keys"]:
                    continue
                last = next((x for x in history if x["name"] == name), None)
                if (
                    last
                    and (now - datetime.fromisoformat(last["at"])).total_seconds()
                    < 60 * rules["cooldown"]
                ):
                    continue
                history.insert(0, dict(name=name, detail=detail, at=now.isoformat()))
            updated = dict(keys=keys, history=history[:100])
            if updated != state:
                put("notices", "local", updated, True)
            return dict(
                forecast=projection,
                **({"compact": stats} if compact else {"rollups": stats}),
                watch=dict(
                    rules=rules,
                    balances=balances,
                    active=[dict(name=n, detail=d) for n, _, d in active],
                    history=updated["history"][: 1 if compact else 100],
                ),
            )

    @app.get("/api/dashboard", dependencies=auth)
    def dashboard(
        demo_mode: bool = False,
        since: str | None = None,
        widget: bool = False,
        include_reports: bool = True,
        compact: bool = False,
        days: int = 0,
        details: bool = True,
        history: bool = True,
    ):
        # Read status before the feed so "finished" always includes committed events.
        refresh = getattr(app.state, "refresh", None)
        refresh_status = refresh.status if refresh and not demo_mode else None
        collectors = {} if demo_mode else dict(status)
        now = datetime.now(UTC)
        if demo_mode:
            with db.connect() as conn:
                budgets = list(
                    conn.scalars(
                        select(records.c.payload).where(records.c.kind == "sample")
                    )
                )
            events, charges, limits = demo(now)
            delta = dict(
                events=sorted(events, key=lambda e: e["at"], reverse=True),
                incremental=False,
                history=[],
                activity=[],
            )
            if not any(b["agent"] == "Code reviewer" for b in budgets):
                budgets.append(
                    dict(agent="Code reviewer", tokens=45000, warn=80, period="daily")
                )
        else:
            cutoff = (
                (now.date() - timedelta(days=days)).isoformat()
                if 1 <= days <= 3660
                else None
            )
            events, charges, limits, budgets, delta = feed.read(
                since,
                widget,
                compact=compact and widget,
                cutoff=cutoff,
                details=details,
                history=history,
            )
            if on_poll:
                on_poll(events)
        profile = None if demo_mode or account is None else account()
        if profile and profile.get("windows"):
            limits = profile["windows"] + [
                row for row in limits if row["source"] != "Codex"
            ]
        budgets = [assess(b, events, now, zone) for b in budgets]
        extra_data = (
            {}
            if demo_mode
            else evaluate_alerts(
                limits,
                (profile or {}).get("profile"),
                charges,
                budgets,
                now,
                compact and widget,
            )
        )
        if compact and widget and not demo_mode:
            charges = [c for c in charges if c["day"] == now.date().isoformat()]
        return dict(
            **extra_data,
            now=now,
            refresh=refresh_status,
            account=profile,
            reports=reports(events)
            if reports and include_reports and not widget and not demo_mode
            else None,
            scope="demo"
            if demo_mode
            else "device"
            if desktop_router is not None
            else "tracker",
            collectors=collectors,
            **delta,
            charges=charges,
            limits=limits,
            timezone=zone_name,
            budgets=budgets,
            prices=[] if compact and widget and not demo_mode else prices,
            demo=demo_mode,
        )

    dist = Path(__file__).resolve().parents[1] / "frontend/dist"
    if dist.exists():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
