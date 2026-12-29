from datetime import datetime, UTC
from threading import Event
import time
import json

from fastapi.testclient import TestClient
from tracker.api import create
from tracker.refresh import Refresh
from tracker.domain import pricing_gap


def test_manual_scan_and_delta(tmp_path, monkeypatch):
    monkeypatch.delenv("NB_OPENAI_ADMIN_KEY", raising=False)
    first, second = tmp_path / "sessions", tmp_path / "extra"
    first.mkdir()
    second.mkdir()
    started, release = Event(), Event()
    calls = []

    def after_scan(events):
        calls.append(len(events))
        started.set()
        assert release.wait(5)
        return []

    app = create(
        "sqlite:///" + str(tmp_path / "ledger.db"),
        "example",
        sessions=first,
        extra=[second],
        on_refresh=after_scan,
    )
    with TestClient(app) as c:
        assert c.post("/api/refresh").status_code == 401
        c.headers["authorization"] = "Bearer example"
        for _ in range(150):
            before = c.get("/api/dashboard").json()
            if all(
                before["collectors"].get(n, "").startswith("Active")
                for n in ("Codex", "Codex folder 1")
            ):
                break
            time.sleep(0.02)
        assert before["refresh"]["completed"] is None
        assert c.get("/api/dashboard?demo_mode=true").json()["refresh"] is None
        assert not calls

        def row(kind, **payload):
            return (
                json.dumps(
                    dict(
                        type=kind,
                        timestamp=datetime.now(UTC).isoformat(),
                        payload=payload,
                    )
                )
                + "\n"
            )

        for i, root in enumerate([first, second]):
            (root / "rollout-refresh.jsonl").write_text(
                row("session_meta", id=f"chat-{i}")
                + row("turn_context", turn_id=f"turn-{i}", model="codex-auto-review")
                + row(
                    "event_msg",
                    type="token_count",
                    info=dict(
                        total_token_usage=dict(total_tokens=5),
                        last_token_usage=dict(
                            input_tokens=4, output_tokens=1, total_tokens=5
                        ),
                    ),
                )
            )
        try:
            assert c.post("/api/refresh").status_code == 202
            assert started.wait(5)
            assert c.post("/api/refresh").json()["running"] is True
            assert c.get("/api/dashboard?widget=true").json()["refresh"]["running"]
        finally:
            release.set()
        app.state.refresh.thread.join(5)
        assert calls == [2]
        current = c.get("/api/dashboard", params={"since": before["cursor"]}).json()
        assert current["refresh"]["success"] and not current["refresh"]["running"]
        assert current["incremental"] and len(current["events"]) == 2
        for e in current["events"]:
            assert e["estimate"] is None and "auto-review" in e["pricing_gap"]
        assert not c.get("/api/dashboard", params={"since": current["cursor"]}).json()[
            "events"
        ]


def test_failures_do_not_replace_last_success():
    refresh = Refresh(lambda: [])
    refresh.start()
    refresh.thread.join(2)
    last = refresh.status["success"]
    assert last

    def failure():
        raise OSError("private path")

    refresh.scan = failure
    refresh.after_scan = lambda: ["Codex account"]
    refresh.start()
    refresh.thread.join(2)
    assert refresh.status["issues"] == ["Local sessions", "Codex account"]
    assert refresh.status["success"] == last
    assert "private" not in str(refresh.status)
    refresh.close()


def test_explain_missing_rates_without_altering_values():
    row = dict(
        at="2026-12-27",
        input=10,
        output=2,
        cached=None,
        model="gpt-5-mini",
        quality="measured",
        estimate=None,
    )
    assert pricing_gap(row) == "Cached input missing"
    assert pricing_gap(dict(row, model="unknown")) == "No registered model rate"
    assert pricing_gap(dict(row, at="2000-01-01")) == "No rate for this date"
    assert (
        pricing_gap(dict(row, model="gpt-6.3-astra", cached=0))
        == "Cache writes unknown or unsupported"
    )
    assert pricing_gap(dict(row, estimate=0)) is None
    assert row["estimate"] is None
