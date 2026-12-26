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
