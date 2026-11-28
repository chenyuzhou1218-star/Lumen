"""generate_video, generate_image, generate_audio: the user's media generation services as tools (codedoctor/generation).

Offered only when the project has such a service of that kind (设置 → 生成服务; tools.usable). Each call spends the
user's credit on that service, so before anything is sent the user approves it (an approval card saying what will be made,
how long, with which service) unless the chat's approval choice is 完全放开 (agents/asking.ask_spend). The file is saved in
the project, under generated/, and its path is the answer; a video is an ordinary video file CodeCut opens and edits.
Stopping the task stops the wait at once (the service is asked to cancel the job when it can).
"""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from codedoctor.agents.tools import TOOLS, Tool, ToolContext, ToolResult, _err, _obj, _safe_path, root_of

OUT_DIR = "generated"
NAMES = ("generate_video", "generate_image", "generate_audio")
KIND_WORD = {"video": "video", "image": "picture", "audio": "audio file"}
MAX_PROMPT = 4000


def _target(root: Path, kind: str, name: str | None) -> Path:
    """generated/<name>, without extension (the service's file type decides it); never over an existing file."""
    stem = re.sub(r"[^\w\-]+", "-", (name or "").strip(), flags=re.UNICODE).strip("-")[:60] or f"{kind}-{time.strftime('%Y%m%d-%H%M%S')}"
    folder = root / OUT_DIR
    folder.mkdir(parents=True, exist_ok=True)
    cand, n = stem, 2
    while any(p.stem == cand for p in folder.glob(cand + ".*")):
        cand, n = f"{stem}-{n}", n + 1
    return folder / cand


def _choose(ctx: ToolContext, kind: str, wanted: str | None):
    from codedoctor import generation

    found = generation.services_of(ctx.services.config, kind)
    if not found:
        return None, f"no {kind} generation service is set up (the user adds one in 设置 → 生成服务)"
    if not wanted:
        return found[0], None
    hit = next((g for g in found if g.id == wanted or g.name == wanted), None)
    if hit is None:
        return None, f"no {kind} service {wanted!r}; the user's {kind} services: " + ", ".join(f"{g.id} ({g.name})" for g in found)
    return hit, None


async def _generate(ctx: ToolContext, args: dict, kind: str) -> ToolResult:
    from codedoctor import generation
    from codedoctor.agents import asking
    from codedoctor.agents import orchestration as orch
    from codedoctor.generation import adapter

    gen, why = _choose(ctx, kind, args.get("service"))
    if gen is None:
        return _err(why)
    prompt = str(args.get("prompt", "")).strip()
    if not prompt:
        return _err("prompt is empty")
    local = generation.is_local(gen)  # a service on this computer: nothing leaves it, nothing is spent
    if ctx.data_class == "local_only" and not local:  # what this task read may not leave the computer, and the prompt is written from it
        return _err("this task holds data marked local only; a prompt written from it is not sent to an outside service "
                    "(a service on this computer may take it)")
    if adapter.uses(gen.api, "model") and not gen.model:
        return _err(f"the user has not chosen a model for {gen.name} yet (设置 → 生成服务); ask them to pick one")
    image = None
    if args.get("image"):
        image, rel_image = _safe_path(ctx, str(args["image"]))
        if not image.is_file():
            return _err(f"{rel_image} is not a file")
        if not adapter.uses(gen.api, "image"):
            return _err(f"{gen.name} takes no input picture in its request; describe the picture in the prompt, or use another service")
    duration = args.get("duration")
    if duration is not None and not 0 < float(duration) <= 600:
        return _err("duration is in seconds, more than 0 and at most 600")
    key = generation.key_of(gen)
    if (gen.api_key_env or gen.api_key_keyring) and not key:
        return _err(f"{gen.name} has no key yet; the user enters it in 设置 → 生成服务")
    shown = {"what": kind, "service": gen.name, "model": gen.model, "prompt": prompt[:1000],
             **({"duration": float(duration)} if duration is not None else {}),
             **({"aspect_ratio": str(args["aspect_ratio"])} if args.get("aspect_ratio") else {}),
             **({"image": str(args["image"])} if image is not None else {}),
             **({"voice": str(args["voice"])} if args.get("voice") else {})}
    refused = None if local else await asking.ask_spend(ctx, shown)  # asked because it spends credit: a local one spends none
    if refused:
        return _err(refused)
    root = root_of(ctx).resolve()
    dest = _target(root, kind, args.get("name"))
    req = adapter.Request(prompt=prompt, image=image, duration=float(duration) if duration is not None else None,
                          aspect_ratio=args.get("aspect_ratio"), voice=args.get("voice"))
    try:
        res = await adapter.generate(gen, key, req, dest, transport=getattr(ctx.services, "generation_transport", None),
                                     cancelled=lambda: orch.is_cancelled(ctx.services, ctx.task_id))
    except adapter.GenerationCancelled as e:
        return _err("stopped: the task was stopped while " + gen.name + " was working" +
                    (f" on job {e.job_id}; the service may still finish it" if e.job_id else "; nothing was sent"))
    except adapter.GenerationTimeout as e:
        return _err(f"{gen.name} gave no result within {gen.timeout_s:g} s" + (f" (job {e.job_id})" if e.job_id else "")
                    + "; the user can allow a longer wait in 设置 → 生成服务")
    except adapter.GenerationError as e:
        return _err(f"{gen.name}: {e}")
    try:
        rel = res.path.resolve().relative_to(root).as_posix()
    except ValueError:
        rel = str(res.path)
    # the chat window plays it in place: a preview it can play (generation/preview.py), noted for web_chat._media
    from codedoctor.generation import preview

    shown_in_chat = await asyncio.to_thread(preview.make, ctx.services.config.data_dir, res.path, kind)
    ctx.services.journal.append(ctx.agent_id, "state_change", {
        "state": "generated", "kind": kind, "file": rel, "path": str(res.path.resolve()), "mime": res.mime or "",
        "size": res.size, "service": gen.name, **shown_in_chat}, task_id=ctx.task_id)
    lines = [f"Made a {KIND_WORD[kind]} with {gen.name}: {rel} ({res.size:,} bytes, {res.mime or 'unknown type'}, "
             f"{res.seconds:.0f} s{', job ' + res.job_id if res.job_id else ''})."]
    lines.append("It already shows in the chat, under your answer, where the user can play or view it: no tool is needed for that.")
    if kind == "video":
        lines.append(f"It is an ordinary video file: CodeCut opens it, and in a task with @CodeCut video_edit add (kind video, source "
                     f"{rel}) puts it into a cut.")
    lines.append("Tell the user where the file is; do not make it again unless they ask (every call spends their credit).")
    return ToolResult(ok=True, content="\n".join(lines))


async def generate_video(ctx: ToolContext, args: dict) -> ToolResult:
    return await _generate(ctx, args, "video")


async def generate_image(ctx: ToolContext, args: dict) -> ToolResult:
    return await _generate(ctx, args, "image")


async def generate_audio(ctx: ToolContext, args: dict) -> ToolResult:
    return await _generate(ctx, args, "audio")


_PROMPT = {"type": "string", "minLength": 1, "maxLength": MAX_PROMPT}
_SERVICE = {"type": "string", "description": "id of one of the user's services of this kind; omit to use the first one"}
_NAME = {"type": "string", "maxLength": 60, "description": "file name without extension (saved in generated/); omit for one with the time"}
_IMAGE = {"type": "string", "description": "a picture in the project to start from (image-to-video / image-to-image)"}
_RATIO = {"type": "string", "description": "aspect ratio such as 16:9, 9:16, 1:1, or an exact size such as 1280x720"}
SPEND = (" It uses the user's own generation service and spends their credit there: the user approves each call first (unless they "
         "chose 完全放开). Make one when the task needs it, not to try things out; one good prompt rather than several attempts.")

for _t in (
    Tool("generate_video", "Make a video from a text prompt (and optionally a starting picture) with the user's video generation "
         "service; it waits for the job and saves the file in the project (generated/), answering with its path." + SPEND,
         _obj({"prompt": _PROMPT, "image": _IMAGE, "duration": {"type": "number", "description": "seconds"}, "aspect_ratio": _RATIO,
               "service": _SERVICE, "name": _NAME}, ["prompt"]), generate_video, effect_class="external", retry_safe=False),
    Tool("generate_image", "Make a picture from a text prompt (and optionally a picture to start from) with the user's image "
         "generation service; saves it in the project (generated/) and answers with its path." + SPEND,
         _obj({"prompt": _PROMPT, "image": _IMAGE, "aspect_ratio": _RATIO, "service": _SERVICE, "name": _NAME}, ["prompt"]),
         generate_image, effect_class="external", retry_safe=False),
    Tool("generate_audio", "Make audio with the user's audio generation service: speech from a text (the prompt is what is said), "
         "or music and sound from a description, as that service does; saves it in the project (generated/) and answers with its path."
         + SPEND,
         _obj({"prompt": _PROMPT, "voice": {"type": "string", "description": "a voice the service knows (speech)"},
               "duration": {"type": "number", "description": "seconds (music and sound)"}, "service": _SERVICE, "name": _NAME},
              ["prompt"]), generate_audio, effect_class="external", retry_safe=False),
):
    TOOLS[_t.name] = _t
