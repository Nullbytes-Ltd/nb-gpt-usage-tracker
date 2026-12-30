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
PART_ROWS = 4096
MAX_PARTS = 128
PART_BYTES = 1024 * 1024


def sharing_mode(options):
    return options.get("sharing_mode", "folder" if options.get("sharing") else "local")


def configured_folder(options):
    mode = sharing_mode(options)
    if mode == "folder" or (mode == "sync" and options.get("drive_backup") is True):
        return options.get("sharing")
    return None


APP_VERSION = "0.7.1"


def versioned(label):
    # v1 peers accept only a printable name of up to 36 characters.
    # Older builds display the version as part of the encrypted label.
    full = f"{label} · TC/{APP_VERSION}"
    return full if len(full) <= 36 else label


def peer_info(label):
    match = re.fullmatch(r"(.+) · TC/([0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3})", label)
    return (match[1], match[2]) if match else (label, None)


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
        self.checked = None
        self.last_success = None
        self.last = None
        self.parts = {}
        self.result = {"state": "Connecting", "peers": []}
        self.lock = threading.Lock()
        self.next = 0
        self.worker = None
        self.closed = False

    def force(self, events):
        with self.lock:
            if self.closed:
                return
            previous = self.worker

            def run():
                if previous:
                    previous.join()
                if not self.closed:
                    self.refresh(events)

            self.next = time.monotonic() + 30
            self.worker = threading.Thread(target=run, daemon=True)
            self.worker.start()
            return self.worker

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
            if self.result["state"] == "Sharing on":
                self.last_success = datetime.now(UTC).isoformat()
        except Exception:
            self.result = {
                "state": "Folder offline · cached reports",
                "peers": self.result["peers"],
            }

        finally:
            self.checked = datetime.now(UTC).isoformat()

    def _publish(self, path, doc, limit):
        nonce = secrets.token_bytes(12)
        payload = nonce + self.crypto.encrypt(
            nonce, json.dumps(doc, separators=(",", ":")).encode(), path.name.encode()
        )
        if len(payload) > limit:
            raise ValueError("Report too large")
        with NamedTemporaryFile(dir=self.folder, delete=False) as f:
            tmp = Path(f.name)
            f.write(payload)
        try:
            with self.lock:
                if self.closed:
                    raise OSError("Sharing closed")
                tmp.replace(path)
        finally:
            tmp.unlink(missing_ok=True)
        return sha256(payload).hexdigest()

    def _read(self, path, limit, expected=None):
        if path.is_symlink() or not path.is_file():
            raise ValueError()
        with path.open("rb") as f:
            data = f.read(limit + 1)
        if len(data) > limit or (expected and sha256(data).hexdigest() != expected):
            raise ValueError()
        return json.loads(self.crypto.decrypt(data[:12], data[12:], path.name.encode()))

    def _part(self, path, index):
        return path.with_suffix(f".part-{index:03d}")

    def _publish_large(self, rows):
        # Keep the mutable tail in the index. Full pages stay unchanged as new rows arrive.
        if len(rows) > (MAX_PARTS + 1) * PART_ROWS:
            raise ValueError("Folder capacity reached")
        ordered = sorted(rows, key=lambda r: (r[2], r[0]))
        parts = []
        updated = datetime.now(UTC).isoformat()
        offset = 0
        while len(ordered) - offset > PART_ROWS:
            block = ordered[offset : offset + PART_ROWS]
            offset += PART_ROWS
            validate(dict(name=versioned(self.name), updated=updated, rows=block))
            i = len(parts)
            path = self._part(self.path, i)
            cached = self.parts.get(i)
            if (
                not cached
                or block != cached[0]
                or not path.is_file()
                or path.is_symlink()
            ):
                self.parts[i] = (block, self._publish(path, block, PART_BYTES))
            parts.append(self.parts[i][1])
        doc = validate(
            dict(name=versioned(self.name), updated=updated, rows=ordered[offset:])
        )
        self._publish(self.path, dict(doc, parts=parts), PART_BYTES)

    def _receive(self, path):
        doc = self._read(path, MAX_BYTES)
        if not isinstance(doc, dict) or "parts" not in doc:
            return validate(doc)
        hashes = doc.pop("parts")
        validate(doc)
        if (
            not isinstance(hashes, list)
            or not 1 <= len(hashes) <= MAX_PARTS
            or len(doc["rows"]) > PART_ROWS
        ):
            raise ValueError()
        rows = []
        for i, h in enumerate(hashes):
            if not isinstance(h, str) or not re.fullmatch("[a-f0-9]{64}", h):
                raise ValueError()
            page = self._read(self._part(path, i), PART_BYTES, h)
            if not isinstance(page, list) or len(page) != PART_ROWS:
                raise ValueError()
            validate(dict(doc, rows=page))
            rows.extend(page)
        return dict(doc, rows=rows + doc["rows"])

    def exchange(self, events):
        if self.closed:
            return {"state": "Off", "peers": []}
        rows = project(events)
        if len(rows) > (MAX_PARTS + 1) * PART_ROWS:
            return {
                "state": "Folder limit reached · use Token Cat Sync",
                "peers": self.result["peers"],
            }
        if (
            rows != self.last
            or not self.path.exists()
            or any(not self._part(self.path, i).is_file() for i in self.parts)
        ):
            if len(rows) > MAX_ROWS:
                self._publish_large(rows)
            else:
                self.parts.clear()
                self._publish(
                    self.path,
                    validate(
                        dict(
                            name=versioned(self.name),
                            updated=datetime.now(UTC).isoformat(),
                            rows=rows,
                        )
                    ),
                    MAX_BYTES,
                )
            self.last = rows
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
                doc = self._receive(p)
                name, version = peer_info(doc["name"])
                peers.append(dict(doc, device=p.stem[-32:], name=name, version=version))
            except (
                InvalidTag,
                ValueError,
                TypeError,
                OSError,
                RecursionError,
                OverflowError,
            ):
                skipped += 1
                saved = next(
                    (x for x in self.result["peers"] if x["device"] == p.stem[-32:]),
                    None,
                )
                if saved and re.fullmatch(
                    self.prefix + "[a-f0-9]{32}" + r"\.tcusage", p.name
                ):
                    peers.append(saved)
        return dict(
            state="Some reports skipped" if skipped else "Sharing on", peers=peers
        )


def combined(events, exchange, sync=None):
    local = project(events)
    report = exchange.snapshot(events) if exchange else {"state": "Off", "peers": []}
    linked = sync.peers if sync else []
    # Keep separate identities for independently paired reports. Attribute
    # matching events to the full folder snapshot first, regardless of IDs.
    if exchange and sync:
        peers = [
            dict(p, transport="Folder")
            for p in sorted(report["peers"], key=lambda p: p["device"])
        ]
        peers.extend(
            dict(p, transport="Sync") for p in sorted(linked, key=lambda p: p["device"])
        )
    else:
        peers = sorted([*linked, *report["peers"]], key=lambda p: p["device"])
    name = exchange.name if exchange else "This device"
    groups = {}
    conflicts = []
    price_conflicts = 0
    duplicates = 0
    devices = [dict(name=name, device="local", rows=local), *peers]
    filtered = [[] for d in devices]
    duplicates_by_report = [0] * len(devices)
    for index, device in enumerate(devices):
        for row in device["rows"]:
            groups.setdefault(row[0], []).append((index, row))
    for identity, copies in groups.items():
        first, row = copies[0]
        if len(copies) > 1:
            if len({tuple(r[1:5]) for _, r in copies}) > 1:
                conflicts.append(
                    dict(
                        id=identity,
                        versions=[
                            dict(
                                name=devices[i]["name"],
                                at=r[2],
                                input=r[3],
                                output=r[4],
                            )
                            for i, r in copies
                        ],
                    )
                )
                continue
            duplicates += len(copies) - 1
            for other, _ in copies[1:]:
                duplicates_by_report[other] += 1
            if len({r[5] for _, r in copies}) > 1:
                price_conflicts += 1
                row = [*row[:5], None]
        filtered[first].append(row)
    state = report["state"]
    sync_view = sync.view() if sync else None
    if linked:
        state = "Token Cat Sync"
        links = (sync_view or {}).get("links", [])
        if any(link.get("paused_until") for link in links):
            state = "Relay budget pause"
        elif any(link.get("retry_at") for link in links):
            state = "Relay retrying"
        if exchange:
            state += " · " + report["state"]
    return dict(
        state=state,
        version=APP_VERSION,
        duplicates=duplicates,
        folder_health=dict(
            checked=exchange.checked,
            success=exchange.last_success,
            state=report["state"],
            reports=len(report["peers"]),
            backup=bool(sync),
        )
        if exchange
        else None,
        name=name,
        local=filtered[0],
        peers=[
            dict(
                p,
                rows=filtered[i + 1],
                observed_days=sorted({r[2][:10] for r in p["rows"]}),
                received=len(p["rows"]),
                counted_elsewhere=bool(p["rows"])
                and duplicates_by_report[i + 1] == len(p["rows"]),
            )
            for i, p in enumerate(peers)
        ],
        conflicts=conflicts,
        price_conflicts=price_conflicts,
        sync=sync_view,
    )


def simulate():
    """Exercise the real report reconciler with isolated, fixed synthetic rows."""
    from types import SimpleNamespace

    def row(identity, n):
        return dict(
            source="Codex local",
            id=identity,
            chat="synthetic",
            quality="measured",
            at="2026-01-01T10:00:00+00:00",
            input=n,
            output=0,
            estimate=None,
        )

    local = [row("local", 60), row("same", 20), row("conflict", 5)]
    remote = project([row("peer", 40), row("same", 20), row("conflict", 6)])
    peer = dict(name="Simulated Mac", device="test", updated=None, rows=remote)
    view = combined(local, None, SimpleNamespace(peers=[peer], view=lambda: None))
    total = sum(r[3] + r[4] for r in view["local"] + view["peers"][0]["rows"])
    return dict(
        tokens=total, duplicates=view["duplicates"], conflicts=len(view["conflicts"])
    )
