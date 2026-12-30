import sqlite3
import json
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from relay.server import create
from desktop.sync_client import Sync, RelayError, seal, unseal
from desktop.sharing import combined

ROOT = "https://test.example.org"
ADMIN = "d" * 64


def event(i, amount=10):
    return dict(
        id=str(i),
        source="Codex local",
        chat="fake",
        quality="measured",
        at="2026-03-01T22:00:00+00:00",
        input=amount,
        output=2,
        estimate=None,
    )


def setup_pair(tmp_path, history=True):
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    app = create(tmp_path / "relay.db", ADMIN)
    x, y = [Sync(d, TestClient(app), Fernet(Fernet.generate_key())) for d in (a, b)]
    invite = x.control(
        "create", name="private pc", url=ROOT, key=ADMIN, history=history
    )["invitation"]
    with pytest.raises(RelayError):
        y.control("create", name="device", url=ROOT, key="x" * 40)
    y.control("join", name="private mac", invitation=invite, history=history)
    with pytest.raises(RelayError):
        Sync(tmp_path, TestClient(app), Fernet(Fernet.generate_key())).control(
            "join", name="third", invitation=invite
        )
    x.tick([event(1)])
    k = next(iter(x.status))
    words = x.status[k]["words"]
    assert words and words == y.status[k]["words"]
    with pytest.raises(ValueError):
        x.control("approve", link=k, words="wrong")
    x.control("approve", link=k, words=words)
    x.tick([event(1)])
    assert not x.peers
    y.control("approve", link=k, words=words)
    return x, y, k, app


def test_exchange(tmp_path):
    a, b, k, app = setup_pair(tmp_path)
    rows = [event(i) for i in range(730)]
    a.tick(rows)
    assert a.status[k]["pending"] == 4
    assert a.status[k]["waiting"] == 730 - 4 * 128
    assert a.status[k]["checked"] and a.status[k]["contact"]
    assert a.status[k]["last_received"] is None
    with sqlite3.connect(tmp_path / "relay.db") as db:
        raw = db.execute("select body from links").fetchone()[0]
        assert all(
            v not in raw
            for v in ("private pc", "private mac", "2026-03-01", "fake", ADMIN)
        )
    for _ in range(4):
        b.tick([event(0), event(2, 20)])
    assert len(b.peers[0]["rows"]) == 512
    a.tick(rows)
    b.close()
    b = Sync(tmp_path / "b", TestClient(app), b.vault)
    b.tick([event(0)])
    b.tick([event(0)])
    assert len(b.peers[0]["rows"]) == 730
    a.tick(rows)
    report = combined(rows, None, a)
    assert len(report["conflicts"]) == 1
    assert len(report["local"]) == 729 and report["peers"][0]["rows"] == []
    assert a.status[k]["pending"] == 0
    assert a.status[k]["waiting"] == 0 and a.status[k]["acknowledged"] == 6
    assert b.status[k]["last_received"]
    assert len(combined([event(2, 20), event(0)], None, b)["conflicts"]) == 1
    a.control("remove", link=k)
    assert not a.peers
    a.tick(rows)
    b.tick([])
    assert not b.peers and not a.status and not b.status


def test_new_only_tamper_and_price(tmp_path):
    a, b, k, _ = setup_pair(tmp_path, False)
    a.tick([event(0)])
    assert a.status[k]["pending"] == 0
    with a.database() as db:
        p = a.pairs(db)[0]
    with b.database() as db:
        other = b.pairs(db)[0]
    packet = seal(p, "receipt", 1)
    assert unseal(other, "receipt", packet) == 1
    with pytest.raises(ValueError):
        unseal(other, "approve", packet)
    with pytest.raises(ValueError):
        unseal(p, "receipt", packet)
    from nacl.exceptions import CryptoError

    with pytest.raises(CryptoError):
        unseal(other, "receipt", packet[:35] + "AAAA" + packet[39:])
    future = dict(event(3), at="2099-01-01T00:00:00Z")
    a.tick([future])
    b.tick([])
    r = combined([dict(future, estimate=12)], None, b)
    assert r["price_conflicts"] == 1 and r["local"][0][5] is None
    assert not r["conflicts"]


def test_vault_on_windows(tmp_path):
    import sys

    if sys.platform != "win32":
        pytest.skip("Windows only")
    from desktop.sync_vault import open_vault

    protected = open_vault(tmp_path).encrypt(b"test")
    assert open_vault(tmp_path).decrypt(protected) == b"test"


def test_relay_limits(tmp_path):
    c = TestClient(create(tmp_path / "test.db", ADMIN))
    assert c.post("/v1", content=b"x" * 50000).status_code == 413
    assert c.post("/v1", json={}).status_code == 401
    assert (
        c.post(
            "/v1",
            json={"link": "0" * 64, "action": "poll"},
            headers={"Authorization": "Bearer test"},
        ).status_code
        == 410
    )


def test_interrupted_receipt_and_offline_revoke(tmp_path, monkeypatch):
    import httpx

    x, y, k, app = setup_pair(tmp_path)
    x.tick([event(7)])
    call = y.call

    def outage(pair, action, **kw):
        if action in ("receipt", "remove"):
            raise httpx.ConnectError("unavailable")
        return call(pair, action, **kw)

    monkeypatch.setattr(y, "call", outage)
    y.tick([])
    assert y.status[k]["error"] and len(y.peers[0]["rows"]) == 1
    monkeypatch.setattr(y, "call", call)
    y.tick([])
    x.tick([event(7)])
    assert x.status[k]["pending"] == 0 and len(y.peers[0]["rows"]) == 1
    monkeypatch.setattr(y, "call", outage)
    y.control("remove", link=k)
    y.tick([])
    assert y.status[k]["state"] == "Disconnecting" and not y.peers
    with y.database() as db:
        assert "private" not in y.pairs(db)[0]
    monkeypatch.setattr(y, "call", call)
    y.tick([])
    x.tick([])
    assert not x.status and not y.status


def test_over_50000(tmp_path):
    a, b, k, _ = setup_pair(tmp_path)
    a.tick([event(i) for i in range(50001)])
    assert a.status[k]["pending"] == 4 and not a.status[k]["error"]
    b.tick([])
    assert len(b.peers[0]["rows"]) == 128
    a.tick([event(i) for i in range(50001)])
    assert a.status[k]["pending"] == 4 and not a.status[k]["error"]


def test_expired_invite(tmp_path):
    import time

    app = create(tmp_path / "local.db", ADMIN)
    x = Sync(tmp_path, TestClient(app), Fernet(Fernet.generate_key()))
    invite = x.control("create", name="A", url=ROOT, key=ADMIN)["invitation"]
    with sqlite3.connect(tmp_path / "local.db") as db:
        doc = json.loads(db.execute("select body from links").fetchone()[0])
        doc["expires"] = int(time.time()) - 1
        db.execute("update links set body=?", (json.dumps(doc),))
    sub = tmp_path / "other"
    sub.mkdir()
    y = Sync(sub, TestClient(app), Fernet(Fernet.generate_key()))
    with pytest.raises(RelayError):
        y.control("join", name="B", invitation=invite)
    x.tick([])
    assert not x.status


def test_force_bypasses_interval_and_recovers(tmp_path):
    a, b, k, _ = setup_pair(tmp_path)
    try:
        a.next = float("inf")
        a.snapshot([event(1)])
        assert not a.worker
        a.force([event(1)])
        a.worker.join(5)
        b.force([])
        b.worker.join(5)
        assert len(b.peers[0]["rows"]) == 1
        assert b.status[k]["last_received"]
        a.force([event(1)])
        a.worker.join(5)
        assert not a.status[k]["pending"]
    finally:
        a.close()
        b.close()


def test_safe_preview_and_version_compatibility(tmp_path):
    from desktop.sharing import simulate, versioned, peer_info, APP_VERSION

    assert simulate() == {"tokens": 120, "conflicts": 1, "duplicates": 1}
    label = "A" * 36
    assert peer_info(versioned(label)) == (label, None)
    a, b, _, _ = setup_pair(tmp_path)
    a.tick([event(1)])
    b.tick([event(1)])
    assert b.peers[0]["version"] == APP_VERSION
    result = combined([event(1)], None, b)
    assert result["duplicates"] == 1 and not result["peers"][0]["rows"]
    assert result["peers"][0]["observed_days"] == ["2026-03-01"]
    a.close()
    b.close()
