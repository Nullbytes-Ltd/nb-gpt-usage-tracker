"""Shared relay protocol. Only public keys, hashed capabilities and opaque envelopes."""

import hashlib
import hmac
import json
import re
import time
import secrets

WINDOW = 4
WEEK = 7 * 86400
MAX_BODY = 42000


class Declined(Exception):
    pass


def require(ok, code=400):
    if not ok:
        raise Declined(code)


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def key(value):
    require(isinstance(value, str) and re.fullmatch("[a-f0-9]{64}", value))
    return value


def envelope(value, limit=1024):
    require(
        isinstance(value, str)
        and 56 <= len(value) <= limit
        and re.fullmatch("[a-zA-Z0-9+/=]+", value)
    )
    return value


def exchange(store, admin_hash, authorization, body, now=None, before_access=None):
    now = int(time.time()) if now is None else now
    require(len(body) <= MAX_BODY, 413)
    try:
        m = json.loads(body)
    except (ValueError, RecursionError):
        raise Declined(400)
    require(isinstance(m, dict))
    require(
        isinstance(authorization, str)
        and authorization.startswith("Bearer ")
        and len(authorization) <= 300
        and authorization.isascii(),
        401,
    )
    auth = digest(authorization[7:])
    link = key(m.get("link"))
    action = m.get("action")
    seq = m.get("sequence", 0)
    require(type(seq) is int and 0 <= seq < 2**53)
    if before_access and action != "remove":
        before_access(now)
    if action == "create":
        require(len(admin_hash) == 64 and hmac.compare_digest(admin_hash, auth), 403)
        row = dict(expires=now + 600, invite=digest(key(m.get("invite"))), devices=[])
        version = None
    else:
        row = store.read(link)
        require(row and row["expires"] > now, 410)
        version = row["version"]
    devices = row["devices"]
    result = {}
    if action in ("create", "join"):
        if action == "join":
            require(row["invite"] and hmac.compare_digest(row["invite"], auth), 410)
            row["invite"] = None
        public = key(m.get("public"))
        access = digest(key(m.get("access")))
        require(all(d["public"] != public and d["auth"] != access for d in devices))
        devices.append(
            dict(
                public=public,
                auth=access,
                proof=None,
                receipt=None,
                confirmed=0,
                packets={},
            )
        )
        result = {"expires": row["expires"]}
    else:
        me = next((x for x in devices if hmac.compare_digest(x["auth"], auth)), None)
        require(me, 403)
        if action == "remove":
            store.write(link, version, None)
            return {}
        if len(devices) == 1:
            require(action == "poll", 409)
            return {"peer": None}
        peer = devices[1] if me is devices[0] else devices[0]
        dirty = False
        for d in devices:
            for n, item in list(d["packets"].items()):
                if item[0] <= now:
                    del d["packets"][n]
                    dirty = True
        if action == "approve":
            me["proof"] = envelope(m.get("proof"))
            dirty = True
        active = bool(me["proof"] and peer["proof"])
        if active and row["expires"] < now + 89 * 86400:
            row["expires"] = now + 90 * 86400
            dirty = True
        if action == "send":
            require(active and 0 < seq <= peer["confirmed"] + WINDOW, 409)
            if seq > peer["confirmed"] and str(seq) not in me["packets"]:
                me["packets"][str(seq)] = [now + WEEK, envelope(m.get("packet"), 40000)]
                dirty = True
        elif action == "receipt":
            require(active and seq > 0)
            if seq > me["confirmed"]:
                require(seq == me["confirmed"] + 1, 409)
                me["receipt"] = envelope(m.get("proof"))
                me["confirmed"] = seq
                peer["packets"].pop(str(seq), None)
                dirty = True
        elif action == "poll":
            item = peer["packets"].get(str(me["confirmed"] + 1))
            result = dict(
                peer=peer["public"],
                proof=peer["proof"],
                receipt=peer["receipt"],
                confirmed=me["confirmed"],
                queued=list(map(int, me["packets"])),
                packet=item[1] if item else None,
            )
        elif action != "approve":
            raise Declined(400)
        if not dirty:
            return result
    row["version"] = secrets.token_hex(16)
    store.write(link, version, row)
    return result
