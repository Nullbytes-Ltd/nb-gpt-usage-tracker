import unittest
from codex_account import normalize


class Account(unittest.TestCase):
    def test_minimal_snapshot(self):
        account = {
            "userId": "secret",
            "account": {
                "email": "secret",
                "type": "chatgpt",
                "planType": "pro",
                "workspaceName": "secret",
            },
        }
        result = normalize(
            account,
            {
                "rateLimits": {
                    "primary": {
                        "usedPercent": 22,
                        "resetsAt": 4102444800,
                        "windowDurationMins": 300,
                    },
                    "secondary": {
                        "usedPercent": 3,
                        "resetsAt": 1,
                        "windowDurationMins": 10080,
                    },
                }
            },
            {
                "summary": {"lifetimeTokens": 0},
                "dailyUsageBuckets": [
                    {"startDate": "2026-12-01", "tokens": 100},
                    {"startDate": "secret", "tokens": 12},
                ],
            },
        )
        self.assertNotIn("secret", str(result))
        self.assertEqual(result["lifetime"], 0)
        self.assertEqual(result["method"], "ChatGPT")
        self.assertEqual(result["plan"], "Pro")
        self.assertEqual(len(result["windows"]), 1)
        self.assertEqual(result["daily"], [{"day": "2026-12-01", "tokens": 100}])

    def test_unavailable(self):
        self.assertEqual(normalize({"account": None}, {}, {}), {"state": "Signed out"})
        result = normalize({"account": {"type": "apiKey"}}, {}, {})
        self.assertIsNone(result["lifetime"])
        self.assertIsNone(result["plan"])
        self.assertEqual(result["daily"], [])

    def test_paths(self):
        from importlib.util import find_spec

        if not find_spec("PySide6"):
            self.skipTest("Desktop tests require Qt")
        from sources import folder_path
        from pathlib import Path
        import sys

        self.assertEqual(
            folder_path(str(Path.cwd() / "sessions")), str(Path.cwd() / "sessions")
        )
        with self.assertRaises(ValueError):
            folder_path(str(Path.cwd() / ".codex"))
        if sys.platform == "win32":
            self.assertIn(
                "Ubuntu",
                folder_path("//wsl.localhost/Ubuntu/home/test/.codex/sessions"),
            )
            with self.assertRaises(ValueError):
                folder_path("//example.org/share/sessions")
