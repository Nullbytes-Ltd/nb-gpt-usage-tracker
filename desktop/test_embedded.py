import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import httpx
from importlib.util import find_spec

if find_spec("PySide6") is None:
    raise unittest.SkipTest("The desktop workflow installs Qt")

from embedded import Local


class StandaloneTest(unittest.TestCase):
    @patch.dict(os.environ, {"NB_OPENAI_ADMIN_KEY": "", "NB_CODEX_SESSIONS": "unused"})
    def test_paired_report_stays_out_of_local_ledger_and_demo(self):
        from sharing import Exchange

        with (
            tempfile.TemporaryDirectory() as folder,
            httpx.Client(trust_env=False) as client,
        ):
            team = dict(folder=folder, code="dc" * 32)
            mac = Exchange(dict(team, device="a" * 32, name="Mac"))
            mac.exchange(
                [
                    dict(
                        source="Codex local",
                        chat="private",
                        id="private-record",
                        at="2026-01-03T02:11:00Z",
                        quality="measured",
                        input=3,
                        output=5,
                        estimate=None,
                    )
                ]
            )
            pc = Local(
                Path(folder) / "pc",
                False,
                {"sharing": dict(team, device="b" * 32, name="PC")},
            )
            try:
                url = pc.base + "/api/dashboard"
                auth = {"Authorization": "Bearer " + pc.key}
                client.get(url, headers=auth).raise_for_status()
                pc.sharing.worker.join(5)
                res = client.get(url, headers=auth).json()
                self.assertEqual(res["events"], [])
                self.assertEqual(
                    res["reports"]["peers"][0]["rows"][0][3:], [3, 5, None]
                )
                self.assertNotIn(team["code"], str(res))
                self.assertNotIn("private-record", str(res))
                self.assertIsNone(
                    client.get(url + "?demo_mode=true", headers=auth).json()["reports"]
                )
            finally:
                pc.close()

    @patch.dict(os.environ, {"NB_OPENAI_ADMIN_KEY": "", "NB_CODEX_SESSIONS": "unused"})
    def test_isolation_and_restart(self):
        with (
            tempfile.TemporaryDirectory() as folder,
            httpx.Client(trust_env=False) as client,
        ):
            path = Path(folder)
            local = Local(path, False)
            auth = {"Authorization": "Bearer " + local.key}
            try:
                with self.assertRaises(RuntimeError):
                    Local(path, False)
                url = local.base + "/api/dashboard"
                self.assertEqual(client.get(url).status_code, 401)
                self.assertEqual(
                    client.get(url, headers=auth).json()["collectors"]["Codex"], "Off"
                )
                self.assertEqual(
                    client.get(url, headers=auth).json()["scope"], "device"
                )
                ticket = local.launch_url(True).split("=")[1]
                self.assertNotIn(local.key, ticket)
                session = local.base + "/api/desktop/session"
                headers = {"X-Desktop-Ticket": ticket}
                self.assertEqual(
                    client.post(
                        session, headers={**headers, "Origin": "https://example.com"}
                    ).status_code,
                    403,
                )
                self.assertEqual(
                    client.post(session, headers=headers).json(),
                    {"key": local.key, "demo": True},
                )
                self.assertEqual(client.post(session, headers=headers).status_code, 401)
                client.put(
                    local.base + "/api/budgets",
                    headers=auth,
                    json={"agent": "Standalone", "period": "daily", "tokens": 100},
                ).raise_for_status()
            finally:
                local.close()
            with self.assertRaises(httpx.TransportError):
                client.get(url)
            local = Local(path, False)
            try:
                url = local.base + "/api/dashboard"
                self.assertEqual(client.get(url, headers=auth).status_code, 401)
                res = client.get(
                    url, headers={"Authorization": "Bearer " + local.key}
                ).json()
                self.assertEqual(res["budgets"][0]["agent"], "Standalone")
                self.assertEqual(res["events"], [])
            finally:
                local.close()
