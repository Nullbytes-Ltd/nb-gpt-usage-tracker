"""Opt-in pairwise encrypted replication. Peer rows never enter the usage ledger."""

import hashlib
import json
import re
import secrets
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from datetime import datetime, UTC, timedelta
from pathlib import Path
import httpx
from nacl.public import Box, PrivateKey, PublicKey
from nacl.encoding import Base64Encoder

if __package__:
    from .sharing import validate, project, versioned, peer_info
    from .sync_vault import open_vault
else:
    from sharing import validate, project, versioned, peer_info
    from sync_vault import open_vault

BATCH = 128
WINDOW = 4
WORDS = "amber birch coral dawn ember fern gold hazel indigo jade kite lilac mint navy olive peach quartz river silver teal umber violet wave xenon yellow zinc apple berry cedar dusk elm frost".split()


def stamp():
    return datetime.now(UTC).isoformat()


def check(ok):
    if not ok:
        raise ValueError("Invalid pairing or message")


def origin(url):
    url = url.strip().rstrip("/")
    check(
        len(url) < 255
        and re.fullmatch(r"https://(?:[a-zA-Z0-9-]+\.)+[a-zA-Z]{2,63}", url)
    )
    return url


def confirmation(pair):
    pubs = sorted([pair["public"], pair["peer"]])
    fingerprint = hashlib.sha256(bytes.fromhex(pair["link"] + "".join(pubs))).digest()
    return (
        " ".join(WORDS[x % 32] for x in fingerprint[:6]) + " " + fingerprint[6:10].hex()
    )


def cipher(pair):
    return Box(
        PrivateKey(bytes.fromhex(pair["private"])),
        PublicKey(bytes.fromhex(pair["peer"])),
    )


def seal(pair, kind, data):
    msg = json.dumps(
        [pair["link"], pair["public"], kind, data],
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode()
    return cipher(pair).encrypt(msg, encoder=Base64Encoder).decode()


def unseal(pair, kind, text):
    link, sender, tag, data = json.loads(
        cipher(pair).decrypt(text.encode(), encoder=Base64Encoder)
    )
    check((link, sender, tag) == (pair["link"], pair["peer"], kind))
    return data


class RelayError(Exception):
    pass


class BudgetPaused(RelayError):
    def __init__(self, resume_at):
        super().__init__(402)
        self.resume_at = resume_at


def next_month():
    now = datetime.fromtimestamp(time.time(), UTC)
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return int((start + timedelta(days=32)).replace(day=1).timestamp())


def valid_resume_at(value):
    if type(value) is not int:
        return False
    now = time.time()
    this_month = datetime.fromtimestamp(now, UTC).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    return value > now and any(
        value - boundary in (0, 900, 1800, 3600)
        for boundary in (int(this_month.timestamp()), next_month())
    )


def request(client, url, token, **body):
    with client.stream(
        "POST",
        origin(url) + "/v1",
        headers={"Authorization": "Bearer " + token},
        json=body,
    ) as res:
        if res.status_code not in (200, 402):
            raise RelayError(res.status_code)
        data = bytearray()
        for block in res.iter_bytes():
            check(len(data) + len(block) <= 50000)
            data.extend(block)
        result = json.loads(data)
        if res.status_code == 402:
            if (
                isinstance(result, dict)
                and result.get("error") == "monthly_budget"
                and valid_resume_at(result.get("resume_at"))
            ):
                raise BudgetPaused(result["resume_at"])
            raise RelayError(402)
        return result


class Sync:
    def __init__(self, path, client=None, vault=None):
        self.path = Path(path)
        self.file = self.path / "sync.db"
        self.vault = vault
        self.client = client or httpx.Client(
            timeout=8, trust_env=False, follow_redirects=False
        )
        self.lock = threading.RLock()
        self.schedule = threading.Lock()
        self.closed = threading.Event()
        self.next = 0
        self.worker = None
        self.status = {}
        self.peers = []
        self.cache = {}
        self.issue = None
        if self.file.exists():
            try:
                self.reload()
            except Exception:
                self.issue = "Unlock the system credential store to resume sync."

    @contextmanager
    def database(self):
        if not self.vault:
            self.vault = open_vault(self.path)
        with closing(sqlite3.connect(self.file)) as db, db:
            db.executescript("""
              CREATE TABLE IF NOT EXISTS pairs(link TEXT PRIMARY KEY, config BLOB);
              CREATE TABLE IF NOT EXISTS sent(link TEXT,id TEXT,seq INTEGER,PRIMARY KEY(link,id));
              CREATE TABLE IF NOT EXISTS outbox(link TEXT,seq INTEGER,data TEXT,PRIMARY KEY(link,seq));
              CREATE TABLE IF NOT EXISTS received(link TEXT,id TEXT,data TEXT,PRIMARY KEY(link,id));
            """)
            yield db

    def save(self, db, p):
        db.execute(
            "INSERT OR REPLACE INTO pairs VALUES (?,?)",
            (p["link"], self.vault.encrypt(json.dumps(p).encode())),
        )

    def pairs(self, db):
        return [
            json.loads(self.vault.decrypt(x[0]))
            for x in db.execute("SELECT config FROM pairs")
        ]

    def reload(self):
        peers = []
        status = {}
        with self.database() as db:
            for p in self.pairs(db):
                k = p["link"]
                status[k] = dict(
                    link=k,
                    relay=p["url"],
                    name=p.get("name", ""),
                    peer=peer_info(p.get("label", ""))[0],
                    state=p["state"],
                    updated=p.get("updated"),
                    contact=p.get("contact"),
                    checked=p.get("checked"),
                    last_received=p.get("last_received"),
                    waiting=p.get("waiting"),
                    acknowledged=p.get("sent", 0),
                    expires=p.get("expires"),
                    error=p.get("error"),
                    paused_until=p.get("paused_until"),
                    retry_at=p.get("retry_at"),
                    history=p.get("since") is None,
                    words=confirmation(p) if p["state"] == "Verify" else None,
                    pending=db.execute(
                        "SELECT count(*) FROM outbox WHERE link=?", (k,)
                    ).fetchone()[0],
                )
                if p.get("label") and p["state"] == "Linked":
                    high, prior = self.cache.get(k, (0, []))
                    batch = list(
                        db.execute(
                            "SELECT rowid,data FROM received WHERE link=? AND rowid>? ORDER BY rowid",
                            (k, high),
                        )
                    )
                    rows = prior
                    if batch:
                        rows = prior + [json.loads(r[1]) for r in batch]
                        self.cache[k] = (batch[-1][0], rows)
                    peers.append(
                        dict(
                            name=peer_info(p["label"])[0],
                            version=peer_info(p["label"])[1],
                            updated=p.get("updated") if p.get("received") else None,
                            device=k[:32],
                            rows=rows,
                        )
                    )
        self.cache = {
            k: v
            for k, v in self.cache.items()
            if k in status and status[k]["state"] == "Linked"
        }
        self.status = status
        self.peers = peers
        self.issue = None

    def view(self):
        return {"links": list(self.status.values()), "error": self.issue}

    def call(self, p, action, **kw):
        if self.closed.is_set():
            raise RuntimeError()
        return request(
            self.client, p["url"], p["access"], action=action, link=p["link"], **kw
        )

    def control(
        self,
        action,
        name="",
        url="",
        key="",
        invitation="",
        history=False,
        link="",
        words="",
    ):
        with self.lock:
            check(not self.closed.is_set())
            with self.database() as db:
                pairs = self.pairs(db)
                result = {}
                if action in ("create", "join"):
                    check(
                        len(pairs) < 12
                        and 0 < len(name.strip()) <= 36
                        and name.isprintable()
                    )
                    private = PrivateKey.generate()
                    public = bytes(private.public_key).hex()
                    access = secrets.token_hex(32)
                    peer = None
                    if action == "create":
                        url = origin(url)
                        link = secrets.token_hex(32)
                        invite = secrets.token_hex(32)
                        check(32 <= len(key) <= 256 and key.isascii())
                        response = request(
                            self.client,
                            url,
                            key,
                            action=action,
                            link=link,
                            public=public,
                            invite=invite,
                            access=access,
                        )
                        result["invitation"] = url + "/#tc1=" + link + invite + public
                    else:
                        host, sep, code = invitation.strip().partition("/#tc1=")
                        check(sep and re.fullmatch("[a-f0-9]{192}", code))
                        url = origin(host)
                        link, invite, peer = code[:64], code[64:128], code[128:]
                        check(not any(p["link"] == link for p in pairs))
                        response = request(
                            self.client,
                            url,
                            invite,
                            action=action,
                            link=link,
                            public=public,
                            access=access,
                        )
                    p = dict(
                        link=link,
                        name=name.strip(),
                        access=access,
                        private=bytes(private).hex(),
                        public=public,
                        peer=peer,
                        url=url,
                        state="Verify" if peer else "Invited",
                        expires=response["expires"],
                        since=None if history is True else stamp(),
                        sent=0,
                        received=0,
                    )
                    self.save(db, p)
                else:
                    p = next((x for x in pairs if x["link"] == link), None)
                    check(p)
                    if action == "approve":
                        check(
                            p["state"] == "Verify"
                            and confirmation(p) == words
                            and p["expires"] > time.time()
                        )
                        p["wire_name"] = versioned(p["name"])
                        self.call(
                            p, "approve", proof=seal(p, "approve", p["wire_name"])
                        )
                        p["state"] = "Approved"
                        self.save(db, p)
                    elif action == "remove":
                        self.remove(db, p, True)
                    else:
                        raise ValueError()
            self.reload()
            self.next = 0
            return result

    def remove(self, db, p, notify):
        k = p["link"]
        for table in ("pairs", "received", "sent", "outbox"):
            db.execute(f"DELETE FROM {table} WHERE link=?", (k,))
        if notify:
            # Drop the data key immediately even offline. Keep only a revocation capability.
            self.save(
                db,
                dict(link=k, url=p["url"], access=p["access"], state="Disconnecting"),
            )

    def step(self, p, rows):
        k = p["link"]
        if p["state"] == "Disconnecting":
            self.call(p, "remove")
            with self.database() as db:
                self.remove(db, p, False)
            return
        p["checked"] = stamp()
        reply = self.call(p, "poll")
        p["error"] = None
        for field in ("paused_until", "retry_at", "failures"):
            p.pop(field, None)
        p["contact"] = stamp()
        peer = reply.get("peer")
        if not peer:
            if p["state"] != "Invited":
                raise ValueError("Missing peer")
            with self.database() as db:
                self.save(db, p)
            return
        check(re.fullmatch("[0-9a-f]{64}", peer) and peer != p["public"])
        if not p["peer"]:
            p.update(peer=peer, state="Verify")
        check(p["peer"] == peer)
        if p["state"] == "Linked" and not reply.get("proof"):
            raise ValueError("Missing linked peer approval")
        if p["state"] in ("Invited", "Verify") or not reply.get("proof"):
            with self.database() as db:
                self.save(db, p)
            return
        label = unseal(p, "approve", reply["proof"])
        check(isinstance(label, str) and 1 <= len(label) <= 36 and label.isprintable())
        p.update(
            label=label,
            updated=p.get("updated"),
            state="Linked",
            expires=None,
            contact=stamp(),
        )
        with self.database() as db:
            if reply.get("receipt"):
                accepted = unseal(p, "receipt", reply["receipt"])
                check(
                    type(accepted) is int
                    and p["sent"] <= accepted <= p["sent"] + WINDOW
                )
                if accepted > p["sent"]:
                    check(
                        db.execute(
                            "SELECT 1 FROM outbox WHERE link=? AND seq=?", (k, accepted)
                        ).fetchone()
                    )
                    db.execute(
                        "DELETE FROM outbox WHERE link=? AND seq<=?", (k, accepted)
                    )
                    p["sent"] = accepted
            confirmed = reply["confirmed"]
            check(
                type(confirmed) is int
                and confirmed in (p["received"], p["received"] - 1)
            )
            if reply["packet"] and confirmed == p["received"]:
                seq, doc = unseal(p, "rows", reply["packet"])
                check(type(seq) is int and seq == p["received"] + 1)
                validate(doc)
                check(doc["name"] == label and 0 < len(doc["rows"]) <= BATCH)
                db.executemany(
                    "INSERT INTO received VALUES (?,?,?)",
                    [(k, r[0], json.dumps(r)) for r in doc["rows"]],
                )
                p.update(received=seq, updated=doc["updated"], last_received=stamp())
            pending = dict(db.execute("SELECT seq,data FROM outbox WHERE link=?", (k,)))
            p["waiting"] = 0
            if rows:
                known = {
                    r[0] for r in db.execute("SELECT id FROM sent WHERE link=?", (k,))
                }
                fresh = [
                    r
                    for r in rows
                    if r[0] not in known
                    and (
                        not p["since"]
                        or datetime.fromisoformat(r[2])
                        >= datetime.fromisoformat(p["since"])
                    )
                ]
                capacity = (WINDOW - len(pending)) * BATCH
                p["waiting"] = max(0, len(fresh) - capacity)
                for i in range(0, min(len(fresh), capacity), BATCH):
                    batch = fresh[i : i + BATCH]
                    seq = p["sent"] + len(pending) + 1
                    doc = validate(
                        dict(
                            name=p.get("wire_name", p["name"]),
                            updated=stamp(),
                            rows=batch,
                        )
                    )
                    packet = seal(p, "rows", [seq, doc])
                    check(len(packet) <= 40000)
                    db.execute("INSERT INTO outbox VALUES (?,?,?)", (k, seq, packet))
                    db.executemany(
                        "INSERT INTO sent VALUES (?,?,?)",
                        [(k, r[0], seq) for r in batch],
                    )
                    pending[seq] = packet
            self.save(db, p)
        # Acknowledge only after the receive cursor and payload have committed together.
        if p["received"] > confirmed:
            self.call(
                p,
                "receipt",
                sequence=p["received"],
                proof=seal(p, "receipt", p["received"]),
            )
        for seq, packet in pending.items():
            if seq not in reply["queued"]:
                self.call(p, "send", sequence=seq, packet=packet)

    def tick(self, events, *, manual=True):
        with self.lock:
            if self.closed.is_set() or not self.file.exists():
                return
            with self.database() as db:
                pairs = self.pairs(db)
        rows = None
        for p in pairs:
            with self.lock:
                if self.closed.is_set():
                    return
                with self.database() as db:
                    p = next(
                        (x for x in self.pairs(db) if x["link"] == p["link"]), None
                    )
                if not p or p.get("paused_until", 0) > time.time():
                    continue
                if not manual and p.get("retry_at", 0) > time.time():
                    continue
                if rows is None:
                    rows = project(events)
                try:
                    self.step(p, rows)
                except BudgetPaused as exc:
                    self.error(p, None, paused_until=exc.resume_at)
                except RelayError as exc:
                    if exc.args[0] == 410:
                        with self.database() as db:
                            self.remove(db, p, False)
                    elif exc.args[0] == 429 or 500 <= exc.args[0] < 600:
                        self.error(
                            p, "Relay unavailable. Retrying automatically.", outage=True
                        )
                    else:
                        self.error(p, "Relay busy or access declined. Retrying.")
                except httpx.HTTPError:
                    self.error(p, "Offline. Retrying with saved progress.", outage=True)
                except Exception:
                    self.error(p, "Sync paused. Check pairing or reconnect.")
        with self.lock:
            self.reload()

    def error(self, p, reason, *, paused_until=None, outage=False):
        with self.database() as db:
            latest = next((x for x in self.pairs(db) if x["link"] == p["link"]), None)
            if latest:
                latest["checked"] = stamp()
                latest["error"] = reason
                latest.pop("paused_until", None)
                latest.pop("retry_at", None)
                if paused_until:
                    latest["paused_until"] = paused_until
                elif outage:
                    attempts = min(5, latest.get("failures", 0) + 1)
                    latest["failures"] = attempts
                    latest["retry_at"] = int(time.time()) + min(
                        300, 30 * 2 ** (attempts - 1)
                    )
                self.save(db, latest)

    def force(self, events):
        with self.schedule:
            if not self.closed.is_set():
                return self.schedule_tick(events, True)

    def snapshot(self, events):
        with self.schedule:
            self.schedule_tick(events, False)

    def schedule_tick(self, events, force):
        if not force and (
            self.closed.is_set()
            or not self.file.exists()
            or time.monotonic() < self.next
            or (self.worker and self.worker.is_alive())
        ):
            return
        self.next = time.monotonic() + (
            4 if any(p["state"] != "Linked" for p in self.status.values()) else 30
        )

        previous = self.worker

        def run():
            try:
                if previous:
                    previous.join()
                self.tick(events, manual=force)
            except Exception:
                self.issue = "Sync unavailable. Check your credential store and relay."

        self.worker = threading.Thread(target=run, daemon=True)
        self.worker.start()
        return self.worker

    def close(self):
        self.closed.set()
        self.client.close()
        if self.worker:
            self.worker.join(10)
