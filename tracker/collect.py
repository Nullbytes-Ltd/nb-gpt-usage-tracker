"""Opt-in local Codex telemetry and project billing. Never persist raw log lines."""

import hashlib
import json
import os
import threading
from dataclasses import dataclass
from datetime import datetime, UTC
from decimal import Decimal
from pathlib import Path
from time import time
import httpx
from .domain import Event, Limit
from .costs import convert


def alias(value):
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def client_name(meta):
    origin = str(meta.get("originator", "")).lower()
    source = meta.get("source")
    if (
        origin in ("codex desktop", "codex_desktop", "codex_app", "codex-app")
        or source == "desktop"
    ):
        return "Desktop"
    if origin in ("codex_vscode", "codex vscode", "codex-vscode", "vscode"):
        return "VS Code"
    if source == "vscode":
        return "IDE (unspecified)"
    if source in ("cli", "exec") or origin == "codex_cli_rs":
        return "CLI"
    return "Unspecified"


@dataclass
class Cursor:
    client: str = "Unspecified"
    pos: int = 0
    session: str = ""
    project: str = "Codex"
    turn: str = ""
    model: str | None = None
    effort: str | None = None
    previous: int = 0

    def parse(self, r):
        p = r["payload"]
        if r["type"] == "session_meta":
            self.client = client_name(p)
            self.session = alias(p["id"])
            if p.get("cwd"):
                self.project = "Project " + alias(p["cwd"])[:8]
        elif r["type"] == "turn_context":
            self.model = p.get("model")
            self.effort = p.get("effort")
            self.turn = alias(p["turn_id"]) if p.get("turn_id") else ""
        elif r["type"] == "event_msg" and p.get("type") == "token_count":
            limits = p.get("rate_limits") or {}
            for key in ("primary", "secondary"):
                window = limits.get(key)
                if not window:
                    continue
                try:
                    minutes = window["window_minutes"]
                    if type(minutes) != int or minutes <= 0:
                        continue
                    label = {10080: "Weekly", 300: "5 hours", 1440: "Daily"}.get(
                        minutes, f"{minutes} min"
                    )
                    limit_id = limits.get("limit_id")
                    yield Limit(
                        source="Codex"
                        if limit_id in ("codex", None)
                        else "Codex " + limit_id,
                        window=label,
                        observed=r["timestamp"],
                        reset=datetime.fromtimestamp(window["resets_at"], UTC),
                        used_percent=window["used_percent"],
                    )
                except (KeyError, ValueError, TypeError, OverflowError, OSError):
                    continue
            info = p.get("info") or {}
            total = (info.get("total_token_usage") or {}).get("total_tokens")
            last = info.get("last_token_usage") or {}
            if type(total) != int or total <= self.previous:
                return
            change = total - self.previous
            self.previous = total
            # Forks and restored sessions may start with inherited cumulative totals.
            if not self.session or not self.turn or last.get("total_tokens") != change:
                return
            if last["input_tokens"] + last["output_tokens"] != change:
                return
            yield Event(
                source="Codex local",
                id=f"{self.session}-{total}",
                project=self.project,
                agent="Codex review" if self.model == "codex-auto-review" else "Codex",
                execution=self.turn,
                chat=self.session,
                model=self.model,
                effort=self.effort,
                at=r["timestamp"],
                quality="measured",
                input=last["input_tokens"],
                output=last["output_tokens"],
                cached=last.get("cached_input_tokens"),
                cache_write=last.get("cache_write_input_tokens"),
                reasoning=last.get("reasoning_output_tokens"),
            )


class LocalLogs:
    def __init__(self, root):
        self.root = Path(root)
        self.files = {}

    def scan(self, ingest, limit, stop=None, origin=None):
        if not self.root.is_dir():
            raise FileNotFoundError
        snapshots = {}
        for file in self.root.rglob("rollout-*.jsonl"):
            if stop and stop.is_set():
                return
            if file.is_symlink() or not file.resolve().is_relative_to(
                self.root.resolve()
            ):
                continue
            stat = file.stat()
            if stat.st_mtime < time() - 7 * 86400:
                continue
            c = self.files.setdefault(file, Cursor())
            if stat.st_size < c.pos:
                c = self.files[file] = Cursor()
            if stat.st_size == c.pos:
                continue
            with file.open("rb") as f:
                f.seek(c.pos)
                while f.tell() < stat.st_size:
                    if stop and stop.is_set():
                        return
                    raw = f.readline()
                    if not raw.endswith(b"\n"):
                        break
                    if any(
                        k in raw
                        for k in (b"session_meta", b"turn_context", b"token_count")
                    ):
                        try:
                            items = list(c.parse(json.loads(raw)))
                        except (
                            ValueError,
                            KeyError,
                            TypeError,
                            AttributeError,
                            RecursionError,
                        ):
                            items = []
                        for item in items:
                            if isinstance(item, Limit):
                                k = item.source, item.window
                                if (
                                    k not in snapshots
                                    or snapshots[k].observed < item.observed
                                ):
                                    snapshots[k] = item
                            else:
                                try:
                                    ingest(item)
                                    if origin:
                                        origin(item, c.client)
                                except Exception:
                                    self.files.pop(file, None)
                                    raise
                    c.pos = f.tell()
        for item in snapshots.values():
            limit(item)


def bills(client, end):
    """Fetch seven completed UTC days. Validate all pages before writing."""
    params = {
        "start_time": end - 7 * 86400,
        "end_time": end,
        "bucket_width": "1d",
        "group_by": "project_id",
        "limit": 7,
    }
    days = {}
    seen = set()
    while True:
        response = client.get(
            "https://api.openai.com/v1/organization/costs", params=params
        )
        response.raise_for_status()
        page = json.loads(response.content, parse_float=Decimal)
        for b in page["data"]:
            start = b["start_time"]
            if (
                not params["start_time"] <= start < end
                or b["end_time"] != start + 86400
            ):
                raise ValueError("Unexpected day")
            day = days.setdefault(
                start, dict(start_time=start, end_time=start + 86400, results=[])
            )
            for row in b["results"]:
                day["results"].append(
                    {
                        **row,
                        "project_id": row.get("project_id") or "OpenAI (unassigned)",
                    }
                )
        cursor = page.get("next_page")
        if not cursor:
            if page.get("has_more"):
                raise ValueError("Incomplete page")
            break
        if cursor in seen or len(seen) >= 100:
            raise ValueError("Invalid pagination")
        seen.add(cursor)
        params["page"] = cursor
    return [cost for day in days.values() for cost in convert(day)]


def start(ingest, limit, charge, status, *, sessions=None, extra=(), origin=None):
    stop = threading.Event()
    threads = []

    def repeat(name, interval, callback):
        def loop():
            while not stop.is_set():
                try:
                    callback()
                    status[name] = "Active · " + datetime.now(UTC).strftime("%H:%M UTC")
                except Exception as exc:
                    status[name] = "Retrying · " + type(exc).__name__
                stop.wait(interval)

        status[name] = "Starting"
        t = threading.Thread(target=loop, daemon=True)
        threads.append(t)
        t.start()

    root = os.getenv("NB_CODEX_SESSIONS") if sessions is None else sessions
    guard = threading.Lock()

    def serialized(fn):
        def write(*args):
            with guard:
                if not stop.is_set():
                    fn(*args)

        return write

    def monitor(name, path, wsl=False):
        logs = LocalLogs(path)

        def remember(item, client):
            if origin:
                origin(item, client + (" · WSL" if wsl else ""))

        repeat(
            name,
            5,
            lambda: logs.scan(
                serialized(ingest), serialized(limit), stop, serialized(remember)
            ),
        )

    if root:
        monitor("Codex", root)
    for i, folder in enumerate(extra, 1):
        wsl = (
            str(folder)
            .replace(chr(92), "/")
            .lower()
            .startswith(("//wsl.localhost/", "//wsl$/"))
        )
        monitor(("WSL" if wsl else "Codex folder") + f" {i}", folder, wsl)
    key = os.getenv("NB_OPENAI_ADMIN_KEY")
    if key:

        def sync():
            with httpx.Client(
                headers={"Authorization": "Bearer " + key},
                timeout=15,
                follow_redirects=False,
                trust_env=False,
            ) as client:
                for record in bills(client, int(time() // 86400) * 86400):
                    if stop.is_set():
                        return
                    charge(record)

        repeat("OpenAI billing", 3600, sync)

    def shutdown():
        stop.set()
        for t in threads:
            t.join(2)

    return shutdown
