import json
from datetime import datetime, UTC
import httpx
import pytest
from tracker.collect import LocalLogs, bills
from tracker.domain import Event


def test_local(tmp_path):
    file = tmp_path / "rollout-test.jsonl"

    def row(kind, **p):
        return (
            json.dumps(dict(type=kind, timestamp="2026-12-26T14:00:00Z", payload=p))
            + "\n"
        )

    def usage(n):
        return row(
            "event_msg",
            type="token_count",
            info=dict(
                total_token_usage=dict(total_tokens=n),
                last_token_usage=dict(
                    input_tokens=8,
                    cached_input_tokens=5,
                    output_tokens=2,
                    reasoning_output_tokens=1,
                    total_tokens=10,
                    cache_write_input_tokens=0,
                ),
            ),
            rate_limits=dict(
                primary=dict(window_minutes=300, used_percent=23, resets_at=1800000000)
            ),
        )

    file.write_text(
        row("session_meta", id="private", cwd="/sensitive")
        + row("turn_context", turn_id="xyz", model="gpt-6.3-astra", effort="low")
        + row("response_item", text="secret")
        + usage(100)
        + usage(110)
        + usage(110)
        + usage(120)[:-1]
    )
    logs = LocalLogs(tmp_path)
    rows = []
    limits = []

    def scan():
        logs.scan(rows.append, limits.append)

    scan()
    scan()
    assert len(rows) == 1 and rows[0].snapshot()["estimate"] == 106000
    assert limits[0].window == "5 hours" and limits[0].used_percent == 23
    assert all(x not in str(rows) for x in ("secret", "private", "sensitive"))
    with file.open("a") as f:
        f.write("\n")
    scan()
    assert len(rows) == 2
    logs = LocalLogs(tmp_path)
    scan()
    assert rows[:2] == rows[2:]


def test_threshold():
    def cost(i, w):
        return Event(
            source="Codex",
            id="1",
            project="p",
            agent="a",
            execution="b",
            at="2026-12-26T14:00:00Z",
            model="gpt-6.3-astra",
            input=i,
            cached=0,
            output=1,
            cache_write=w,
            quality="measured",
        ).snapshot()["estimate"]

    assert cost(272000, 0) == 272000 * 8000 + 40000
    assert cost(272001, 0) == 272001 * 16000 + 60000
    assert cost(10, None) is None and cost(10, 1) is None


def test_billing_pages():
    end = int(datetime(2025, 1, 1, tzinfo=UTC).timestamp())

    def fake(req):
        assert (
            req.url.host == "api.openai.com"
            and req.url.params["group_by"] == "project_id"
        )
        return httpx.Response(
            200,
            json=dict(
                data=[
                    dict(
                        start_time=end - 86400,
                        end_time=end,
                        results=[
                            dict(
                                amount=dict(value="0.012345678", currency="usd"),
                                project_id="proj",
                            )
                        ],
                    )
                ],
                next_page=None if "page" in req.url.params else "second",
            ),
        )

    with httpx.Client(transport=httpx.MockTransport(fake)) as client:
        assert bills(client, end)[0].usd_nanos == 24691356
    with httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(401))
    ) as client:
        with pytest.raises(httpx.HTTPStatusError):
            bills(client, end)
