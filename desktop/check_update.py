"""Exercise the packaged installer on disposable files, with no user settings."""

from pathlib import Path
import platform
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing
from updates import VERSION, unpack_windows, unpack_mac


def check(root, dist):
    data = root / "profile"
    data.mkdir()
    with closing(sqlite3.connect(data / "usage.db")) as db:
        db.execute("create table sentinel(value)")
        db.execute("insert into sentinel values (42)")
        db.commit()
    folder = root / "App folder"
    stage = folder / ".token-cat-update-test"
    new = stage / "new"
    new.mkdir(parents=True)
    if sys.platform == "darwin":
        binary = unpack_mac(next(dist.glob("*.dmg")), new, platform.machine(), VERSION)
        helper = binary.parents[1] / "Frameworks/token-cat-update"
    else:
        package = shutil.make_archive(str(root / "package"), "zip", dist / "token-cat")
        binary = unpack_windows(package, new)
        helper = new / "_internal/token-cat-update.exe"
    old = folder / binary.relative_to(new)
    old.parent.mkdir(parents=True, exist_ok=True)
    old.write_bytes(b"old")
    shutil.copy2(helper, data / helper.name)
    prior = subprocess.Popen([sys.executable, "-c", "pass"])
    prior.wait()
    worker = subprocess.Popen(
        [str(data / helper.name), str(stage), str(data), str(prior.pid), "--verify"],
        cwd=data,
    )
    for _ in range(300):
        if (stage / "ready").exists() or worker.poll() is not None:
            break
        time.sleep(0.1)
    assert (stage / "ready").exists()
    (stage / "go").touch()
    assert worker.wait(timeout=120) == 0
    assert old.stat().st_size > 10000 and not stage.exists()
    for path in (data / "usage.db", next((data / "backups").glob("*.db"))):
        with closing(sqlite3.connect(path)) as db:
            assert db.execute("select * from sentinel").fetchone() == (42,)
    print("Verified packaged replacement, app startup and database backup")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp), Path("dist").resolve())
