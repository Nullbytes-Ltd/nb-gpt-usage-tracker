"""Manage the packaged app's login item for this user only."""

import ctypes
from pathlib import Path
import sys
from PySide6.QtCore import QFile, QFileInfo


def shortcut(path, executable, enable=None):
    if path.exists():
        target = QFileInfo(str(path)).symLinkTarget()
        if not target or Path(target) != executable:
            if enable is None:
                return False
            raise OSError(
                "A different program or version owns the Token Cat startup shortcut."
            )
        if enable is False:
            path.unlink()
    elif enable:
        if not QFile(str(executable)).link(str(path)):
            raise OSError("Windows could not create the Token Cat startup shortcut.")
    return path.exists()


def login_item(enable=None):
    if sys.platform == "win32":
        folder = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 7, None, 0, folder) != 0:
            raise OSError("Cannot locate your Windows Startup folder.")
        return shortcut(
            Path(folder.value) / "Token Cat.lnk", Path(sys.executable), enable
        )
    if sys.platform == "darwin":
        native = ctypes.CDLL(str(Path(sys._MEIPASS) / "login_item.dylib"))
        status = native.token_cat_login(-1 if enable is None else int(enable))
        if status == 2 and enable:
            raise OSError(
                "Approve Token Cat in System Settings → General → Login Items."
            )
        if status < 0 and enable is not None:
            raise OSError(
                "Install Token Cat in Applications and check System Settings → General → Login Items."
            )
        return status == 1
    raise OSError("Login items require Windows or macOS.")
