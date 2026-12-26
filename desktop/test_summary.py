import unittest
from datetime import UTC, timezone, timedelta
from summary import origin, summary, money


class Projection(unittest.TestCase):
    def setUp(self):
        self.d = dict(
            now="2026-12-21T11:00:00Z",
            events=[],
            charges=[],
            limits=[],
            budgets=[],
            demo=False,
        )

    def test_empty(self):
        self.assertEqual(
            [x[1] for x in summary(self.d, UTC)["values"]], ["—", "—", "0", "—", "—"]
        )
        self.assertEqual(money(0), "$0.00")

    def test_widget_bins(self):
        row = dict(
            project="p",
            agent="a",
            execution="run",
            quality="measured",
            input=9,
            output=1,
            cached=3,
            estimate=50,
        )
        self.d["events"] = [
            dict(row, at=f"2026-12-21T{clock}Z")
            for clock in ["10:30:59", "10:31:01", "11:00:00", "11:00:01"]
        ]
        view = summary(self.d, UTC)
        self.assertEqual(view["tokens"], 30)
        self.assertEqual(view["bars"], [10] + [0] * 28 + [10])
        self.assertEqual(view["cached"], 9)
        self.assertEqual(view["cost"], 150)

    def test_separation(self):
        r = dict(
            project="a",
            agent="b",
            execution="run",
            at="2026-12-21T10:00:00Z",
            quality="measured",
            input=9,
            output=5,
            cached=3,
            reasoning=1,
            estimate=1,
        )
        self.d.update(
            events=[
                r,
                dict(r, quality="estimated", estimate=None),
                dict(r, at="2026-12-20T23:59:59Z"),
                dict(r, output=None, estimate=None),
            ],
            charges=[dict(day="2026-12-21", usd_nanos=1000000000)],
            budgets=[dict(agent="b", status="Warning")],
        )
        view = summary(self.d, UTC)
        self.assertEqual(
            [x[1] for x in view["values"]], ["14", "14", "1", "$1.0000", "$0.000000001"]
        )
        self.assertEqual(view["alerts"], [("b", "Warning")])

    def test_local_midnight_and_independent_limits(self):
        row = dict(
            project="p",
            agent="a",
            execution="x",
            input=9,
            output=1,
            quality="measured",
            estimate=6,
        )
        zone = timezone(timedelta(hours=2))
        self.d.update(
            now="2026-12-21T22:00:00Z",
            events=[dict(row, at="2026-12-21T21:59:59Z")],
            charges=[dict(day="2026-12-21", usd_nanos=22)],
        )
        view = summary(self.d, zone)
        self.assertIsNone(view["tokens"])
        self.assertEqual(view["actual"], 22)
        self.assertEqual(sum(view["bars"]), 10)
        self.d["events"].append(dict(row, at="2026-12-22T00:00:00+02:00"))
        self.d["limits"] = [
            dict(
                source="Codex account",
                window="Weekly",
                used_percent=0,
                observed=self.d["now"],
                reset="2026-12-28T22:00:00Z",
            )
        ]
        view = summary(self.d, zone)
        self.assertEqual(view["tokens"], 10)
        self.assertEqual(view["allowance"]["used_percent"], 0)
        self.assertEqual(view["day"], "2026-12-22")
        self.assertEqual(summary(self.d, timezone(timedelta(hours=-8)))["tokens"], 20)

    def test_windows(self):
        l = dict(
            source="Codex",
            window="5h",
            used_percent=21,
            observed="2026-12-21T09:00:00Z",
            reset="2026-12-21T12:00:00Z",
        )
        self.d["limits"] = [l, dict(l, reset=self.d["now"])]
        self.assertEqual(len(summary(self.d, UTC)["windows"]), 1)

    def test_url(self):
        self.assertEqual(origin("http://127.0.0.1:8000/"), "http://127.0.0.1:8000")
        for bad in [
            "http://example.org",
            "https://user:pass@host",
            "file:///xyz",
            "https://a/?token=1",
        ]:
            with self.assertRaises(ValueError):
                origin(bad)
