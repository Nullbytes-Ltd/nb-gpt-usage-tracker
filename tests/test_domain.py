import pytest

from tracker.domain import Event, OpenAI

base = dict(
    at="2026-01-01T00:00:00Z",
    agent="a",
    execution="run",
    project="p",
    model="gpt-5-mini",
    id="r",
)


def adapt(**usage):
    return OpenAI(**base, usage=usage).normalize().snapshot()


def test_price():
    assert (
        adapt(
            input_tokens=10,
            input_tokens_details={"cached_tokens": 2},
            output_tokens=4,
            output_tokens_details={"reasoning_tokens": 3},
        )["estimate"]
        == 10050
    )
    assert adapt(prompt_tokens=10, completion_tokens=2)["estimate"] is None
    assert adapt()["quality"] == "unavailable"
    assert (
        adapt(
            prompt_tokens=0,
            completion_tokens=0,
            prompt_tokens_details={"cached_tokens": 0},
        )["estimate"]
        == 0
    )


@pytest.mark.parametrize(
    "bad",
    [
        dict(input_tokens=-1),
        dict(input_tokens=1, input_tokens_details={"cached_tokens": 2}),
        dict(output_tokens=0, completion_tokens=2),
        dict(input_tokens=2, output_tokens=1, total_tokens=4),
    ],
)
def test_bad(bad):
    with pytest.raises(ValueError):
        adapt(**bad)


def test_unknown():
    assert (
        Event(
            **dict(base, model="unknown"),
            source="custom",
            quality="estimated",
            input=2,
            output=2,
            cached=0,
        ).snapshot()["estimate"]
        is None
    )
