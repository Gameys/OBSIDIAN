"""Signed updates: every OBSIDIAN.exe build ships with an Ed25519-signed manifest (OBSIDIAN.exe.sig).

The app embeds only the *public* key (obsidian/update_key.py) and refuses an update unless:
  * the manifest's signature verifies against that public key,
  * the exe's size and SHA-256 fingerprint match the signed values, and
  * the signed version is newer than the running one (no downgrades to older builds).

The private key never ships: it lives in the build machine's Windows Credential Manager and is used
only by tools/sign_update.py.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

FORMAT = 1
SIG_SUFFIX = ".sig"


class SignatureError(RuntimeError):
    """User-presentable reason an update was rejected."""


def message(version: str, sha256: str, size: int) -> bytes:
    """Exactly the bytes that are signed."""
    return f"OBSIDIAN-UPDATE\n{FORMAT}\n{version}\n{sha256}\n{size}\n".encode("ascii")


def parse_version(v: str) -> tuple[int, ...]:
    try:
        parts = tuple(int(p) for p in v.strip().split("."))
    except ValueError:
        raise SignatureError(f"Invalid version “{v[:20]}” in update signature.") from None
    if not parts or len(parts) > 4:
        raise SignatureError("Invalid version in update signature.")
    return parts


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sign(data: bytes, version: str, private_key_bytes: bytes) -> dict:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    parse_version(version)
    key = Ed25519PrivateKey.from_private_bytes(private_key_bytes)
    digest = sha256_bytes(data)
    sig = key.sign(message(version, digest, len(data)))
    return {"format": FORMAT, "version": version, "sha256": digest, "size": len(data),
            "signature": base64.b64encode(sig).decode("ascii")}


def verify(data: bytes, manifest_text: str, public_key_hex: str, current_version: str) -> str:
    """Verify ``data`` (the exe bytes) against a manifest. Returns the update's version."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    if not public_key_hex:
        raise SignatureError("This build has no update key, so it can't verify updates.")
    try:
        m = json.loads(manifest_text)
        version, digest, size = str(m["version"]), str(m["sha256"]), int(m["size"])
        signature = base64.b64decode(m["signature"], validate=True)
        if int(m.get("format", 0)) != FORMAT:
            raise ValueError("format")
    except (ValueError, KeyError, TypeError):
        raise SignatureError("The update's signature file is damaged or not an OBSIDIAN signature.") from None
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex)).verify(
            signature, message(version, digest, size))
    except (InvalidSignature, ValueError):
        raise SignatureError("The update is not signed by the OBSIDIAN build key. It was not installed.") from None
    if len(data) != size or sha256_bytes(data) != digest:
        raise SignatureError("The update's fingerprint doesn't match its signature (file changed or corrupted).")
    if parse_version(version) <= parse_version(current_version):
        raise SignatureError(f"The update is version {version}, which is not newer than {current_version}.")
    return version


def sig_path(exe: Path) -> Path:
    return exe.with_name(exe.name + SIG_SUFFIX)


def write_manifest(exe: Path, manifest: dict) -> Path:
    p = sig_path(exe)
    p.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return p
