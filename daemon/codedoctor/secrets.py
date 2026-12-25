"""API keys: read from the endpoint's environment variable, or from the OS credential store.

Keys never go into the project configuration, the journal or any log. The desktop
app writes them to Windows Credential Manager (service 'codedoctor', account =
endpoint id) through `set_key`; the daemon only ever reads them.

On Linux the store is the desktop's keyring (GNOME Keyring, KWallet: the Secret Service).
A light desktop often has none; the keys are then kept in keys.json in Lumen's data folder,
readable by the user alone (mode 600), as Claude Code and Codex keep their own sign-in there.
`place()` says which of the two it is, and the window calls it by its name (desktop/here.py).
"""

from __future__ import annotations

import json
import os
import sys
import threading
from pathlib import Path

SERVICE = "codedoctor"
LINUX = sys.platform.startswith("linux")


class _KeyFile:
    """keys.json, for a Linux desktop without a keyring: {"service": {"account": "key"}}, mode 600."""

    lock = threading.Lock()

    @staticmethod
    def path() -> Path:
        return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor") / "keys.json"

    def _read(self) -> dict:
        try:
            out = json.loads(self.path().read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        return out if isinstance(out, dict) else {}

    def _write(self, keys: dict) -> None:
        path = self.path()
        path.parent.mkdir(parents=True, exist_ok=True)
        part = path.with_name(path.name + ".part")
        part.unlink(missing_ok=True)
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)  # never readable by anyone else, not even for a moment
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(keys, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)

    def get_password(self, service: str, account: str) -> str | None:
        with self.lock:
            return self._read().get(service, {}).get(account)

    def set_password(self, service: str, account: str, key: str) -> None:
        with self.lock:
            keys = self._read()
            keys.setdefault(service, {})[account] = key
            self._write(keys)

    def delete_password(self, service: str, account: str) -> None:
        with self.lock:
            keys = self._read()
            if keys.get(service, {}).pop(account, None) is not None:
                self._write(keys)


_file = _KeyFile()
_works: bool | None = None  # Linux: the desktop has a keyring that answers (asked once per run)


def _desktop_keyring() -> bool:
    """Whether the desktop has a keyring service at all. It is not opened here: one that is locked makes the desktop ask for
    its password, and that belongs to the moment a key is saved or needed, not to Lumen's start."""
    global _works
    if _works is None:
        try:
            import keyring

            _works = keyring.get_keyring().priority > 0
        except Exception:  # none installed, or no session bus
            _works = False
    return _works


def place() -> str:
    """Where a key is saved on this computer: "keyring" (Windows Credential Manager, a Linux keyring) or "file"."""
    return "file" if LINUX and not _desktop_keyring() else "keyring"


def _keyring():
    if place() == "file":
        return _file
    try:
        import keyring

        return keyring
    except Exception:  # keyring missing or no backend: env vars still work
        return None


def _saved(account: str) -> str | None:
    """The key as saved; one saved in the file before the desktop had a keyring is still found."""
    kr = _keyring()
    found = kr.get_password(SERVICE, account) if kr is not None else None
    if not found and LINUX and kr is not _file:
        found = _file.get_password(SERVICE, account)
    return found or None


def get_key(endpoint) -> str | None:
    if endpoint.api_key_env:
        value = os.environ.get(endpoint.api_key_env)
        if value:
            return value
    if getattr(endpoint, "api_key_keyring", False):
        try:
            return _saved(endpoint.id)
        except Exception:
            return None
    return None


def set_key(endpoint_id: str, key: str) -> None:
    kr = _keyring()
    if kr is None:
        raise RuntimeError("the system credential store is not available; use an environment variable instead")
    kr.set_password(SERVICE, endpoint_id, key)
    if LINUX and kr is not _file:
        _file.delete_password(SERVICE, endpoint_id)  # an older copy in the file must not come back one day


def delete_key(endpoint_id: str) -> None:
    """Remove the saved key. Nothing saved is nothing to do; a failure to remove it is raised, so the settings window
    says so instead of "saved" (Haiku check item 11: the error used to be swallowed)."""
    kr = _keyring()
    if kr is None:
        return  # no credential store: no key could have been saved in it
    if LINUX:
        _file.delete_password(SERVICE, endpoint_id)
    if kr.get_password(SERVICE, endpoint_id) is None:
        return
    kr.delete_password(SERVICE, endpoint_id)


def key_status(endpoint) -> str:
    """'not_needed' | 'env' | 'keyring' | 'missing'"""
    if not endpoint.api_key_env and not getattr(endpoint, "api_key_keyring", False):
        return "not_needed"
    if endpoint.api_key_env and os.environ.get(endpoint.api_key_env):
        return "env"
    if getattr(endpoint, "api_key_keyring", False):
        try:
            if _saved(endpoint.id):
                return "keyring"
        except Exception:
            pass
    return "missing"
