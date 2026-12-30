import os
from datetime import UTC, datetime

from fastapi.testclient import TestClient

from tracker.api import assess, create


def test_flow(tmp_path):
    url = os.getenv("TEST_DATABASE_URL") or "sqlite:///" + str(tmp_path / "test.db")
    c = TestClient(create(url, "abc"))
    path = "/api/dashboard"
    assert c.get(path).status_code == 401
    c.headers["Authorization"] = "Bearer abc"

    def read():
        return c.get(path).json()

    assert c.get(path + "?demo_mode=true").json()["events"]
    assert not read()["events"]
    e = dict(
        id="1",
        model="gpt-5-mini",
        at=read()["now"],
        execution="exec",
        project="p",
        agent="bot",
        usage=dict(prompt_tokens=70, completion_tokens=10),
    )
    for _ in range(2):
        assert c.post("/api/openai", json=e).status_code == 200
    assert c.post("/api/openai", json=dict(e, agent="other")).status_code == 409
    assert (
        c.post(
            "/api/openai",
            json=dict(
                e, usage=dict(input_tokens=1, input_tokens_details={"cached_tokens": 2})
            ),
        ).status_code
        == 422
    )
    assert len(read()["events"]) == 1
    assert c.put("/api/alerts", json={"spike": 50}).is_success
    assert read()["watch"]["history"][0]["name"] == "Usage spike"
    assert read()["rollups"]["daily"][-1]["tokens"] == 80
    assert c.get(path + "?widget=true&compact=true").json()["compact"]["tokens"] == 80
    for n, status in [(100, "Warning"), (50, "Exceeded")]:
        assert c.put(
            "/api/budgets", json=dict(agent="bot", period="monthly", tokens=n)
        ).is_success
        assert read()["budgets"][0]["status"] == status
    for n in [12, 25]:
        assert c.put(
            "/api/charges",
            json=dict(project="p", day="2026-01-01", usd_nanos=n, reference="invoice"),
        ).is_success
    assert [x["usd_nanos"] for x in read()["charges"]] == [25]
    assert c.put(
        "/api/limits",
        json=dict(
            source="Codex",
            window="5h",
            observed="2026-01-01T10:00Z",
            reset="2026-01-01T12:00Z",
            used_percent=20,
        ),
    ).is_success
    assert len(read()["limits"]) == 1
    assert c.post(
        "/api/events",
        json=dict(
            source="ChatGPT",
            id="c",
            agent="bot",
            project="p",
            execution="e",
            at=read()["now"],
        ),
    ).is_success
    assert read()["budgets"][0]["excluded"] == 1


def test_boundary():
    b = dict(agent="a", tokens=1, warn=80, period="weekly")
    rows = [
        dict(
            at="2026-01-04T23:59:00+00:00",
            agent="a",
            input=1,
            output=1,
            quality="measured",
        )
    ]
    assert assess(b, rows, datetime(2026, 1, 5, tzinfo=UTC))["used"] is None
