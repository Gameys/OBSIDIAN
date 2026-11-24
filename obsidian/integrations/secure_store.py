"""Secret storage backed by Windows Credential Manager (via ``keyring``).

Windows limits a single credential blob to 2560 bytes (stored as UTF-16), so large values are
split across numbered entries. Secrets never touch the SQLite database or log files.
"""
from __future__ import annotations

import json
import logging
from typing import Any

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

log = logging.getLogger(__name__)

SERVICE = "OBSIDIAN"
_CHUNK = 1000  # characters per entry; 2000 bytes in UTF-16, safely below the 2560 byte cap
_MAX_CHUNKS = 32


class SecureStoreError(RuntimeError):
    pass


class SecureStore:
    def __init__(self, service: str = SERVICE) -> None:
        self.service = service

    def _key(self, name: str, index: int) -> str:
        return f"{name}" if index == 0 else f"{name}#{index}"

    def set(self, name: str, value: str) -> None:
        self.delete(name)
        chunks = [value[i:i + _CHUNK] for i in range(0, len(value), _CHUNK)] or [""]
        if len(chunks) > _MAX_CHUNKS:
            raise SecureStoreError("Secret is too large to store.")
        header = json.dumps({"n": len(chunks)})
        try:
            keyring.set_password(self.service, f"{name}@meta", header)
            for i, chunk in enumerate(chunks):
                keyring.set_password(self.service, self._key(name, i), chunk)
        except KeyringError as exc:
            raise SecureStoreError(f"Could not save to Windows Credential Manager: {exc}") from exc

    def get(self, name: str) -> str | None:
        try:
            header = keyring.get_password(self.service, f"{name}@meta")
            if header is None:
                return None
            count = int(json.loads(header)["n"])
            parts = []
            for i in range(count):
                part = keyring.get_password(self.service, self._key(name, i))
                if part is None:
                    log.warning("Secure store entry %s is incomplete", name)
                    return None
                parts.append(part)
            return "".join(parts)
        except (KeyringError, ValueError, KeyError) as exc:
            log.warning("Secure store read failed for %s: %s", name, type(exc).__name__)
            return None

    def delete(self, name: str) -> None:
        try:
            header = keyring.get_password(self.service, f"{name}@meta")
        except KeyringError:
            header = None
        count = _MAX_CHUNKS
        if header:
            try:
                count = int(json.loads(header)["n"])
            except (ValueError, KeyError):
                pass
        for key in [f"{name}@meta"] + [self._key(name, i) for i in range(count)]:
            try:
                keyring.delete_password(self.service, key)
            except (PasswordDeleteError, KeyringError):
                pass

    # JSON convenience -----------------------------------------------------
    def set_json(self, name: str, value: Any) -> None:
        self.set(name, json.dumps(value, separators=(",", ":")))

    def get_json(self, name: str) -> Any:
        raw = self.get(name)
        if raw is None:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None
