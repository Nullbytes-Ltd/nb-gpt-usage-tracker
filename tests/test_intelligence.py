from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from desktop.summary import summary
from tracker.api import create
from tracker.insights import Calendar, Rules, cycles, evaluate, forecast, week

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)


def sample(hours, used, skew=0, source="Codex"):
    return {
        "observed": (NOW + timedelta(hours=hours)).isoformat(),
        "source": source,
        "reset": (NOW + timedelta(days=2, seconds=skew)).isoformat(),
        "window": "Weekly",
        "used_percent": used,
    }


def test_skew_boundaries_and_confidence():
    readings = [sample(-8, 50), sample(-5, 56, 4), sample(0, 70, 2)]
    assert len(cycles(readings)) == 1
    assert len(cycles(readings + [sample(1, 72, 8)])) == 2
    assert len(cycles(readings + [sample(1, 0, 2)])) == 2
    assert forecast([], [], None, NOW) is None
    f = forecast(readings + [sample(-4, 12, source="Other")], readings[-1:], None, NOW)
    assert f["samples"] == 3 and f["pace"] == 60 and f["confidence"] == "Moderate"
    assert (
        14.99 < f["daily_target"] < 15
        and f["exhaustion"] == (NOW + timedelta(hours=12)).isoformat()
    )
    assert (
        forecast(readings, readings[-1:], None, NOW + timedelta(hours=2))["pace"]
        is None
    )
    assert forecast(readings, readings[-1:], None, NOW + timedelta(days=3)) is None
    assert forecast([], readings[-1:], None, NOW)["confidence"] == "Insufficient"


def test_history_comparison_and_alarms():
    history = [
        sample(-180, 10, -7 * 86400),
        sample(-177, 12, -7 * 86400),
        sample(-173, 17, -7 * 86400),
        sample(-6, 62),
        sample(-4, 75),
        sample(0, 90),
    ]
    f = forecast(history, history[-1:], None, NOW)
    assert f["previous"] == 24 and f["recent"] == 112
    _, alerts = evaluate(
        Rules(low=15, acceleration=25).model_dump(), Calendar(UTC), [], f, NOW
    )
    assert len(alerts) == 2


def event(i, at, **kw):
    return dict(
        {
            "id": str(i),
            "source": "Codex local",
            "agent": "bot",
            "project": "demo",
            "execution": str(i),
            "chat": "one",
            "at": at.isoformat(),
            "model": "gpt-5-mini",
            "quality": "measured",
            "input": 100000,
            "output": 1000,
            "cached": 0,
        },
        **kw,
    )


def test_calendar_rollup_and_alert_idempotence(tmp_path):
    url = "sqlite:///" + str(tmp_path / "local.db")
    now = datetime.now(UTC)
    with TestClient(create(url, "abc", sessions="")) as client:
        assert client.put("/api/alerts", json={}).status_code == 401
        client.headers["authorization"] = "Bearer abc"
        assert client.put("/api/alerts", json={"actual": [-1, 0, 0]}).status_code == 422
        assert (
            client.put("/api/alerts", json={"actual": [True, 0, 0]}).status_code == 422
        )
        rules = {"actual": [100, 0, 0], "equivalent": [1, 1, 1], "spike": 1000}
        assert client.put("/api/alerts", json=rules).is_success
        assert client.get("/api/dashboard").json()["watch"]["history"] == []
        for r in [
            event(1, now),
            event(2, now, model="unknown"),
            event(3, now - timedelta(days=60)),
            event(4, now + timedelta(days=1)),
        ]:
            assert client.post("/api/events", json=r).is_success
        assert client.put(
            "/api/charges",
            json={
                "day": str(now.date()),
                "project": "p",
                "reference": "ref",
                "usd_nanos": 1000000000,
            },
        ).is_success
        view = client.get("/api/dashboard?days=14&details=false").json()
        assert len(view["events"]) == 3
        assert len(view["watch"]["history"]) == 5
        assert view["watch"]["balances"][1]["missing"] == 1
        assert view["rollups"]["weekly"][-1]["day"] == str(week(now.date()))
        assert view["rollups"]["daily"][-1]["tokens"] == 202000
        assert "watch" not in client.get("/api/dashboard?demo_mode=true").json()
        assert (
            client.get("/api/dashboard").json()["watch"]["history"]
            == view["watch"]["history"]
        )
    with TestClient(
        create(url, "abc", sessions=""), headers={"authorization": "Bearer abc"}
    ) as client:
        assert (
            client.get("/api/dashboard").json()["watch"]["history"]
            == view["watch"]["history"]
        )


def test_compact_parity_and_midnight(tmp_path):
    now = NOW.replace(hour=0, minute=2)
    cal = Calendar(UTC)
    events = [
        event(1, now - timedelta(minutes=4)),
        event(2, now),
        event(3, now, quality="estimated"),
        event(4, now + timedelta(minutes=1)),
    ]
    dirty = set()
    for r in events:
        r.update(estimate=40)
        cal.add(r, dirty)
    cal.update(dirty)
    view = {
        "events": events,
        "now": now.isoformat(),
        "charges": [],
        "limits": [],
        "budgets": [],
        "timezone": "UTC",
        "demo": False,
    }
    assert summary(view) == summary(dict(view, events=[], compact=cal.compact(now)))
    assert cal.compact(now)["bars"][-5] == 101000
    with TestClient(
        create("sqlite:///" + str(tmp_path / "compact.db"), "abc", sessions=""),
        headers={"authorization": "Bearer abc"},
    ) as client:
        assert client.post("/api/events", json=event(2, datetime.now(UTC))).is_success
        out = client.get("/api/dashboard?widget=true&compact=true").json()
        assert out["events"] == [] and out["compact"]["tokens"] == 101000


def test_history_cannot_report_completion_ahead_of_its_rows(tmp_path, monkeypatch):
    from tracker import collect
    from tracker.feed import Feed

    start, read = collect.start, Feed.read
    captured = {}

    def startup(*args, **kwargs):
        captured["status"] = args[3]
        captured["status"]["History"] = "Running"
        return start(*args, **kwargs)

    def finish_after_read(*args, **kwargs):
        result = read(*args, **kwargs)
        captured["status"]["History"] = "Completed"
        return result

    monkeypatch.setattr(collect, "start", startup)
    monkeypatch.setattr(Feed, "read", finish_after_read)
    with TestClient(
        create("sqlite:///" + str(tmp_path / "history.db"), "abc", sessions=""),
        headers={"authorization": "Bearer abc"},
    ) as client:
        assert client.get("/api/dashboard").json()["collectors"]["History"] == "Running"
        assert (
            client.get("/api/dashboard").json()["collectors"]["History"] == "Completed"
        )


def test_repeated_crossings_and_notification_preference(tmp_path):
    with TestClient(
        create("sqlite:///" + str(tmp_path / "alerts.db"), "abc", sessions=""),
        headers={"authorization": "Bearer abc"},
    ) as client:
        assert client.post("/api/events", json=event(8, datetime.now(UTC))).is_success
        for threshold in (100, 200000, 100):
            assert client.put(
                "/api/alerts",
                json={"spike": threshold, "notifications": False, "cooldown": 5},
            ).is_success
            state = client.get("/api/dashboard").json()["watch"]
            assert len(state["history"]) == 1 and not state["rules"]["notifications"]
            assert bool(state["active"]) == (threshold == 100)


def test_periods_follow_reporting_zone_and_retain_unknowns():
    from zoneinfo import ZoneInfo

    now = datetime(2026, 2, 1, 23, 0, tzinfo=UTC)
    cal = Calendar(ZoneInfo("Europe/Sofia"))
    dirty = set()
    cal.add(event(1, now - timedelta(hours=2), estimate=20000000), dirty)
    cal.add(event(2, now, estimate=None), dirty)
    cal.update(dirty)
    limits = Rules(actual=[1, 1, 1], equivalent=[1, 1, 1]).model_dump()
    balances, _ = evaluate(
        limits, cal, [{"day": "2026-02-01", "usd_nanos": 10000000}], None, now
    )
    assert [r["value"] for r in balances] == [10000000] * 3 + [None, None, 20000000]
    assert [r["missing"] for r in balances] == [0, 0, 0, 1, 1, 1]
