"""Requests for a project that is open in the Lumen window (codedoctor/mcp_server.py): one project's service runs in one
process only (store/lock.py), so another program asks the window, which then sends the task exactly as a message typed
in its box. A request is a file in CODEDOCTOR_HOME/inbox/<project key>/; the window looks every refresh, does it and
writes the reply beside it. Only the user's own account can write there (their home folder)."""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import time
from pathlib import Path


def home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


def folder(config: str) -> Path:
    key = hashlib.sha256(str(Path(config).resolve()).lower().encode("utf-8")).hexdigest()[:16]
    return home() / "inbox" / key


def post(config: str, request: dict, wait: float = 20.0) -> dict:
    """Hand a request to the window; its reply, or {"ok": False, "error"} when the window did not answer in time."""
    box = folder(config)
    box.mkdir(parents=True, exist_ok=True)
    rid = f"{int(time.time() * 1000)}-{secrets.token_hex(4)}"
    tmp = box / f"{rid}.tmp"
    tmp.write_text(json.dumps(request, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, box / f"{rid}.req")
    reply = box / f"{rid}.reply"
    end = time.monotonic() + wait
    while time.monotonic() < end:
        if reply.exists():
            try:
                out = json.loads(reply.read_text(encoding="utf-8"))
            except ValueError:
                time.sleep(0.1)
                continue
            reply.unlink(missing_ok=True)
            return out
        time.sleep(0.2)
    (box / f"{rid}.req").unlink(missing_ok=True)
    return {"ok": False, "error": "the Lumen window did not answer (is it busy, or showing a dialog?)"}


def take(config: str) -> list[tuple[str, dict]]:
    """The window's side: requests waiting, oldest first, each removed as it is taken."""
    box = folder(config)
    if not box.is_dir():
        return []
    out = []
    for p in sorted(box.glob("*.req")):
        try:
            req = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            req = None
        p.unlink(missing_ok=True)
        if isinstance(req, dict):
            out.append((p.stem, req))
    return out


def answer(config: str, rid: str, reply: dict) -> None:
    box = folder(config)
    tmp = box / f"{rid}.rtmp"
    tmp.write_text(json.dumps(reply, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, box / f"{rid}.reply")
