import json
from datetime import UTC, date
from pathlib import Path
from typing import Annotated, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)
]
Count = Annotated[int, Field(strict=True, ge=0, le=10**11)]
Period = Literal["daily", "weekly", "monthly"]
prices = json.loads(Path(__file__).with_name("prices.json").read_text())


def pricing_gap(row):
    """Explain a missing snapshot without rewriting its historical valuation."""
    if row.get("estimate") is not None:
        return None
    if row.get("quality") == "unavailable":
        return "Usage unavailable"
    model = row.get("model")
    if not model:
        return "Model not reported"
    rates = [p for p in prices if model in p["models"]]
    if not rates:
        if model == "codex-auto-review":
            return "Codex auto-review has no verified API rate"
        return "No registered model rate"
    effective = [p for p in rates if p["from"] <= row["at"][:10]]
    if not effective:
        return "No rate for this date"
    if row.get("input") is None or row.get("output") is None:
        return "Input or output missing"
    if row.get("cached") is None:
        return "Cached input missing"
    if (
        "long" in max(effective, key=lambda p: p["from"])
        and row.get("cache_write") != 0
    ):
        return "Cache writes unknown or unsupported"
    return "No stored estimate"


class Record(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Context(Record):
    agent: Name
    project: Name
    chat: Name | None = None
    execution: Name
    at: AwareDatetime
    duration_ms: Count | None = None
    effort: Name | None = None


class Event(Context):
    id: Name
    source: Name
    model: Name | None = None
    quality: Literal["measured", "estimated", "unavailable"] = "unavailable"
    input: Count | None = None
    output: Count | None = None
    cached: Count | None = None
    cache_write: Count | None = None
    reported_total: Count | None = None
    reasoning: Count | None = None

    @model_validator(mode="after")
    def consistent(self):
        if (self.quality == "unavailable") != (
            self.input is None and self.output is None and self.reported_total is None
        ):
            raise ValueError("Specify token quality consistent with counts")
        if self.reported_total is not None:
            if self.reported_total < (self.input or 0) + (self.output or 0) or (
                None not in (self.input, self.output)
                and self.reported_total != self.input + self.output
            ):
                raise ValueError("Invalid reported total")
        for part, total in [(self.cached, self.input), (self.reasoning, self.output)]:
            if part is not None and (total is None or part > total):
                raise ValueError("Invalid token subset")
        return self

    def snapshot(self):
        row = self.model_dump(mode="json")
        if self.reported_total is None:
            row.pop("reported_total")
        row.update(at=self.at.astimezone(UTC).isoformat(), estimate=None, version=None)
        for p in sorted(prices, key=lambda x: x["from"], reverse=True):
            if (
                self.model in p["models"]
                and row["at"][:10] >= p["from"]
                and None not in (self.input, self.output, self.cached)
            ):
                if "long" in p and self.cache_write != 0:
                    break
                rates = p["long"] if self.input > p.get("threshold", 10**12) else p
                row.update(
                    estimate=(self.input - self.cached) * rates["input"]
                    + self.cached * rates["cached"]
                    + self.output * rates["output"],
                    version=p["version"],
                )
                break
        return row


class Detail(BaseModel):
    cached_tokens: Count | None = None
    cache_write_tokens: Count | None = None
    reasoning_tokens: Count | None = None


class Usage(BaseModel):
    input_tokens: Count | None = None
    output_tokens: Count | None = None
    input_tokens_details: Detail | None = None
    output_tokens_details: Detail | None = None
    prompt_tokens: Count | None = None
    completion_tokens: Count | None = None
    prompt_tokens_details: Detail | None = None
    completion_tokens_details: Detail | None = None
    total_tokens: Count | None = None


class OpenAI(Context):
    id: Name
    model: Name
    usage: Usage | None = None

    def normalize(self):
        u = self.usage or Usage()
        responses = u.input_tokens is not None or u.output_tokens is not None
        if responses and (
            u.prompt_tokens is not None or u.completion_tokens is not None
        ):
            raise ValueError("Mixed usage formats")
        i, o, a, b = (
            (
                u.input_tokens,
                u.output_tokens,
                u.input_tokens_details,
                u.output_tokens_details,
            )
            if responses
            else (
                u.prompt_tokens,
                u.completion_tokens,
                u.prompt_tokens_details,
                u.completion_tokens_details,
            )
        )
        if None not in (i, o, u.total_tokens) and i + o != u.total_tokens:
            raise ValueError("Usage total mismatch")
        return Event(
            **self.model_dump(exclude={"usage"}),
            source="OpenAI API",
            input=i,
            output=o,
            cached=a and a.cached_tokens,
            cache_write=a and a.cache_write_tokens,
            reasoning=b and b.reasoning_tokens,
            reported_total=u.total_tokens if None in (i, o) else None,
            quality="unavailable"
            if i is None and o is None and u.total_tokens is None
            else "measured",
        )


class Charge(Record):
    project: Name
    day: date
    usd_nanos: Annotated[int, Field(strict=True, ge=0, le=9007199254740991)]
    reference: Name


class Limit(Record):
    source: Name
    window: Name
    observed: AwareDatetime
    reset: AwareDatetime
    used_percent: float = Field(ge=0, le=100)

    @model_validator(mode="after")
    def valid(self):
        if self.reset <= self.observed:
            raise ValueError("Reset must follow observation")
        return self


class Budget(Record):
    agent: Name
    period: Period
    tokens: Count = Field(gt=0)
    warn: int = Field(default=80, ge=1, le=100)
