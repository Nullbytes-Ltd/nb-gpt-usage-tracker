"""Offline release signing on the Windows publisher account. No private key export."""

import argparse
import ctypes
from ctypes import wintypes
from pathlib import Path
import hashlib
import json
import os
import re
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def dpapi(raw, protect):
    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    buf = ctypes.create_string_buffer(raw)
    source = Blob(len(raw), ctypes.addressof(buf))
    dest = Blob()
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.memset(dest.data, 0, dest.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--tag")
    parser.add_argument("--folder", type=Path)
    args = parser.parse_args()
    file = (
        Path(os.environ["LOCALAPPDATA"])
        / "Nullbytes"
        / "Token Cat Signing"
        / "release-v1.dpapi"
    )
    if args.init:
        file.parent.mkdir(parents=True, exist_ok=True)
        sealed = dpapi(Ed25519PrivateKey.generate().private_bytes_raw(), True)
        with file.open("xb") as out:
            out.write(sealed)
    key = Ed25519PrivateKey.from_private_bytes(dpapi(file.read_bytes(), False))
    public = key.public_key().public_bytes_raw().hex()
    if args.init:
        print(public)
        return
    from release_auth import PUBLIC_KEY, SUFFIXES, verify

    if (
        public != PUBLIC_KEY
        or not re.fullmatch(r"v\d+\.\d+\.\d+", args.tag or "")
        or not args.folder
    ):
        raise ValueError("Check signing key, tag and folder")
    sizes = {}
    for suffix in SUFFIXES:
        path = args.folder / f"token-cat-{args.tag}-{suffix}"
        sizes[path.name] = {
            "size": path.stat().st_size,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    payload = {
        "repo": "Nullbytes-Ltd/token-cat",
        "version": args.tag,
        "format": 1,
        "files": sizes,
    }
    raw = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    doc = json.dumps(
        {"payload": raw.decode(), "signature": key.sign(raw).hex()}
    ).encode()
    for name, file_info in sizes.items():
        verify(doc, (args.tag, name, file_info["size"], file_info["sha256"]))
    (args.folder / "token-cat-update.json").write_bytes(doc)
    print("Signed and verified all three packages")


if __name__ == "__main__":
    main()
