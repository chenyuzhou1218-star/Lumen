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


# --- the user's choice of generation model for one message (the model menu's 生成模型; body["gen"]) -----------------------------

NONE = "none"  # the user chose 不用 for this kind: nothing of that kind is made in this message
MAX_LISTED = 60


def pick_text(service_id: str, model: str) -> str:
    """"service-id/model": a service id never holds a "/", so the first one splits it (a model may: author/model)."""
    return f"{service_id}/{model}"


def split_pick(text) -> tuple[str, str] | None:
    sid, sep, model = str(text or "").partition("/")
    return (sid, model) if sep and sid and model else None


def lists_models(gen) -> bool:
    """Does the service itself say which models it has (models_path)? MiniMax and others do not: their names come from the user."""
    return bool((gen.api or {}).get("models_path"))


def models_of(gen, listed=None) -> list[str]:
    """The models to offer for a service, in this order: what the service lists itself, what the user wrote in 设置 → 生成服务
    (models), the service's current model."""
    return list(dict.fromkeys(m for m in [*(listed or ())[:MAX_LISTED], *gen.models, gen.model] if m))


def clean_picks(config, picks) -> dict:
    """Only what can run: a kind with 不用, or a "service/model" of a service of that kind in this project."""
    out = {}
    for kind in ("video", "image", "audio"):
        v = (picks or {}).get(kind) if isinstance(picks, dict) else None
        if v == NONE:
            out[kind] = NONE
        elif isinstance(v, str) and (sp := split_pick(v)) and any(g.id == sp[0] for g in services_of(config, kind)):
            out[kind] = v
    return out


def fallback_service(config, kind: str):
    """The service a call uses when nothing is chosen and the AI names none: the first one."""
    found = services_of(config, kind)
    return found[0] if found else None


def effective(config, picks) -> dict:
    """What a message will really use, kind by kind: the user's choice, else the fallback service with its own model. Only
    kinds that have something to use; NONE where the user turned the kind off. This is what the menu shows checked and
    what goes with the message."""
    chosen = clean_picks(config, picks)
    out = dict(chosen)
    for kind in ("video", "image", "audio"):
        if kind in out:
            continue
        gen = fallback_service(config, kind)
        if gen is not None and gen.model:
            out[kind] = pick_text(gen.id, gen.model)
    return out


def resolve(config, kind: str, picks, wanted: str | None = None):
    """The service and model a generate_<kind> call uses: (gen, model, why). The user's choice for the message wins over a
    service the AI names; with no choice, the AI's service (else the first one) with its own model ("" when it has none: the tool
    says so and sends the user to the model menu). why: said to the AI when nothing can be used."""
    found = services_of(config, kind)
    if not found:
        return None, "", f"no {kind} generation service is set up (the user adds one in 设置 → 生成服务)"
    chosen = (picks or {}).get(kind) if isinstance(picks, dict) else None
    if chosen == NONE:
        return None, "", (f"the user chose not to use {kind} generation for this message (生成模型 → {KIND_CN[kind]} → 不用 in the model "
                          "menu); make no file, and say so if they asked for one")
    if chosen and (sp := split_pick(chosen)):
        gen = next((g for g in found if g.id == sp[0]), None)
        if gen is not None:
            return gen, sp[1], ""
    gen = None
    if wanted:
        gen = next((g for g in found if g.id == wanted or g.name == wanted), None)
        if gen is None:
            return None, "", f"no {kind} service {wanted!r}; the user's {kind} services: " + ", ".join(f"{g.id} ({g.name})" for g in found)
    gen = gen or fallback_service(config, kind)
    return gen, gen.model, ""  # no model: the tool says so (and where the user picks one) when the service needs one


KIND_CN = {"video": "视频", "image": "图片", "audio": "音频"}
