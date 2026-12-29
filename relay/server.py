"""Single-host FastAPI transport for the Token Cat relay."""

from contextlib import closing
import json
import os
import sqlite3
import time
from fastapi import FastAPI, Request, HTTPException
from starlette.concurrency import run_in_threadpool
from .mailbox_api import Declined, MAX_BODY, exchange, digest, require


class LocalStore:
    def __init__(self, path, capacity):
        self.path = path
        self.capacity = capacity
        with closing(sqlite3.connect(path)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS links(id TEXT PRIMARY KEY, expires INTEGER, version TEXT, body TEXT)"
            )

    def read(self, link):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT body FROM links WHERE id=?", (link,)).fetchone()
            return json.loads(row[0]) if row else None

    def write(self, link, version, row):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM links WHERE expires<=?", (int(time.time()),))
            if version:
                require(
                    db.execute(
                        "DELETE FROM links WHERE id=? AND version=?", (link, version)
                    ).rowcount,
                    409,
                )
            if row:
                require(
                    db.execute("SELECT COUNT(*) FROM links").fetchone()[0]
                    < self.capacity,
                    429,
                )
                require(
                    db.execute(
                        "INSERT OR IGNORE INTO links VALUES (?,?,?,?)",
                        (link, row["expires"], row["version"], json.dumps(row)),
                    ).rowcount,
                    409,
                )


def create(path, secret, capacity=32):
    if len(secret) < 32 or not secret.isascii() or any(c.isspace() for c in secret):
        raise ValueError(
            "Provide a random relay creation key of at least 32 characters"
        )
    admin_hash = digest(secret)
    store = LocalStore(path, capacity)
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.post("/v1")
    async def api(request: Request):
        data = bytearray()
        try:
            async for chunk in request.stream():
                require(len(data) + len(chunk) <= MAX_BODY, 413)
                data.extend(chunk)
            return await run_in_threadpool(
                exchange,
                store,
                admin_hash,
                request.headers.get("authorization", ""),
                data,
            )
        except Declined as e:
            raise HTTPException(e.args[0], "Request declined")

    return app


def factory():
    return create(
        os.getenv("RELAY_DB", "/data/relay.db"),
        os.environ["RELAY_CREATE_KEY"],
        int(os.getenv("RELAY_MAX_LINKS", "32")),
    )
