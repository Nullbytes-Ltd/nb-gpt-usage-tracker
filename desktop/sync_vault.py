"""Per-installation OS protected key. Never reuse the update publisher's key."""

import ctypes
import os
import sys
import uuid
from pathlib import Path
from cryptography.fernet import Fernet


def _windows(data, protect):
    class Blob(ctypes.Structure):
        _fields_ = [("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]

    crypt = ctypes.WinDLL("crypt32", use_last_error=True)
    fn = crypt.CryptProtectData if protect else crypt.CryptUnprotectData
    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    dest = Blob()
    if not fn(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(dest)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.memset(dest.data, 0, dest.size)
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def _keychain(account, new=None):
    security = ctypes.CDLL("/System/Library/Frameworks/Security.framework/Security")
    service = b"ltd.nullbytes.token-cat.sync"
    args = (None, len(service), service, len(account), account)
    if new:
        if security.SecKeychainAddGenericPassword(*args, len(new), new, None):
            raise OSError("Keychain write failed")
        return new
    size = ctypes.c_uint32()
    buf = ctypes.c_void_p()
    if security.SecKeychainFindGenericPassword(
        *args, ctypes.byref(size), ctypes.byref(buf), None
    ):
        raise OSError("Keychain read failed")
    try:
        return ctypes.string_at(buf, size.value)
    finally:
        security.SecKeychainItemFreeContent(None, buf)


def open_vault(folder):
    file = Path(folder) / "sync.vault"
    if file.exists():
        blob = file.read_bytes()
        if sys.platform == "win32":
            return Fernet(_windows(blob, False))
        if sys.platform == "darwin":
            return Fernet(_keychain(blob))
        raise OSError("Unsupported credential store")
    key = Fernet.generate_key()
    if sys.platform == "win32":
        blob = _windows(key, True)
    elif sys.platform == "darwin":
        blob = uuid.uuid4().hex.encode()
        _keychain(blob, key)
    else:
        raise OSError("Token Cat Sync needs Windows DPAPI or macOS Keychain")
    with file.open("xb") as f:
        f.write(blob)
        f.flush()
        os.fsync(f.fileno())
    return Fernet(key)
