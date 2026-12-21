from datetime import timedelta
from random import Random

from .domain import Event


def demo(now):
    rng = Random(72)
    rows = []
    for day in range(90):
        for j in range(rng.randint(6, 19)):
            k = rng.choices(range(4), weights=[40, 29, 19, 12])[0]
            source, agent, model = [
                ("OpenAI API", "Research assistant", "gpt-5-mini"),
                ("Codex", "Code reviewer", "gpt-5-codex"),
                ("Scheduled", "Daily digest", "gpt-5"),
                ("ChatGPT", "Writing assistant", "GPT-5"),
            ][k]
            at = now - timedelta(days=day, minutes=j * 7)
            counts = (
                {}
                if k == 3
                else dict(
                    input=rng.randint(3000, 26000),
                    output=rng.randint(1000, 9500),
                    cached=rng.randint(0, 2900),
                    reasoning=rng.randint(0, 950),
                    quality="estimated" if k == 2 and j % 2 else "measured",
                )
            )
            rows.append(
                Event(
                    id=f"demo-{day}-{j}",
                    source=source,
                    at=at,
                    agent=agent,
                    project=["Atlas", "Beacon", "Atlas", "Studio"][k],
                    model=model,
                    execution=f"run-{day:02}-{j:02}",
                    chat=f"{agent} #{day // 3 + 1}",
                    duration_ms=rng.randint(1000, 89000),
                    effort=None if k == 3 else ["medium", "high", "low"][k],
                    **counts,
                ).snapshot()
            )
    return (
        rows,
        [
            dict(
                day=(now.date() - timedelta(days=i)).isoformat(),
                project="Atlas",
                usd_nanos=rng.randint(90000000, 420000000),
                reference="Synthetic invoice",
            )
            for i in range(90)
        ],
        [
            dict(
                source="Codex",
                window="5 hours",
                used_percent=62,
                observed=now.isoformat(),
                reset=(now + timedelta(hours=2)).isoformat(),
            )
        ],
    )
