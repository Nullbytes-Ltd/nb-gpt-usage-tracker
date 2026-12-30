"""Verified local snapshots and portable Token Cat ledger backups.

Only usage.db is copied. Pairing keys, source preferences and account credentials
live outside that file. Never extract paths or run SQL supplied by a backup.
"""

import json
import os
import sqlite3
import tempfile
import threading
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

MAGIC = b"TCBACKUP\x01"
MAX_BYTES = 512 * 1024 * 1024
LOCK = threading.RLock()


def inspect(path):
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        if db.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
            raise ValueError("Invalid SQLite file")
        tables = {
            name
            for kind, name in db.execute(
                "SELECT type,name FROM sqlite_master WHERE type!='index'"
            )
        }
        if (
            not {"records", "record_revisions"}
            <= tables
            <= {"records", "record_revisions", "detail_archive"}
        ):
            raise ValueError("Not a compatible Token Cat ledger")
        if db.execute(
            "SELECT count(*) FROM sqlite_master WHERE type IN ('trigger','view')"
        ).fetchone()[0]:
            raise ValueError("Unsupported schema")
        for table in sorted(tables):
            fields = [
                (row[1], row[5]) for row in db.execute(f"PRAGMA table_xinfo({table})")
            ]
            column = "revision" if table == "record_revisions" else "payload"
            if fields != [("kind", 1), ("identity", 2), (column, 0)]:
                raise ValueError("Incompatible table structure")
            if (
                column == "payload"
                and db.execute(
                    f"SELECT 1 FROM {table} WHERE payload IS NULL OR NOT json_valid(payload) "
                    "OR json_type(payload) != 'object' OR NOT json_valid(identity) LIMIT 1"
                ).fetchone()
            ):
                raise ValueError("Invalid usage records")
        if db.execute(
            "SELECT 1 FROM record_revisions WHERE typeof(revision) != 'integer' "
            "OR revision < 0 LIMIT 1"
        ).fetchone():
            raise ValueError("Invalid revision index")
        counts = dict(db.execute("SELECT kind,count(*) FROM records GROUP BY kind"))
        if "detail_archive" in tables:
            counts["archived"] = db.execute(
                "SELECT count(*) FROM detail_archive"
            ).fetchone()[0]
        return counts


def copy_db(src, dst):
    with (
        closing(
            sqlite3.connect(src.resolve().as_uri() + "?mode=ro", uri=True)
        ) as source,
        closing(sqlite3.connect(dst)) as out,
    ):
        source.backup(out, pages=256)
        out.execute("PRAGMA journal_mode=DELETE")
    return inspect(dst)


def snapshot(root, prefix="manual"):
    with LOCK:
        folder = root / "backups"
        folder.mkdir(exist_ok=True, mode=0o700)
        name = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
        dest = folder / f"{prefix}-{name}-{uuid.uuid4().hex[:8]}.db"
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            path = Path(temp) / "usage.db"
            copy_db(root / "usage.db", path)
            os.replace(path, dest)
        return dest


def daily(root, keep, now=None):
    if not 1 <= keep <= 90:
        return
    with LOCK:
        folder = root / "backups"
        day = (now or datetime.now(UTC)).strftime("%Y%m%d")
        if any(folder.glob(f"daily-{day}-*.db")):
            return
        saved = snapshot(root, "daily")
        files = sorted(
            (
                p
                for p in folder.glob("daily-????????-??????-????????.db")
                if p != saved and p.is_file() and not p.is_symlink()
            ),
            reverse=True,
        )
        for old in files[keep - 1 :]:
            old.unlink()
        return saved


def cipher(password, salt):
    if len(password) < 12:
        raise ValueError("Use at least twelve characters")
    key = Scrypt(salt=salt, length=32, n=2**15, r=8, p=3).derive(
        password.encode("utf-8")
    )
    return AESGCM(key)


def export(root, dest, password):
    if dest.suffix.lower() != ".tcat" or dest.exists():
        raise ValueError("Choose a new .tcat file")
    with LOCK, tempfile.TemporaryDirectory(dir=root) as temp:
        path = Path(temp) / "usage.db"
        counts = copy_db(root / "usage.db", path)
        if path.stat().st_size > MAX_BYTES:
            raise ValueError("Ledger exceeds the portable size limit")
        salt, nonce = os.urandom(16), os.urandom(12)
        blob = (
            MAGIC
            + salt
            + nonce
            + cipher(password, salt).encrypt(nonce, path.read_bytes(), MAGIC)
        )
        with dest.open("xb") as f:
            f.write(blob)
            f.flush()
            os.fsync(f.fileno())
        return counts


def prepare(src, staged, password=None):
    if staged.exists() or src.is_symlink():
        raise ValueError("Invalid source or destination")
    if password is None:
        return copy_db(src, staged)
    if src.stat().st_size > MAX_BYTES + 64:
        raise ValueError("Backup too large")
    data = src.read_bytes()
    if not data.startswith(MAGIC):
        raise ValueError("Not a Token Cat backup")
    data = data[len(MAGIC) :]
    plain = cipher(password, data[:16]).decrypt(data[16:28], data[28:], MAGIC)
    with staged.open("xb") as f:
        f.write(plain)
        f.flush()
        os.fsync(f.fileno())
    return inspect(staged)


def archive(root, days):
    """Called under the desktop lock with collection stopped. No usage events move."""
    if days not in (0, 30, 90, 365):
        raise ValueError("Invalid history window")
    with LOCK:
        snapshot(root, "before-archive")
        cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat()
        with closing(sqlite3.connect(root / "usage.db")) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS detail_archive(kind TEXT,identity TEXT,payload JSON, PRIMARY KEY(kind,identity))"
            )
            if days:
                condition = """(kind='activity' AND json_extract(payload,'$.at') < ?)
                     OR (kind='history' AND json_extract(payload,'$.observed') < ?)"""
                db.execute(
                    "INSERT OR REPLACE INTO detail_archive SELECT * FROM records WHERE "
                    + condition,
                    (cutoff, cutoff),
                )
                db.execute("DELETE FROM records WHERE " + condition, (cutoff, cutoff))
            else:
                db.execute("INSERT OR IGNORE INTO records SELECT * FROM detail_archive")
                db.execute("DELETE FROM detail_archive")
            return db.execute("SELECT count(*) FROM detail_archive").fetchone()[0]


def install(root, staged):
    """Replace a stopped ledger only after checking both the candidate and fallback."""
    with LOCK:
        inspect(staged)
        # Validate the active data contract before replacing a working ledger.
        from tracker.domain import Budget, Charge, Event, Limit
        from tracker.insights import Rules

        models = {
            "budget": Budget,
            "sample": Budget,
            "charge": Charge,
            "history": Limit,
            "limit": Limit,
            "watch": Rules,
        }
        with closing(
            sqlite3.connect(staged.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            for kind, raw in db.execute("SELECT kind, payload FROM records"):
                if kind in models:
                    models[kind].model_validate_json(raw)
                elif kind == "event":
                    row = json.loads(raw)
                    estimate = row.pop("estimate", None)
                    if estimate is not None and (
                        type(estimate) is not int or estimate < 0
                    ):
                        raise ValueError("Invalid estimate")
                    row.pop("version", None)
                    Event.model_validate(row)
        live = root / "usage.db"
        if any(
            Path(str(live) + suffix).exists() for suffix in ("-wal", "-shm", "-journal")
        ):
            raise ValueError("The ledger is still open")
        safety = snapshot(root, "before-restore")
        os.replace(staged, live)
        return safety


def policy(root):
    try:
        n = json.loads((root / "backup-policy.json").read_text("utf-8"))["keep"]
        return n if type(n) is int and 0 <= n <= 90 else 0
    except (OSError, ValueError, TypeError, KeyError):
        return 0
