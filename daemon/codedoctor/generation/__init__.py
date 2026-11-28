"""Media generation services (videos, pictures, audio) as tools the agents call (agents/tools_generate.py).

A chat-model slot cannot use a video or speech model: these services are configured apart from the chat endpoints
(config "generation", 设置 → 生成服务) and reached through one generic adapter (adapter.py) whose request shapes come
from presets.py or the user. Every call spends the user's credit on that service, so it goes through the approval choice
(批准方式): the user is asked unless the chat is 完全放开.
"""

from __future__ import annotations

from types import SimpleNamespace

from codedoctor.generation.adapter import (GenerationCancelled, GenerationError, GenerationTimeout, Request, Result,  # noqa: F401
                                           generate, probe)

TOOL_KIND = {"generate_video": "video", "generate_image": "image", "generate_audio": "audio"}


def is_local(gen) -> bool:
    """A service on this computer (127.0.0.1, localhost, ::1): nothing leaves the computer and nothing is spent, so its
    calls need no approval and data marked local only may go to it."""
    from urllib.parse import urlparse

    host = (urlparse(gen.base_url).hostname or "").lower()
    return host in ("127.0.0.1", "localhost", "::1") or host.endswith(".localhost")


def services_of(config, kind: str) -> list:
    return [g for g in getattr(config, "generation", ()) if g.kind == kind]


def key_of(gen) -> str | None:
    """The service's key: its environment variable, else the credential store (account generation/<id>). Never logged."""
    from codedoctor import secrets

    return secrets.get_key(SimpleNamespace(id=gen.keyring_account, api_key_env=gen.api_key_env, api_key_keyring=gen.api_key_keyring))


def key_status(gen) -> str:
    from codedoctor import secrets

    return secrets.key_status(SimpleNamespace(id=gen.keyring_account, api_key_env=gen.api_key_env, api_key_keyring=gen.api_key_keyring))
