"""Stable GitHub releases for the standalone Token Cat packages."""

import hashlib
import ntpath
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from zipfile import ZipFile

import httpx
from release_auth import verify

VERSION = "0.5.1"
REPO = "Nullbytes-Ltd/token-cat"
LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
DOWNLOAD = f"https://github.com/{REPO}/releases/download"
LIMIT = 256 * 1024 * 1024


def target():
    if sys.platform == "win32":
        return "windows-x64.zip"
    arch = platform.machine()
    if sys.platform == "darwin" and arch in ("arm64", "x86_64"):
        return f"macos-{arch}.dmg"
    raise ValueError("Unsupported platform")


def select_release(info, suffix, current=VERSION):
    tag = info["tag_name"]
    if (
        info["draft"]
        or info["prerelease"]
        or not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag)
    ):
        return None
    if tuple(map(int, tag[1:].split("."))) <= tuple(map(int, current.split("."))):
        return None
    name = f"token-cat-{tag}-{suffix}"
    matches = [a for a in info["assets"] if a["name"] == name]
    if len(matches) != 1:
        raise ValueError("No matching release file")
    asset = matches[0]
    digest = asset.get("digest") or ""
    if (
        asset["state"] != "uploaded"
        or not 0 < asset["size"] <= LIMIT
        or not re.fullmatch("sha256:[a-f0-9]{64}", digest)
    ):
        raise ValueError("Unverified release")
    return tag, name, asset["size"], digest[7:]


def check():
    with httpx.Client(trust_env=False, timeout=15) as client:
        release = select_release(client.get(LATEST).raise_for_status().json(), target())
        if release:
            authenticate(client, release)
        return release


def fetch(client, tag, name, maximum):
    url = f"{DOWNLOAD}/{tag}/{name}"
    for _ in range(4):
        with client.stream("GET", url) as response:
            if response.is_redirect:
                new = httpx.URL(response.headers["location"])
                if new.scheme != "https" or new.host not in (
                    "release-assets.githubusercontent.com",
                    "objects.githubusercontent.com",
                ):
                    raise ValueError("Unexpected download location")
                url = new
                continue
            response.raise_for_status()
            total = 0
            for chunk in response.iter_bytes(65536):
                total += len(chunk)
                if total > maximum:
                    raise ValueError("Unexpected package size")
                yield chunk
            return
    raise ValueError("Too many redirects")


def authenticate(client, release):
    doc = b"".join(fetch(client, release[0], "token-cat-update.json", 16384))
    verify(doc, release)


def download(release, path, client):
    tag, name, size, expected = release
    digest = hashlib.sha256()
    with path.open("xb") as output:
        for chunk in fetch(client, tag, name, size):
            digest.update(chunk)
            output.write(chunk)
    if path.stat().st_size != size or digest.hexdigest() != expected:
        raise ValueError("Release verification failed")


def unpack_windows(package, dest):
    with ZipFile(package) as archive:
        if sum(i.file_size for i in archive.infolist()) > 6 * LIMIT:
            raise ValueError("Package too large")
        for entry in archive.infolist():
            name = PureWindowsPath(entry.filename)
            if (
                name.anchor
                or ".." in name.parts
                or ":" in entry.filename
                or any(
                    p.endswith((" ", ".")) or ntpath.isreserved(p) for p in name.parts
                )
                or stat.S_ISLNK(entry.external_attr >> 16)
            ):
                raise ValueError("Unsafe package path")
        archive.extractall(dest)
    return dest / "Token Cat.exe"


def check_architecture(exe, arch):
    # Release DMGs contain thin, 64-bit little-endian Mach-O binaries.
    # Check the header without requiring Xcode command line tools.
    cpu = {"arm64": 0x0100000C, "x86_64": 0x01000007}[arch]
    with exe.open("rb") as stream:
        if stream.read(8) != bytes.fromhex("cffaedfe") + cpu.to_bytes(4, "little"):
            raise ValueError("Wrong Mac architecture")


def unpack_mac(package, dest, arch, version):
    import plistlib

    app = dest / "Token Cat.app"
    with tempfile.TemporaryDirectory() as mount:
        subprocess.run(
            [
                "/usr/bin/hdiutil",
                "attach",
                "-readonly",
                "-nobrowse",
                "-mountpoint",
                mount,
                str(package),
            ],
            check=True,
            timeout=90,
        )
        try:
            source = Path(mount) / app.name
            if source.is_symlink():
                raise ValueError("Invalid bundle")
            subprocess.run(
                ["/usr/bin/ditto", str(source), str(app)], check=True, timeout=90
            )
        finally:
            subprocess.run(
                ["/usr/bin/hdiutil", "detach", mount], check=True, timeout=60
            )
    info = plistlib.loads((app / "Contents/Info.plist").read_bytes())
    if (
        info["CFBundleIdentifier"] != "ltd.nullbytes.nb-gpt"
        or info["CFBundleShortVersionString"] != version
    ):
        raise ValueError("Wrong app")
    exe = app / "Contents/MacOS/Token Cat"
    check_architecture(exe, arch)
    subprocess.run(
        ["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app)], check=True
    )
    return exe


def prepare(release, data):
    mac = sys.platform == "darwin"
    exe = Path(sys.executable).resolve()
    folder = exe.parents[3] if mac else exe.parent
    if mac and exe.parents[2].name != "Token Cat.app":
        raise RuntimeError("Unexpected installation")
    for managed in ["Token Cat.app"] if mac else ["_internal"]:
        if data.resolve().is_relative_to((folder / managed).resolve()):
            raise RuntimeError("Data directory overlaps app")
    stage = Path(tempfile.mkdtemp(prefix=".token-cat-update-", dir=folder))
    try:
        data.mkdir(parents=True, mode=0o700, exist_ok=True)
        with (
            tempfile.TemporaryDirectory() as tmp,
            httpx.Client(timeout=45, trust_env=False) as client,
        ):
            package = Path(tmp) / release[1]
            authenticate(client, release)
            download(release, package, client)
            new = stage / "new"
            new.mkdir()
            binary = (
                unpack_mac(package, new, platform.machine(), release[0][1:])
                if mac
                else unpack_windows(package, new)
            )
        env = dict(
            os.environ, PYINSTALLER_RESET_ENVIRONMENT="1", QT_QPA_PLATFORM="offscreen"
        )
        subprocess.run(
            [str(binary), "--smoke", release[0]],
            env=env,
            cwd=new,
            check=True,
            timeout=75,
        )
        helper_name = "token-cat-update" if mac else "token-cat-update.exe"
        helper = data / helper_name
        source = Path(sys._MEIPASS) / helper_name
        if helper.is_symlink() or source.resolve() == helper.resolve():
            raise ValueError("Invalid update helper location")
        temp = helper.with_suffix(".tmp-" + stage.name)
        shutil.copy2(source, temp)
        temp.replace(helper)
        proc = subprocess.Popen(
            [str(helper), str(stage), str(data), str(os.getpid())],
            cwd=data,
            env=dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1"),
        )
        for _ in range(250):
            if (stage / "ready").exists():
                return stage
            if proc.poll() is not None:
                break
            time.sleep(0.1)
        raise RuntimeError("Update helper unavailable")
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
