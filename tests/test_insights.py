import json
from datetime import datetime, timedelta
import sqlite3
import time

from fastapi.testclient import TestClient
import pytest
from tracker.api import create
from tracker.collect import LocalLogs
from desktop.summary import countdown, merge_events


def line(kind, s, **p):
    return (
        json.dumps(dict(type=kind, timestamp=f"2026-12-27T14:00:{s:02}Z", payload=p))
        + "\n"
    )


def sample(n):
    return line(
        "event_msg",
        n,
        type="token_count",
        info=dict(
            model_context_window=100,
            total_token_usage=dict(total_tokens=n * 10),
            last_token_usage=dict(
                total_tokens=10, input_tokens=9, output_tokens=1, cached_input_tokens=2
            ),
        ),
        rate_limits=dict(
            secondary=dict(window_minutes=10080, used_percent=n, resets_at=1800000000)
        ),
    )


def wait(c):
    for _ in range(150):
        data = c.get("/api/dashboard").json()
        if data["collectors"]["Codex"].startswith("Active"):
            return data
        time.sleep(0.02)
    raise AssertionError(data["collectors"])


def test_restart_backfill_and_incremental(tmp_path, monkeypatch):
    monkeypatch.delenv("NB_OPENAI_ADMIN_KEY", raising=False)
    path = tmp_path / "rollout-private.jsonl"
    path.write_text(
        line(
            "session_meta",
            0,
            id="privatechat",
            source={"subagent": "review"},
            cwd="/private/path",
        )
        + line("event_msg", 0, type="task_started", turn_id="privateturn")
        + line("turn_context", 0, turn_id="privateturn", model="codex-auto-review")
        + sample(1)
        + sample(2)
        + line("compacted", 3, message="private text")
        + line(
            "event_msg",
            4,
            type="task_complete",
            turn_id="privateturn",
            duration_ms=3800,
            last_agent_message="secret",
        )
        + sample(3)[:-1]
    )
    ledger = tmp_path / "usage.db"

    def app():
        return TestClient(
            create("sqlite:///" + str(ledger), "key", sessions=tmp_path),
            headers={"Authorization": "Bearer key"},
        )

    with app() as c:
        first = wait(c)
        assert len(first["events"]) == 2 and all(
            r["background"] and r["context_window"] == 100 for r in first["events"]
        )
        assert sorted(r["state"] for r in first["activity"]) == [
            "Compaction",
            "Completed",
            "Started",
        ]
        assert sum(r["duration_ms"] or 0 for r in first["activity"]) == 3800
        assert len(first["history"]) == 2 and first["limits"][0]["used_percent"] == 2
        delta = c.get("/api/dashboard", params={"since": first["cursor"]}).json()
        assert delta["incremental"] and all(
            delta[k] == [] for k in ("history", "events", "activity")
        )
        assert c.get("/api/dashboard?widget=true").json()["activity"] == []
    with path.open("a") as out:
        out.write("\n")
    with app() as c:
        second = wait(c)
        assert len(second["events"]) == 3 and len(second["history"]) == 3
        assert not c.get("/api/dashboard", params={"since": first["cursor"]}).json()[
            "incremental"
        ]
    with sqlite3.connect(ledger) as db:
        stored = str(db.execute("select * from records").fetchall())
        assert "secret" not in stored and "private" not in stored
        assert db.execute(
            "select count(*) from records where kind='checkpoint'"
        ).fetchone() == (1,)
    db.close()


def test_client_delta_and_window_history(tmp_path):
    app = create("sqlite:///" + str(tmp_path / "local.db"), "key")
    c = TestClient(app, headers={"Authorization": "Bearer key"})
    url = "/api/dashboard"
    before = c.get(url).json()
    assert TestClient(app).get(url + "?since=" + before["cursor"]).status_code == 401
    w = dict(
        source="Codex account",
        window="Weekly",
        used_percent=45,
        observed="2026-01-01T10:00:00Z",
        reset="2026-01-06T10:00:00Z",
    )
    for _ in range(2):
        app.state.account_windows(dict(windows=[w]))
    app.state.account_windows(
        dict(
            windows=[
                dict(
                    w, observed=w["reset"], reset="2026-01-13T10:00:00Z", used_percent=0
                )
            ]
        )
    )
    event = dict(
        id="same",
        at=before["now"],
        project="p",
        agent="a",
        execution="e",
        quality="measured",
        input=9,
        output=2,
    )
    for src in ("A", "B"):
        assert c.post("/api/events", json=dict(event, source=src)).is_success
    delta = c.get(url, params={"since": before["cursor"]}).json()
    assert len(delta["history"]) == 2
    assert len(merge_events({}, delta)) == 2
    assert len(merge_events(merge_events({}, delta), delta)) == 2
    assert not c.get(url + "?demo_mode=true").json()["history"]
    assert not c.get(url + "?since=invalid").json()["incremental"]
    now = datetime.fromisoformat(w["reset"])
    assert countdown(w["reset"], now) == "Awaiting refresh"
    assert countdown(w["reset"], now - timedelta(seconds=3)) == "00:00:03"
    assert countdown(w["reset"], now - timedelta(hours=25)) == "1d 1h 0m"


def test_checkpoint_boundaries_and_failure(tmp_path):
    path = tmp_path / "rollout-x.jsonl"

    def content(id):
        return (
            line("session_meta", 0, id=id)
            + line("turn_context", 0, turn_id="turn")
            + sample(1)
        )

    path.write_text(content("aaa"))
    db = {}

    def save(key, obj=None):
        if obj is None:
            return db.get(key)
        db[key] = obj

    logs = LocalLogs(tmp_path, save)

    def fail(_):
        raise OSError()

    with pytest.raises(OSError):
        logs.scan(fail, lambda l: None)
    assert not db
    rows = []
    logs.scan(rows.append, lambda l: None)
    logs = LocalLogs(tmp_path, save)
    logs.scan(rows.append, lambda l: None)
    assert len(rows) == 1
    path.write_text(content("bbb"))
    logs.scan(rows.append, lambda l: None)
    assert len(rows) == 2 and rows[0].chat != rows[1].chat
