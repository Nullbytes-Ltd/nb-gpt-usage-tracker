"""Isolated update process. Never replaces the ledger or the installation directory."""

from contextlib import closing
from pathlib import Path
import os
import sqlite3
import subprocess
import sys
import time
import uuid


def snapshot(data):
    db = data / "usage.db"
    if not db.exists():
        return
    backups = data / "backups"
    backups.mkdir(mode=0o700, exist_ok=True)
    name = time.strftime("before-update-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:8]
    dest = backups / (name + ".db")
    with (
        closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as src,
        closing(sqlite3.connect(dest)) as out,
    ):
        src.backup(out)
        if out.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise RuntimeError("Backup integrity check failed")


def replace(stage, folder, files, launch):
    old = stage / "previous"
    old.mkdir()
    moved, installed = [], []
    try:
        for name in files:
            incoming = stage / "new" / name
            current = folder / name
            if current.is_symlink() or incoming.is_symlink() or not incoming.exists():
                raise RuntimeError("Unexpected installation layout")
            if current.exists():
                current.rename(old / name)
                moved.append(name)
            incoming.rename(current)
            installed.append(name)
        launch()
    except Exception:
        for name in reversed(installed):
            (folder / name).rename(stage / "new" / name)
        for name in reversed(moved):
            (old / name).rename(folder / name)
        raise


def main(stage, data, parent):
    mac = sys.platform == "darwin"
    folder = stage.parent
    # ZIP users can have unrelated documents beside the executable.
    files = ["Token Cat.app"] if mac else ["_internal", "Token Cat.exe"]
    binary = folder / (
        "Token Cat.app/Contents/MacOS/Token Cat" if mac else "Token Cat.exe"
    )
    if not stage.name.startswith(".token-cat-update-") or not binary.is_file():
        raise ValueError("Invalid update folder")
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    (stage / "ready").touch()
    for _ in range(600):
        if (stage / "go").exists():
            break
        time.sleep(0.1)
    else:
        return
    if mac:
        for _ in range(300):
            try:
                os.kill(parent, 0)
            except ProcessLookupError:
                break
            time.sleep(0.1)
        else:
            return
    else:
        import ctypes

        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = ctypes.c_void_p
        handle = kernel.OpenProcess(0x100000, False, parent)
        if handle and kernel.WaitForSingleObject(ctypes.c_void_p(handle), 30000) != 0:
            return

    def launch():
        if "--verify" in sys.argv:
            subprocess.run(
                [str(binary), "--smoke"], cwd=folder, env=env, check=True, timeout=75
            )
            return
        proc = subprocess.Popen([str(binary)], cwd=folder, env=env)
        for _ in range(300):
            if (stage / "started").exists():
                return
            if proc.poll() is not None:
                raise RuntimeError("New app exited")
            time.sleep(0.1)
        proc.terminate()
        proc.wait(timeout=10)
        raise RuntimeError("New app did not start")

    env["TOKEN_CAT_UPDATE_RESULT"] = str(stage)
    try:
        snapshot(data)
        replace(stage, folder, files, launch)
    except Exception:
        if "--verify" in sys.argv:
            raise
        env.pop("TOKEN_CAT_UPDATE_RESULT", None)
        env["TOKEN_CAT_UPDATE_FAILED"] = "1"
        subprocess.Popen([str(binary)], cwd=folder, env=env)
        return
    import shutil

    shutil.rmtree(stage / "previous", ignore_errors=True)
    shutil.rmtree(stage / "new", ignore_errors=True)
    # The helper is outside the stage so Windows can remove the directory.
    for name in ("ready", "go", "started"):
        (stage / name).unlink(missing_ok=True)
    stage.rmdir()


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]))
