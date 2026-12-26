"""Pinned release verification. Only the publisher's public key ships here."""

import json
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

PUBLIC_KEY = "6f28b3a5a99599e6cb441598e2cd4630e2eab2dd8dd53a30750f42a4fef6a217"
SUFFIXES = ("windows-x64.zip", "macos-arm64.dmg", "macos-x86_64.dmg")


def verify(doc, release):
    tag, name, size, digest = release
    envelope = json.loads(doc)
    raw = envelope["payload"].encode()
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY)).verify(
        bytes.fromhex(envelope["signature"]), raw
    )
    body = json.loads(raw)
    if (
        body.get("repo") != "Nullbytes-Ltd/token-cat"
        or body.get("version") != tag
        or body.get("format") != 1
        or set(body["files"]) != {f"token-cat-{tag}-{s}" for s in SUFFIXES}
        or body["files"].get(name) != {"sha256": digest, "size": size}
    ):
        raise ValueError("Signed release does not match the requested package")
