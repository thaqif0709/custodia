"""Signed updates. Every update file is published with a small signature file next to it
(Custodia.exe.sig, Custodia-macOS.zip.sig). The builds sign with a private key kept as a
GitHub Actions secret (UPDATE_SIGNING_KEY); the app checks the signature with the public key
below before it installs anything. So an update file swapped on GitHub (a stolen token, a
tampered release) is refused, and so is a signed file passed off as another one: the
signature covers the file's name, its SHA-256 fingerprint and its version.

PUBLIC_KEY None means signing hasn't been set up yet: updates are then checked as before
(HTTPS from this repository's releases only). Once it is set, an update without a valid
signature is never installed.
"""
import base64
import hashlib
import json
from typing import Optional

PUBLIC_KEY: Optional[str] = None   # base64 of the 32-byte Ed25519 public key
FORMAT = "custodia-update/1"


class SignatureError(OSError):
    pass


def message(name: str, sha256: str, version: str) -> bytes:
    return f"{FORMAT}\n{name}\n{sha256}\n{version}\n".encode()


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def sign(private_b64: str, name: str, sha256: str, version: str) -> dict:
    """The signature file's contents for one update file."""
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_b64.strip()))
    sig = key.sign(message(name, sha256, version))
    return {"format": FORMAT, "name": name, "sha256": sha256, "version": version,
            "signature": base64.b64encode(sig).decode()}


def public_of(private_b64: str) -> str:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    key = Ed25519PrivateKey.from_private_bytes(base64.b64decode(private_b64.strip()))
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode()


def verify(sig_json: bytes, name: str, version: str,
           public_b64: Optional[str] = None) -> str:
    """Check a signature file for the update `name` at `version`. Returns the SHA-256
    fingerprint the downloaded file must have. Raises SignatureError."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key_b64 = public_b64 or PUBLIC_KEY
    if not key_b64:
        raise SignatureError("no public key to check the update with")
    try:
        d = json.loads(sig_json)
        sig = base64.b64decode(d["signature"])
        sha = str(d["sha256"]).lower()
        claimed_name, claimed_version = str(d["name"]), str(d["version"])
    except (ValueError, KeyError, TypeError) as ex:
        raise SignatureError(f"the update's signature file is unreadable ({ex})") from ex
    if d.get("format") != FORMAT:
        raise SignatureError("the update's signature is in an unknown format")
    if claimed_name != name or claimed_version != version:
        raise SignatureError(f"the signature is for {claimed_name} {claimed_version}, "
                             f"not {name} {version}")
    if len(sha) != 64 or any(c not in "0123456789abcdef" for c in sha):
        raise SignatureError("the update's signature has a bad fingerprint")
    try:
        Ed25519PublicKey.from_public_bytes(base64.b64decode(key_b64)).verify(
            sig, message(name, sha, version))
    except (InvalidSignature, ValueError) as ex:
        raise SignatureError("the update's signature is not valid") from ex
    return sha


def self_test() -> str:
    """Sign and check with a throwaway key: proves the packaged app carries everything the
    check needs (the builds run this inside the built app via --check-updates)."""
    import base64 as b64
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import (Encoding, NoEncryption,
                                                              PrivateFormat)
    raw = Ed25519PrivateKey.generate().private_bytes(Encoding.Raw, PrivateFormat.Raw,
                                                     NoEncryption())
    priv = b64.b64encode(raw).decode()
    d = sign(priv, "test.bin", "0" * 64, "1")
    verify(json.dumps(d).encode(), "test.bin", "1", public_of(priv))
    d["sha256"] = "1" * 64
    try:
        verify(json.dumps(d).encode(), "test.bin", "1", public_of(priv))
    except SignatureError:
        return "signature check ok" + ("" if PUBLIC_KEY else " (signing not set up yet)")
    raise SignatureError("a tampered signature was accepted")
