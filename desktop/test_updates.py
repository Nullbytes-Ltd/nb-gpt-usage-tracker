import hashlib
import json
from unittest.mock import patch
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from release_auth import SUFFIXES, verify
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from zipfile import ZipFile
import httpx
from update_worker import replace, snapshot
from updates import select_release, download, unpack_windows, check_architecture


class Updates(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.suffix = "windows-x64.zip"
        self.asset = dict(
            name="token-cat-v0.5.10-windows-x64.zip",
            size=3,
            state="uploaded",
            digest="sha256:" + hashlib.sha256(b"zip").hexdigest(),
        )
        self.info = dict(
            tag_name="v0.5.10", draft=False, prerelease=False, assets=[self.asset]
        )

    def test_versions(self):
        for current in ("0.5.10", "0.6.0", "1.0.1"):
            self.assertIsNone(select_release(self.info, self.suffix, current))
        for change in (
            dict(draft=True),
            dict(prerelease=True),
            dict(tag_name="v0.3.0-beta"),
        ):
            self.assertIsNone(select_release({**self.info, **change}, self.suffix))
        self.assertEqual(select_release(self.info, self.suffix, "0.5.9")[0], "v0.5.10")
        with self.assertRaises(ValueError):
            select_release(self.info, "macos-arm64.dmg")
        self.asset["digest"] = None
        with self.assertRaises(ValueError):
            select_release(self.info, self.suffix)

    def test_integrity(self):
        release = select_release(self.info, self.suffix)
        for i, reply in enumerate(
            [
                httpx.Response(200, content=b"zip"),
                httpx.Response(200, content=b"bad"),
                httpx.Response(200, content=b"zi"),
                httpx.Response(302, headers={"Location": "https://example.org/"}),
            ]
        ):
            with httpx.Client(
                transport=httpx.MockTransport(lambda req: reply)
            ) as client:
                out = self.path / str(i)
                if i == 0:
                    download(release, out, client)
                    self.assertEqual(out.read_bytes(), b"zip")
                else:
                    with self.assertRaises(ValueError):
                        download(release, out, client)

    def test_signed_manifest(self):
        release = select_release(self.info, self.suffix)
        tag, name, size, digest = release
        key = Ed25519PrivateKey.generate()
        payload = json.dumps(
            {
                "repo": "Nullbytes-Ltd/token-cat",
                "format": 1,
                "version": tag,
                "files": {
                    f"token-cat-{tag}-{s}": {"size": size, "sha256": digest}
                    for s in SUFFIXES
                },
            }
        )
        envelope = {"payload": payload, "signature": key.sign(payload.encode()).hex()}
        signed = json.dumps(envelope).encode()
        with self.assertRaises(InvalidSignature):
            verify(signed, release)
        with patch(
            "release_auth.PUBLIC_KEY", key.public_key().public_bytes_raw().hex()
        ):
            verify(signed, release)
            for other in [
                ("v9.9.9", name, size, digest),
                (tag, name, size + 1, digest),
                (tag, name, size, "0" * 64),
                (tag, "foreign", size, digest),
            ]:
                with self.assertRaises(ValueError):
                    verify(signed, other)
            envelope["payload"] += " "
            with self.assertRaises(InvalidSignature):
                verify(json.dumps(envelope), release)

    def test_architecture(self):
        binary = self.path / "Token Cat"
        for arch, header in [
            ("arm64", "cffaedfe0c000001"),
            ("x86_64", "cffaedfe07000001"),
        ]:
            binary.write_bytes(bytes.fromhex(header))
            check_architecture(binary, arch)
            with self.assertRaises(ValueError):
                check_architecture(binary, "arm64" if arch == "x86_64" else "x86_64")

    def test_archive_paths(self):
        for name in ("../escape", "C:/other", "a:stream", ".. /escape"):
            with ZipFile(self.path / "test.zip", "w") as archive:
                archive.writestr(name, "bad")
            with self.assertRaises(ValueError):
                unpack_windows(self.path / "test.zip", self.path / "new")

    def test_rollback(self):
        for failure in ("launch", "missing"):
            stage = self.path / failure
            new = stage / "new"
            new.mkdir(parents=True)
            for name in ["app", "lib"]:
                (self.path / name).write_text("old")
                if failure != "missing" or name != "lib":
                    (new / name).write_text("new")
            with self.assertRaises(RuntimeError):
                replace(
                    stage,
                    self.path,
                    ["app", "lib"],
                    lambda: (_ for _ in ()).throw(RuntimeError()),
                )
            self.assertEqual(
                [(self.path / n).read_text() for n in ["app", "lib"]], ["old", "old"]
            )

    def test_backup(self):
        with closing(sqlite3.connect(self.path / "usage.db")) as db:
            db.execute("pragma journal_mode=wal")
            db.execute("create table test(val)")
            db.execute("insert into test values (42)")
            db.commit()
            snapshot(self.path)
            with closing(
                sqlite3.connect(next((self.path / "backups").glob("*.db")))
            ) as saved:
                self.assertEqual(
                    saved.execute("select val from test").fetchone(), (42,)
                )
