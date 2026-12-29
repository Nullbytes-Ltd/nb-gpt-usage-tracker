from pathlib import Path
import tempfile
import unittest

from sharing import Exchange, combined, project
from summary import summary


def event(id):
    return dict(
        source="Codex local",
        chat="private-chat",
        id=id,
        at="2026-12-27T12:10:00Z",
        quality="measured",
        input=6,
        output=4,
        estimate=None,
        agent="secret",
        project="private-project",
        execution="turn",
    )


class Sharing(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        options = dict(folder=folder.name, code="ab" * 32)
        self.mac = Exchange(dict(options, name="Mac", device="a" * 32))
        self.pc = Exchange(dict(options, name="Windows", device="b" * 32))

    def test_force_check_and_folder_health(self):
        self.mac.exchange([event("new")])
        self.pc.next = float("inf")
        self.pc.force([])
        self.pc.worker.join(5)
        view = combined([], self.pc)
        self.assertEqual(len(view["peers"]), 1)
        self.assertTrue(view["folder_health"]["success"])
        self.assertTrue(view["folder_health"]["checked"])
        from unittest.mock import patch

        with patch.object(self.pc, "exchange", side_effect=OSError("private")):
            self.pc.force([])
            self.pc.worker.join(5)
        failed = combined([], self.pc)
        self.assertEqual(failed["peers"], view["peers"])
        self.assertEqual(
            failed["folder_health"]["success"], view["folder_health"]["success"]
        )
        self.assertIn("offline", failed["state"])

    def test_opt_in_and_privacy(self):
        events = [
            event("private-id"),
            dict(event("x"), source="Other"),
            dict(event("y"), quality="estimated"),
        ]
        report = combined(events, None)
        self.assertEqual(len(report["local"]), 1)
        self.assertEqual(report["state"], "Off")
        self.assertNotIn("private", str(report))
        self.assertFalse(self.pc.path.exists())
        self.pc.exchange(events)
        self.assertNotIn(b"Windows", self.pc.path.read_bytes())
        self.assertNotIn(b"private", self.pc.path.read_bytes())

    def test_cross_device_and_rollover(self):
        self.mac.exchange([event("same"), dict(event("extra"), estimate=456)])
        events = [event("same")]
        self.pc.result = self.pc.exchange(events)
        self.pc.next = float("inf")
        report = combined(events, self.pc)
        self.assertEqual(
            report["peers"][0]["rows"], project([dict(event("extra"), estimate=456)])
        )
        self.assertEqual(report["peers"][0]["name"], "Mac")
        data = dict(
            events=events,
            reports=report,
            now="2026-12-27T12:11:00Z",
            account={"lifetime": 323},
            charges=[],
            budgets=[],
            limits=[
                dict(
                    source="Codex account",
                    window="Weekly",
                    used_percent=23,
                    observed="2026-12-27T12:10:00Z",
                    reset="2026-12-28T12:00:00Z",
                )
            ],
            demo=False,
        )
        view = summary(data)
        # Sharing a priced remote event never changes personal widget metrics.
        self.assertEqual(view, summary(dict(data, reports=None)))
        self.assertEqual(view["tokens"], 10)
        self.assertEqual(sum(view["bars"]), 10)
        self.assertEqual(view["remaining"], 77)
        self.assertIsNone(view["cost"])
        self.assertEqual(view["priced"], 0)
        self.assertEqual(view["records"], 1)
        self.assertNotIn("lifetime", view)
        data["now"] = "2026-12-28T12:11:00Z"
        self.assertIsNone(summary(data)["tokens"])
        self.assertIsNone(summary(data)["remaining"])
        self.assertEqual(len(events), 1)

    def test_corrupt_and_unrelated_reports(self):
        self.mac.exchange([event("private-id")])
        self.mac.path.write_bytes(self.mac.path.read_bytes()[:-1])
        Path(self.mac.folder, "unrelated.tcusage").write_bytes(b"bad")
        report = self.pc.exchange([])
        self.assertEqual(report["state"], "Some reports skipped")
        self.assertEqual(report["peers"], [])
        self.pc.close()
        self.pc.exchange([event("new")])
        self.assertEqual(self.pc.last, [])

    def test_large_incremental_snapshot(self):
        rows = [event(str(i)) for i in range(50001)]
        self.pc.exchange(rows)
        parts = list(self.pc.folder.glob("*.part-*"))
        self.assertTrue(parts)
        before = {p: p.read_bytes() for p in parts}
        self.mac.result = self.mac.exchange([])
        self.assertEqual(len(self.mac.result["peers"][0]["rows"]), 50001)
        self.pc.exchange([dict(event("next"), at="2026-12-29T11:00:00Z")] + rows)
        self.assertTrue(all(p.read_bytes() == blob for p, blob in before.items()))
        self.assertEqual(len(self.mac.exchange([])["peers"][0]["rows"]), 50002)
        parts[0].write_bytes(b"partial")
        result = self.mac.exchange([])
        self.assertEqual(result["state"], "Some reports skipped")
        self.assertEqual(len(result["peers"][0]["rows"]), 50001)
