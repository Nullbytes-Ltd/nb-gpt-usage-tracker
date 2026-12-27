"""One private tracker per desktop ledger. No external process or fixed port."""

import os
import secrets
import socket
import sys
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from PySide6.QtCore import QLockFile
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import URL
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn
from codex_account import read_account
from sharing import Exchange, combined

if not getattr(sys, "frozen", False):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tracker.api import create


def data_dir():
    if os.getenv("NB_DATA_DIR"):
        return Path(os.environ["NB_DATA_DIR"]).absolute()
    if sys.platform == "win32":
        base = Path(os.environ["LOCALAPPDATA"])
    elif sys.platform == "darwin":
        base = Path.home() / "Library/Application Support"
    else:
        base = Path.home() / ".local/share"
    return base / "Nullbytes/nb-gpt"


class Local:
    def __init__(self, path, codex, options=None):
        self.options = options or {}
        self.account = {"state": "Connecting"}
        self.end_poll = threading.Event()
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.lock = QLockFile(str(path / "tracker.lock"))
        self.lock.setStaleLockTime(0)
        if not self.lock.tryLock(0):
            raise RuntimeError(
                "The local ledger is locked. Check for another running Token Cat."
            )
        self.key = secrets.token_urlsafe(32)
        self.codex = codex
        self.tickets = {}
        self.guard = threading.Lock()
        try:
            self.start(path)
        except BaseException:
            self.close()
            raise

    def poll(self):
        while not self.end_poll.is_set():
            try:
                profile = read_account(self.end_poll, self.options.get("cli", ""))
                if not self.end_poll.is_set():
                    self.account_windows(profile)
                    self.account = profile
            except FileNotFoundError:
                self.account = {"state": "Codex executable not found"}
            except Exception:
                self.account = {"state": "Unavailable · retrying"}
            # Refresh shortly after a provider window expires, even between polls.
            now = datetime.now(UTC)
            delays = [
                (datetime.fromisoformat(w["reset"]) - now).total_seconds() + 1
                for w in self.account.get("windows", [])
            ]
            self.end_poll.wait(max(1, min([300, *delays])))

    def start(self, path):
        router = APIRouter()
        router.add_api_route(
            "/api/desktop/session",
            self.exchange,
            methods=["POST"],
            include_in_schema=False,
        )
        sessions = os.getenv("NB_CODEX_SESSIONS") or str(
            Path(os.getenv("CODEX_HOME") or Path.home() / ".codex") / "sessions"
        )
        sharing = self.options.get("sharing")
        self.sharing = Exchange(sharing) if sharing else None
        app = create(
            URL.create("sqlite", database=str(path / "usage.db")),
            self.key,
            desktop_router=router,
            reports=lambda events: combined(events, self.sharing),
            on_poll=self.sharing.snapshot if self.sharing else None,
            sessions=sessions if self.codex else "",
            extra=self.options.get("folders", []),
            account=(lambda: self.account) if self.options.get("account") else None,
        )
        self.account_windows = app.state.account_windows
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1"])
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.base = f"http://127.0.0.1:{self.sock.getsockname()[1]}"
        config = uvicorn.Config(
            app,
            host="127.0.0.1",
            loop="asyncio",
            http="h11",
            ws="none",
            lifespan="on",
            log_config=None,
            access_log=False,
            proxy_headers=False,
            timeout_graceful_shutdown=2,
        )
        self.server = uvicorn.Server(config)
        self.worker = threading.Thread(
            target=self.server.run, kwargs={"sockets": [self.sock]}, daemon=True
        )
        self.worker.start()
        deadline = time.monotonic() + 10
        while not self.server.started:
            if not self.worker.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("The built-in tracker could not start.")
            time.sleep(0.01)
        if self.options.get("account"):
            threading.Thread(target=self.poll, daemon=True).start()

    def launch_url(self, demo=False):
        ticket = secrets.token_urlsafe(32)
        with self.guard:
            now = time.monotonic()
            self.tickets = {k: v for k, v in self.tickets.items() if v[0] > now}
            self.tickets[ticket] = (now + 45, demo)
        return self.base + "/#desktop=" + ticket

    async def exchange(self, request: Request):
        if request.headers.get("origin", self.base) != self.base:
            raise HTTPException(403)
        with self.guard:
            expiry, demo = self.tickets.pop(
                request.headers.get("x-desktop-ticket"), (0, False)
            )
        if time.monotonic() >= expiry:
            raise HTTPException(401)
        return JSONResponse(
            {"key": self.key, "demo": demo}, headers={"Cache-Control": "no-store"}
        )

    def close(self):
        self.end_poll.set()
        if getattr(self, "sharing", None):
            self.sharing.close()
        if hasattr(self, "server"):
            self.server.should_exit = True
        if hasattr(self, "worker") and self.worker.is_alive():
            self.worker.join(10)
            if self.worker.is_alive():
                raise RuntimeError(
                    "Tracker is still shutting down. Quit and reopen Token Cat."
                )
        if hasattr(self, "sock"):
            self.sock.close()
        self.lock.unlock()
