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
from sharing import Exchange, combined, configured_folder, sharing_mode, simulate
from sync_client import Sync, BudgetPaused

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
        self.account_lock = threading.Lock()
        self.account_checked = 0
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

    def read_profile(self):
        requested = time.monotonic()
        with self.account_lock:
            if self.end_poll.is_set() or self.account_checked >= requested:
                return
            try:
                profile = read_account(
                    self.end_poll, self.options.get("cli", ""), self.profile_salt
                )
                if self.options.get("profile") and profile.get("state") == "Connected":
                    profile["profile"] = (
                        self.options["profile"] + " " + profile.get("profile", "")
                    ).strip()
                if not self.end_poll.is_set():
                    self.account_windows(profile)
                    self.account = profile
            except FileNotFoundError:
                self.account = {**self.account, "state": "Codex executable not found"}
            except Exception:
                self.account = {**self.account, "state": "Unavailable · retrying"}
            self.account_checked = time.monotonic()

    def manual_refresh(self, events):
        issues = []
        # The worker is separate from the UI and normal dashboard reads.
        # Finish a prior pass before starting one with the newly scanned events.
        workers = [
            (transport, transport.force(events))
            for transport in (self.sharing, self.sync)
            if transport
        ]
        if self.options.get("account"):
            self.read_profile()
            if self.account.get("state") != "Connected":
                issues.append("Codex account")
        deadline = time.monotonic() + 35
        for transport, worker in workers:
            if not worker:
                continue
            worker.join(max(0, deadline - time.monotonic()))
            if transport is self.sync:
                if (
                    worker.is_alive()
                    or self.sync.issue
                    or any(l["error"] for l in self.sync.status.values())
                ):
                    issues.append("Token Cat Sync")
            elif worker.is_alive() or self.sharing.result["state"] != "Sharing on":
                issues.append("Shared folder")
        return issues

    def poll(self):
        while not self.end_poll.is_set():
            self.read_profile()
            # Refresh shortly after a provider window expires, even between polls.
            now = datetime.now(UTC)
            delays = [
                (datetime.fromisoformat(w["reset"]) - now).total_seconds() + 1
                for w in self.account.get("windows", [])
                if self.account.get("state") == "Connected"
                and datetime.fromisoformat(w["reset"]) > now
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
        mode = sharing_mode(self.options)
        sharing = configured_folder(self.options)
        self.sharing = Exchange(sharing) if sharing else None
        self.sync = Sync(path) if mode == "sync" else None
        if self.options.get("account"):
            salt = path / "profiles.salt"
            if not salt.exists():
                with salt.open("xb") as f:
                    f.write(secrets.token_bytes(32))
            self.profile_salt = salt.read_bytes()
        router.add_api_route(
            "/api/desktop/sync",
            self.manage_sync,
            methods=["POST"],
            include_in_schema=False,
        )

        def refresh(events):
            if self.sync:
                self.sync.snapshot(events)
            if self.sharing:
                self.sharing.snapshot(events)

        app = create(
            URL.create("sqlite", database=str(path / "usage.db")),
            self.key,
            desktop_router=router,
            reports=lambda events: combined(events, self.sharing, self.sync),
            on_poll=refresh,
            on_refresh=self.manual_refresh,
            timezone=self.options.get("timezone", ""),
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

    def manage_sync(self, request: Request, body: dict):
        if request.headers.get(
            "origin", self.base
        ) != self.base or not secrets.compare_digest(
            request.headers.get("authorization", "").encode(),
            ("Bearer " + self.key).encode(),
        ):
            raise HTTPException(403)
        if body == {"action": "simulate"}:
            return simulate()
        if not self.sync:
            raise HTTPException(409, "Choose Token Cat Sync in Sharing & sync first.")
        try:
            result = self.sync.control(**body)
            return JSONResponse(result, headers={"Cache-Control": "no-store"})
        except BudgetPaused as exc:
            resume = datetime.fromtimestamp(exc.resume_at, UTC).strftime("%d %b %Y")
            raise HTTPException(
                409,
                f"Relay budget reached. Try pairing again on {resume} at 00:00 UTC.",
            )
        except Exception:
            raise HTTPException(
                400,
                "Check the relay address, creation key or invitation. Invitations expire after ten minutes and work once.",
            )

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

    def close(self, *, unlock=True):
        self.end_poll.set()
        if getattr(self, "sync", None):
            self.sync.close()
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
        if unlock:
            self.lock.unlock()
