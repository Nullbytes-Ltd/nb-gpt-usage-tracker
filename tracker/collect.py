"""Opt-in local Codex telemetry and project billing. Never persist raw log lines."""

import hashlib
import json
import os
import threading
from contextlib import nullcontext
from dataclasses import asdict, dataclass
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
    background: bool = False
    window: int | None = None
    skipped: int = 0
    malformed: int = 0
    anchor: str = ""
    parts: dict | None = None
    sequence: str = ""
    last_turn: str = ""
    last_at: str = ""
    last_good: str = ""
    repeats: int = 0
    resets: int = 0
    regressions: int = 0
    inconsistent: int = 0
    gaps: int = 0
    inherited: int = 0
    last_issue: str = ""

    def activity(self, r):
        if not self.session:
            return
        p = r.get("payload") or {}
        kind = r.get("type")
        if kind == "compacted":
            state = "Compaction"
        elif (
            kind == "event_msg"
            and p.get("type") in ("task_started", "task_complete", "turn_aborted")
            and p.get("turn_id")
        ):
            state = {
                "task_started": "Started",
                "task_complete": "Completed",
                "turn_aborted": "Aborted",
            }[p["type"]]
        else:
            return
        dt = datetime.fromisoformat(r["timestamp"])
        if dt.tzinfo is None:
            raise ValueError()
        at = dt.astimezone(UTC).isoformat()
        execution = self.turn if state == "Compaction" else alias(p["turn_id"])
        duration = p.get("duration_ms")
        if (
            state not in ("Completed", "Aborted")
            or type(duration) != int
            or not 0 <= duration <= 10**11
        ):
            duration = None
        return dict(
            id=alias("|".join((self.session, execution, state, at))),
            chat=self.session,
            execution=execution,
            project=self.project,
            at=at,
            state=state,
            duration_ms=duration,
            background=self.background,
        )

    def parse(self, r):
        p = r["payload"]
        if r["type"] == "session_meta":
            self.client = client_name(p)
            source = p.get("source")
            self.background = isinstance(source, dict) and "subagent" in source
            self.turn = ""
            self.previous = 0
            self.parts = None
            self.last_turn = self.last_at = self.sequence = ""
            self.project = "Codex"
            self.model = self.effort = self.window = None
            self.session = alias(p["id"])
            if p.get("cwd"):
                self.project = "Project " + alias(p["cwd"])[:8]
        elif r["type"] == "turn_context":

            def metadata(key):
                value = p.get(key)
                return (
                    value.strip()
                    if isinstance(value, str) and 0 < len(value.strip()) <= 150
                    else None
                )

            self.model = metadata("model")
            self.effort = metadata("effort")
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
            window = info.get("model_context_window")
            self.window = (
                window if type(window) == int and 0 < window <= 10**11 else None
            )
            cumulative = info.get("total_token_usage") or {}
            total = cumulative.get("total_tokens")
            last = info.get("last_token_usage") or {}
            if total is None:
                return
            if type(total) != int or total < 0:
                raise ValueError()
            at = datetime.fromisoformat(r["timestamp"])
            if not at.tzinfo:
                raise ValueError()
            instant = at.astimezone(UTC).isoformat()
            if total == self.previous:
                self.repeats += 1
                return
            keys = (
                "input_tokens",
                "output_tokens",
                "cached_input_tokens",
                "reasoning_output_tokens",
                "cache_write_input_tokens",
            )
            parts = {k: cumulative[k] for k in keys if type(cumulative.get(k)) is int}
            if total < self.previous:
                # A fresh turn with a complete first reading or an explicit zero
                # is evidence of a new sequence. Never count an arbitrary drop.
                self.last_issue = instant
                if not (
                    self.session
                    and self.turn
                    and self.last_at
                    and at > datetime.fromisoformat(self.last_at)
                    and (
                        total == 0
                        or (
                            self.last_turn
                            and self.turn != self.last_turn
                            and last.get("total_tokens") == total
                            and all(
                                k in parts and parts[k] == last.get(k) for k in keys[:2]
                            )
                        )
                    )
                ):
                    self.regressions += 1
                    self.skipped += 1
                    return
                self.sequence = alias(self.turn + "|" + instant)
                self.resets += 1
                self.previous = 0
                self.parts = None
            change = total - self.previous
            previous = self.parts if self.previous else dict.fromkeys(keys, 0)
            first = self.previous == 0
            self.parts = parts
            self.previous = total
            self.last_at = instant
            self.last_turn = self.turn
            if total == 0:
                return
            if not self.session or not self.turn or last.get("total_tokens") != change:
                self.skipped += 1
                self.last_issue = instant
                if first:
                    self.inherited += 1
                else:
                    self.gaps += 1
                return
            if (
                last["input_tokens"] + last["output_tokens"] != change
                or (
                    "input_tokens" in parts
                    and "output_tokens" in parts
                    and parts["input_tokens"] + parts["output_tokens"] != total
                )
                or (
                    previous is not None
                    and any(
                        parts[k] - previous[k] != last[k]
                        for k in keys
                        if k in parts and k in previous and last.get(k) is not None
                    )
                )
            ):
                self.inconsistent += 1
                self.skipped += 1
                self.last_issue = instant
                return
            item = Event(
                source="Codex local",
                id=f"{self.session}-{total}"
                + ("-" + self.sequence if self.sequence else ""),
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
            self.last_good = instant
            yield item


class LocalLogs:
    def __init__(self, root, checkpoints=None, batch=nullcontext):
        self.batch = batch
        self.root = Path(root)
        self.files = {}
        self.checkpoints = checkpoints

    @staticmethod
    def fingerprint(f, pos):
        # Validate both the header and the last committed boundary without storing log contents.
        f.seek(0)
        head = f.read(min(256, pos))
        f.seek(max(0, pos - 256))
        return hashlib.sha256(head + f.read(min(256, pos))).hexdigest()

    def scan(self, ingest, limit, stop=None, origin=None, activity=None, *, full=False):
        if not self.root.is_dir():
            raise FileNotFoundError
        for file in self.root.rglob("rollout-*.jsonl"):
            if stop and stop.is_set():
                return
            if file.is_symlink() or not file.resolve().is_relative_to(
                self.root.resolve()
            ):
                continue
            stat = file.stat()
            if not full and stat.st_mtime < time() - 7 * 86400:
                continue
            key = alias(os.path.normcase(str(file.resolve())))
            prior = self.files.get(file)
            if prior is None and self.checkpoints:
                prior = Cursor(**(self.checkpoints(key) or {}))
            c = Cursor(**asdict(prior)) if prior else Cursor()
            with file.open("rb") as f, self.batch():
                if c.pos and (
                    c.pos > stat.st_size or c.anchor != self.fingerprint(f, c.pos)
                ):
                    c = Cursor()
                if c.pos == stat.st_size:
                    self.files[file] = c
                    continue
                f.seek(c.pos)
                start = c.pos
                while f.tell() < stat.st_size:
                    if stop and stop.is_set():
                        return
                    raw = f.readline()
                    if not raw.endswith(b"\n"):
                        break
                    if any(
                        k in raw
                        for k in (
                            b"session_meta",
                            b"turn_context",
                            b"event_msg",
                            b"compacted",
                        )
                    ):
                        try:
                            record = json.loads(raw)
                            span = c.activity(record) if activity else None
                            items = list(c.parse(record))
                        except (
                            ValueError,
                            KeyError,
                            TypeError,
                            AttributeError,
                            RecursionError,
                            OverflowError,
                        ):
                            c.malformed += 1
                            items = []
                            span = None
                        if span:
                            activity(span)
                        for item in items:
                            if isinstance(item, Limit):
                                limit(item)
                            else:
                                ingest(item)
                                if origin:
                                    origin(item, c.client, c.window, c.background)
                    c.pos = f.tell()
                if c.pos != start:
                    c.anchor = self.fingerprint(f, c.pos)
                    if self.checkpoints and not (stop and stop.is_set()):
                        self.checkpoints(key, asdict(c))
            self.files[file] = c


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


def start(
    ingest,
    limit,
    charge,
    status,
    *,
    sessions=None,
    extra=(),
    origin=None,
    checkpoints=None,
    activity=None,
    batch=nullcontext,
):
    stop = threading.Event()
    threads = []

    def attempt(name, callback):
        try:
            callback()
            status[name] = "Active · " + datetime.now(UTC).strftime("%H:%M UTC")
            return True
        except Exception as exc:
            status[name] = "Retrying · " + type(exc).__name__
            return False

    def repeat(name, interval, callback):
        def loop():
            while not stop.is_set():
                attempt(name, callback)
                stop.wait(interval)

        status[name] = "Starting"
        t = threading.Thread(target=loop, daemon=True)
        threads.append(t)
        t.start()

    root = os.getenv("NB_CODEX_SESSIONS") if sessions is None else sessions
    guard = threading.RLock()

    monitors = []
    scans = []

    def monitor(name, path, wsl=False):
        logs = LocalLogs(path, checkpoints, batch)

        def remember(item, client, window, background):
            if origin:
                origin(item, client + (" · WSL" if wsl else ""), window, background)

        def scan():
            with guard:
                logs.scan(ingest, limit, stop, remember, activity)

        monitors.append((logs, remember))
        scans.append((name, scan))
        repeat(name, 5, scan)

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

    importing = threading.Lock()

    def backfill(archives=False):
        if not monitors or not importing.acquire(blocking=False):
            return False
        status["History"] = "Running"

        def run():
            failures = 0
            try:
                for logs, remember in monitors:
                    targets = [logs]
                    archive = logs.root.parent / "archived_sessions"
                    if (
                        archives
                        and logs.root.name == "sessions"
                        and archive.is_dir()
                        and not archive.is_symlink()
                    ):
                        targets.append(LocalLogs(archive, checkpoints, batch))
                    for target in targets:
                        if stop.is_set():
                            return
                        try:
                            with guard:
                                target.scan(
                                    ingest, limit, stop, remember, activity, full=True
                                )
                        except Exception:
                            failures += 1
                status["History"] = (
                    f"{failures} sources failed" if failures else "Completed"
                )
            finally:
                importing.release()

        thread = threading.Thread(target=run, daemon=True)
        threads.append(thread)
        thread.start()
        return True

    def shutdown():
        stop.set()
        for t in threads:
            t.join(2)

    # Explicit, incremental scans only. Backfills and paid billing API calls keep
    # their own triggers. The same guard protects checkpoints on every path.
    def refresh():
        return [
            name
            for name, scan in scans
            if not stop.is_set() and not attempt(name, scan)
        ]

    shutdown.refresh = refresh
    shutdown.backfill = backfill
    return shutdown
