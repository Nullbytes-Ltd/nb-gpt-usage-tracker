import json
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo
from fastapi import APIRouter
from fastapi.testclient import TestClient
from tracker.api import create, assess
from tracker.collect import Cursor
from tracker.domain import OpenAI
from desktop.summary import summary
from desktop.codex_account import normalize


def line(kind, s, **p):
    return dict(type=kind, timestamp=f"2026-01-01T00:00:{s:02}Z", payload=p)


def sample(total, s, delta=10, wrong=False):
    return line(
        "event_msg",
        s,
        type="token_count",
        info={
            "total_token_usage": dict(
                total_tokens=total,
                input_tokens=total // 2 if not wrong else 1,
                output_tokens=total // 2 if not wrong else total - 1,
            ),
            "last_token_usage": dict(
                total_tokens=delta, input_tokens=delta // 2, output_tokens=delta // 2
            ),
        },
    )


def test_diagnostics_and_reset_ids():
    c = Cursor(session="a", turn="b")
    first = list(c.parse(sample(10, 1)))[0]
    assert not list(c.parse(sample(10, 2))) and c.repeats == 1
    assert not list(c.parse(sample(30, 3))) and c.gaps == 1
    assert not list(c.parse(sample(4, 4, 4))) and c.regressions == 1
    assert not list(c.parse(sample(40, 5, wrong=True))) and c.inconsistent == 1
    assert not list(c.parse(sample(0, 6, 0))) and c.resets == 1
    after = list(c.parse(sample(10, 7)))[0]
    assert after.id != first.id and after.input == 5
    c.turn = "new"
    assert list(c.parse(sample(4, 8, 4)))[0].output == 2 and c.resets == 2
    assert c.last_good and c.last_issue


def test_zone_and_totals_only():
    e = (
        OpenAI(
            id="t",
            agent="a",
            execution="e",
            project="p",
            at="2026-01-01T22:17:00Z",
            model="gpt-5-mini",
            usage={"total_tokens": 148},
        )
        .normalize()
        .snapshot()
    )
    assert e["reported_total"] == 148 and e["input"] is None and e["estimate"] is None
    data = dict(
        timezone="America/New_York",
        demo=False,
        events=[e],
        now="2026-01-02T00:01:00Z",
        charges=[],
        limits=[],
        budgets=[],
    )
    assert summary(data)["tokens"] == 148
    b = dict(agent="a", period="daily", tokens=100, warn=80)
    now = datetime.fromisoformat(data["now"])
    assert assess(b, [e], now)["used"] is None
    assert assess(b, [e], now, ZoneInfo(data["timezone"]))["used"] == 148


def test_account_profiles():
    tags = [
        normalize({"account": {"type": "chatgpt", "email": email}}, {}, {}, b"local")
        for email in ("a@example.org", "b@example.org", "A@example.org")
    ]
    assert "example.org" not in str(tags)
    assert tags[0]["profile"] == tags[2]["profile"] != tags[1]["profile"]


def test_historical_import(tmp_path, monkeypatch):
    monkeypatch.delenv("NB_OPENAI_ADMIN_KEY", raising=False)
    for name in ("sessions", "archived_sessions"):
        folder = tmp_path / name
        folder.mkdir()
        f = folder / "rollout-test.jsonl"
        f.write_text(
            "".join(
                json.dumps(r) + "\n"
                for r in (
                    line("session_meta", 0, id=name),
                    line("turn_context", 1, turn_id=name),
                    sample(10, 2),
                )
            )
        )
        os.utime(f, (time.time() - 9 * 86400,) * 2)
    app = create(
        "sqlite:///" + str(tmp_path / "ledger.db"),
        "key",
        desktop_router=APIRouter(),
        sessions=tmp_path / "sessions",
    )
    with TestClient(app) as c:
        assert c.post("/api/desktop/history").status_code == 401
        c.headers["Authorization"] = "Bearer key"
        assert not c.get("/api/dashboard").json()["events"]
        for count, archive in [(1, False), (2, True), (2, True)]:
            assert c.post(
                "/api/desktop/history", params={"archives": archive}
            ).is_success
            for _ in range(120):
                d = c.get("/api/dashboard").json()
                if d["collectors"]["History"] == "Completed":
                    break
                time.sleep(0.025)
            assert len(d["events"]) == count
            assert d["diagnostics"]["files"] == count
