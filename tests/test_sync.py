import json
import sqlite3

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from desktop.sharing import combined
from desktop.sync_client import RelayError, Sync, seal, unseal
from relay.server import create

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
    from desktop.sharing import APP_VERSION, peer_info, simulate, versioned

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


def test_pause_during_send_survives_restart_and_replays_ledger(tmp_path, monkeypatch):
    import time
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import httpx

    import desktop.sync_client as client

    a, b, k, _ = setup_pair(tmp_path)
    reset = int(datetime(2027, 1, 1, tzinfo=UTC).timestamp())
    now = reset - 1
    monkeypatch.setattr(
        client, "time", SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
    )
    relay = a.client
    requests = []

    def interrupted(req):
        action = json.loads(req.content)["action"]
        requests.append(action)
        if action == "poll":
            return relay.post("/v1", headers=req.headers, content=req.content)
        return httpx.Response(402, json={"error": "monthly_budget", "resume_at": reset})

    a.client = httpx.Client(transport=httpx.MockTransport(interrupted))
    a.tick([event(1)])
    assert requests == ["poll", "send"]
    assert a.status[k]["paused_until"] == reset and a.status[k]["pending"] == 1
    assert a.status[k]["error"] is None
    a.close()
    a = Sync(
        tmp_path / "a",
        httpx.Client(transport=httpx.MockTransport(interrupted)),
        a.vault,
    )
    rows = [event(i) for i in range(1, 151)]
    a.tick(rows, manual=False)
    a.force(rows).join(5)
    assert a.status[k]["paused_until"] == reset and requests == ["poll", "send"]
    a.client.close()
    a.client = relay
    now = reset
    for _ in range(4):
        a.tick(rows, manual=False)
        b.tick([])
    assert not a.status[k]["paused_until"] and a.status[k]["pending"] == 0
    assert a.status[k]["acknowledged"] == 3
    assert len(b.peers[0]["rows"]) == 150
    assert a.status[k]["waiting"] == 0
    a.close()
    b.close()


@pytest.mark.parametrize(
    "reply",
    [
        {"error": "monthly_budget", "resume_at": 9999999999},
        {"error": "other"},
        {"error": "monthly_budget", "resume_at": "bad"},
    ],
)
def test_unrecognized_402_cannot_set_a_pause(tmp_path, reply):
    import httpx

    a, b, k, _ = setup_pair(tmp_path)
    a.client.close()
    a.client = httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(402, json=reply))
    )
    a.tick([event(1)])
    assert (
        a.status[k]["error"]
        and not a.status[k]["paused_until"]
        and not a.status[k]["retry_at"]
    )
    a.close()
    b.close()


def test_folder_continues_during_one_sided_outage_and_deduplicates(tmp_path):
    import httpx

    from desktop.sharing import Exchange

    pc, mac, k, _ = setup_pair(tmp_path)
    opts = {"folder": str(tmp_path), "code": "d" * 64}
    windows = Exchange(dict(opts, name="PC", device="a" * 32))
    apple = Exchange(dict(opts, name="Mac", device="b" * 32))
    rows = [dict(event(1), estimate=110), dict(event(2), estimate=370)]
    mac_rows = [dict(event(3), estimate=100)]
    pc.tick(rows[:1])
    mac.tick(mac_rows)
    pc.tick(rows[:1])
    healthy = pc.client
    calls = []

    def outage(req):
        calls.append(True)
        return httpx.Response(503)

    pc.client = httpx.Client(transport=httpx.MockTransport(outage))
    pc.tick(rows, manual=False)
    pc.tick(rows, manual=False)
    assert pc.status[k]["retry_at"] and len(calls) == 1
    windows.force(rows).join(5)
    apple.force(mac_rows).join(5)
    windows.force(rows).join(5)
    for local, exchange, device in [(rows, windows, pc), (mac_rows, apple, mac)]:
        report = combined(local, exchange, device)
        assert (
            report["folder_health"]["backup"]
            and report["folder_health"]["reports"] == 1
        )
        assert report["duplicates"] == 1
        unique = report["local"] + [row for p in report["peers"] for row in p["rows"]]
        assert (
            sum(r[3] + r[4] for r in unique) == 36 and sum(r[5] for r in unique) == 580
        )
    assert (
        b"private" not in windows.path.read_bytes()
        and b"fake" not in windows.path.read_bytes()
    )
    pc.client.close()
    pc.client = healthy
    pc.force(rows).join(5)
    mac.tick(mac_rows)
    pc.tick(rows)
    assert not pc.status[k]["retry_at"] and not pc.status[k]["pending"]
    report = combined(mac_rows, apple, mac)
    assert report["duplicates"] == 2 and not report["conflicts"]
    assert [(r["transport"], r["counted_elsewhere"]) for r in report["peers"]] == [
        ("Folder", False),
        ("Sync", True),
    ]
    assert sum(len(peer["rows"]) for peer in report["peers"]) == 2
    assert len(mac.peers[0]["rows"]) == 2
    for transport in (pc, mac, windows, apple):
        transport.close()


def test_folder_requires_explicit_consent_for_dual_sharing():
    from desktop.sharing import configured_folder

    previous = {"sharing": {"name": "saved"}}
    assert configured_folder(previous) == previous["sharing"]
    for enabled in (None, False, "false", 1):
        assert (
            configured_folder(dict(previous, sharing_mode="sync", drive_backup=enabled))
            is None
        )
    assert (
        configured_folder(dict(previous, sharing_mode="sync", drive_backup=True))
        == previous["sharing"]
    )
    assert (
        configured_folder(dict(previous, sharing_mode="local", drive_backup=True))
        is None
    )


def test_resume_after_relay_packets_have_expired(tmp_path, monkeypatch):
    import time
    from types import SimpleNamespace

    import desktop.sync_client as client
    import relay.mailbox_api as mailbox

    a, b, k, _ = setup_pair(tmp_path)
    initial = [event(i) for i in range(160)]
    a.tick(initial)
    assert a.status[k]["pending"] == 2
    # A quiet month can exceed the seven-day packet lifetime. The relay
    # still has the pair, but must prune the old ciphertext on next poll.
    now = time.time()
    reset = now + 15 * 86400
    clock = SimpleNamespace(time=lambda: now, monotonic=time.monotonic)
    monkeypatch.setattr(mailbox, "time", clock)
    monkeypatch.setattr(client, "time", clock)
    with a.database() as db:
        pair = a.pairs(db)[0]
    a.error(pair, None, paused_until=reset)
    all_rows = initial + [event(200)]
    now = reset
    for _ in range(4):
        a.tick(all_rows, manual=False)
        b.tick([])
    assert a.status[k]["pending"] == 0 and not a.status[k]["paused_until"]
    assert len(b.peers[0]["rows"]) == len(all_rows)
    a.close()
    b.close()


def test_only_configured_recovery_offsets_are_accepted(monkeypatch):
    from datetime import UTC, datetime
    from types import SimpleNamespace

    import desktop.sync_client as sync

    start = int(datetime(2027, 1, 1, tzinfo=UTC).timestamp())
    now = start - 5
    monkeypatch.setattr(sync, "time", SimpleNamespace(time=lambda: now))
    assert all(sync.valid_resume_at(start + n) for n in (0, 900, 1800, 3600))
    assert not any(sync.valid_resume_at(start + n) for n in (1, 3599, 7200))
    now = start + 901
    assert not sync.valid_resume_at(start + 900)
    assert sync.valid_resume_at(start + 1800)
