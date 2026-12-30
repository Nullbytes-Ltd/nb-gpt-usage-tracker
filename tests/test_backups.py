import json
import sqlite3
from contextlib import closing

import pytest
from cryptography.exceptions import InvalidTag
from fastapi.testclient import TestClient

from desktop import backups
from tracker.api import create


@pytest.fixture
def ledger(tmp_path):
    src = tmp_path / "usage.db"
    with TestClient(
        create("sqlite:///" + str(src), "abc", sessions=""),
        headers={"authorization": "Bearer abc"},
    ) as c:
        assert c.put(
            "/api/limits",
            json={
                "source": "Codex",
                "window": "Weekly",
                "used_percent": 20,
                "observed": "2024-01-01T10:00Z",
                "reset": "2024-01-02T10:00Z",
            },
        ).is_success
        assert c.post(
            "/api/events",
            json={
                "source": "Codex local",
                "agent": "bot",
                "project": "example",
                "execution": "turn",
                "id": "only",
                "at": "2024-01-01T10:00Z",
                "quality": "measured",
                "reported_total": 123,
            },
        ).is_success
    return tmp_path


def test_portable_restore_and_integrity(ledger):
    pw = "test password only"
    target = ledger / "encrypted.tcat"
    source = ledger / "usage.db"
    before = source.read_bytes()
    backups.export(ledger, target, pw)
    assert b"SQLite format" not in target.read_bytes()
    with pytest.raises(ValueError):
        backups.export(ledger, target, pw)
    dest = ledger / "new.db"
    with pytest.raises(InvalidTag):
        backups.prepare(target, dest, "another password")
    assert not dest.exists()
    assert backups.prepare(target, dest, pw)["event"] == 1
    assert source.read_bytes() == before
    with closing(sqlite3.connect(source)) as db, db:
        db.execute("delete from records where kind='event'")
    safety = backups.install(ledger, dest)
    assert backups.inspect(safety).get("event", 0) == 0
    assert backups.inspect(source)["event"] == 1
    raw = bytearray(target.read_bytes())
    raw[-1] ^= 1
    target.write_bytes(raw)
    with pytest.raises(InvalidTag):
        backups.prepare(target, dest, pw)
    assert not dest.exists()


def test_daily_rotation_and_archive(ledger):
    old = backups.snapshot(ledger)
    for i in range(3):
        (old.parent / f"daily-2024010{i}-111111-aaaaaaaa.db").write_bytes(b"old")
    new = backups.daily(ledger, 2)
    assert new.is_file() and old.exists() and backups.daily(ledger, 2) is None
    assert len(list(old.parent.glob("daily-*.db"))) == 2
    assert backups.archive(ledger, 30) == 1
    assert backups.inspect(ledger / "usage.db")["event"] == 1
    assert backups.inspect(ledger / "usage.db")["archived"] == 1
    assert backups.archive(ledger, 0) == 0
    assert backups.inspect(ledger / "usage.db")["history"] == 1
    (ledger / "backup-policy.json").write_text(json.dumps({"keep": 5}))
    assert backups.policy(ledger) == 5


def test_invalid_snapshot_cannot_replace_live_ledger(ledger):
    invalid = ledger / "wrong.db"
    with closing(sqlite3.connect(invalid)) as db:
        db.execute("create table invalid(x)")
    with pytest.raises(ValueError):
        backups.install(ledger, invalid)
    assert backups.inspect(ledger / "usage.db")["event"] == 1


def test_well_formed_sqlite_with_invalid_event_is_rejected(ledger):
    staged = backups.snapshot(ledger)
    with closing(sqlite3.connect(staged)) as db, db:
        db.execute("UPDATE records SET payload='{}' WHERE kind='event'")
    with pytest.raises(ValueError):
        backups.install(ledger, staged)
    assert backups.inspect(ledger / "usage.db")["event"] == 1
