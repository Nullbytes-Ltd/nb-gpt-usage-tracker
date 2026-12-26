from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

from importlib.util import find_spec

if find_spec("PySide6") is None:
    raise unittest.SkipTest("The desktop workflow installs Qt")

from login_item import login_item, shortcut


class LoginItemTests(unittest.TestCase):
    @unittest.skipUnless(sys.platform == "win32", "Windows shell link")
    def test_windows_shortcut(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "Token Cat.lnk"
            exe = Path(sys.executable)
            self.assertFalse(shortcut(link, exe))
            self.assertTrue(shortcut(link, exe, True))
            self.assertTrue(shortcut(link, exe, True))
            with self.assertRaises(OSError):
                shortcut(link, Path(folder) / "other.exe", False)
            self.assertTrue(shortcut(link, exe))
            self.assertFalse(shortcut(link, exe, False))
            self.assertFalse(link.exists())

    def test_mac_login_requests(self):
        api = Mock()
        api.token_cat_login.side_effect = [0, 1, 0, 2, -1]
        with (
            patch.object(sys, "platform", "darwin"),
            patch.object(sys, "_MEIPASS", "/tmp", create=True),
            patch("login_item.ctypes.CDLL", return_value=api),
        ):
            self.assertFalse(login_item())
            self.assertTrue(login_item(True))
            self.assertFalse(login_item(False))
            with self.assertRaisesRegex(OSError, "Approve"):
                login_item(True)
            with self.assertRaises(OSError):
                login_item(True)
            self.assertEqual(
                [call.args[0] for call in api.token_cat_login.call_args_list],
                [-1, 1, 0, 1, 1],
            )
