"""Opt-in exchange of encrypted, pseudonymous Codex usage snapshots."""

from datetime import datetime, UTC
from hashlib import sha256
import json
from pathlib import Path
import re
import secrets
import threading
import time
from tempfile import NamedTemporaryFile

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.exceptions import InvalidTag

MAX_BYTES = 16 * 1024 * 1024
MAX_ROWS = 50000
MAX_PEERS = 12


def digest(value):
    return sha256(value.encode()).hexdigest()[:32]


def project(events):
    rows = []
    for e in events:
        if (
            e["source"] != "Codex local"
            or not e.get("chat")
            or e["quality"] != "measured"
            or None in (e["input"], e["output"])
        ):
            continue
        rows.append(
            [
                digest(e["id"]),
                digest(e["chat"]),
                e["at"],
                e["input"],
                e["output"],
                e["estimate"],
            ]
        )
    return rows


def valid_time(value):
    if (
        not isinstance(value, str)
        or len(value) > 40
        or datetime.fromisoformat(value).tzinfo is None
    ):
        raise ValueError("Invalid timestamp")


def validate(doc):
    if not isinstance(doc, dict) or set(doc) != {"name", "rows", "updated"}:
        raise ValueError()
    valid_time(doc["updated"])
    if (
        not isinstance(doc["name"], str)
        or not 1 <= len(doc["name"]) <= 36
        or not doc["name"].isprintable()
    ):
        raise ValueError()
    if not isinstance(doc["rows"], list) or len(doc["rows"]) > MAX_ROWS:
        raise ValueError()
    for row in doc["rows"]:
        if not isinstance(row, list) or len(row) != 6:
            raise ValueError()
        event, session, at, i, o, cost = row
        if not all(
            isinstance(s, str) and re.fullmatch("[a-f0-9]{32}", s)
            for s in (event, session)
        ):
            raise ValueError()
        valid_time(at)
        if not all(
            type(n) is int and 0 <= n <= 9007199254740991
            for n in (i, o, 0 if cost is None else cost)
        ):
            raise ValueError()
    return doc


class Exchange:
    def __init__(self, config):
        self.folder = Path(config["folder"])
        self.device = config["device"]
        self.name = config["name"]
        if (
            not self.folder.is_absolute()
            or not re.fullmatch("[a-f0-9]{32}", self.device)
            or not re.fullmatch("[a-f0-9]{64}", config["code"])
        ):
            raise ValueError()
        self.crypto = AESGCM(bytes.fromhex(config["code"]))
        self.prefix = "token-cat-v1-" + digest(config["code"])[:16] + "-"
        self.path = self.folder / (self.prefix + self.device + ".tcusage")
        self.last = None
        self.result = {"state": "Connecting", "peers": []}
        self.lock = threading.Lock()
        self.next = 0
        self.worker = None
        self.closed = False

    def snapshot(self, events):
        with self.lock:
            if (
                not self.closed
                and time.monotonic() >= self.next
                and not (self.worker and self.worker.is_alive())
            ):
                self.next = time.monotonic() + 30
                self.worker = threading.Thread(
                    target=self.refresh, args=(events,), daemon=True
                )
                self.worker.start()
            return self.result

    def close(self):
        with self.lock:
            self.closed = True

    def refresh(self, events):
        try:
            self.result = self.exchange(events)
        except Exception:
            self.result = {"state": "Sharing unavailable", "peers": []}

    def exchange(self, events):
        rows = project(events)
        if len(rows) > MAX_ROWS:
            raise ValueError("Snapshot too large")
        if rows != self.last or not self.path.exists():
            doc = validate(
                dict(name=self.name, updated=datetime.now(UTC).isoformat(), rows=rows)
            )
            nonce = secrets.token_bytes(12)
            payload = nonce + self.crypto.encrypt(
                nonce,
                json.dumps(doc, separators=(",", ":")).encode(),
                self.path.name.encode(),
            )
            if len(payload) > MAX_BYTES:
                raise ValueError()
            with NamedTemporaryFile(dir=self.folder, delete=False) as f:
                tmp = Path(f.name)
                f.write(payload)
            try:
                with self.lock:
                    if self.closed:
                        return {"state": "Off", "peers": []}
                    tmp.replace(self.path)
                    self.last = rows
            finally:
                tmp.unlink(missing_ok=True)
        peers = []
        skipped = 0
        for p in self.folder.glob(self.prefix + "*.tcusage"):
            if p == self.path:
                continue
            if len(peers) + skipped >= MAX_PEERS:
                skipped += 1
                break
            try:
                if (
                    not re.fullmatch(
                        self.prefix + "[a-f0-9]{32}" + r"\.tcusage", p.name
                    )
                    or p.is_symlink()
                    or not p.is_file()
                ):
                    raise ValueError()
                with p.open("rb") as f:
                    data = f.read(MAX_BYTES + 1)
                if len(data) > MAX_BYTES:
                    raise ValueError()
                raw = self.crypto.decrypt(data[:12], data[12:], p.name.encode())
                doc = validate(json.loads(raw))
                peers.append(dict(doc, device=p.stem[-32:]))
            except (
                InvalidTag,
                ValueError,
                TypeError,
                OSError,
                RecursionError,
                OverflowError,
            ):
                skipped += 1
        return dict(
            state="Some reports skipped" if skipped else "Sharing on", peers=peers
        )


def combined(events, exchange):
    local = project(events)
    report = exchange.snapshot(events) if exchange else {"state": "Off", "peers": []}
    seen = {r[0] for r in local}
    peers = []
    for peer in sorted(report["peers"], key=lambda p: p["device"]):
        unique = []
        for row in peer["rows"]:
            if row[0] not in seen:
                unique.append(row)
                seen.add(row[0])
        peers.append(dict(peer, rows=unique))
    return dict(
        state=report["state"],
        name=exchange.name if exchange else "This device",
        local=local,
        peers=peers,
    )
