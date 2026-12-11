"""One generic adapter for media generation services (videos, pictures, audio).

Most video services are asynchronous: a job is submitted, its status is polled until it is done, and the result is
downloaded. Picture and speech services usually answer at once (no poll_path): the answer holds the file, its address or
its base64. Everything a service differs in is configuration (GenerationEndpoint.api, presets.py):

    submit   submit_method submit_path  + headers, body template          -> id_path
    poll     poll_method poll_path({id}) [+ poll_body]                     -> status_path in done / failed
    result   result_path (URL, data: URL, base64; @body = the answer itself), result_b64_path,
             result_hex_path (the file as hex, typed by result_mime),
             retrieve_path({result}) -> retrieve_url_path (a file id first), download_path({id}) (fetched with the key)
    checked  ok_path / ok_values: the service's own result code in an HTTP 200 answer (0 is success when not given)

Polling backs off (poll_s, x1.5, up to poll_max_s); the whole call has the service's timeout_s. A stop of the task
(cancelled()) ends the wait at once and asks the service to cancel when it can (cancel_path). The key is sent only to
the service's own host (never to a download address elsewhere, never through a redirect to another host) and never appears
in an error message.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import math
import mimetypes
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Awaitable, Callable
from urllib.parse import urljoin, urlparse

import httpx

MAX_BYTES = 1_500_000_000  # one result file at most (a long 4K video is well below)
MAX_INPUT_BYTES = 20_000_000  # an input picture sent along
SIZES = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024), "4:3": (1024, 768), "3:4": (768, 1024),
         "3:2": (1152, 768), "2:3": (768, 1152), "21:9": (1680, 720)}
EXT = {"video/mp4": ".mp4", "video/webm": ".webm", "video/quicktime": ".mov", "image/png": ".png", "image/jpeg": ".jpg",
       "image/webp": ".webp", "image/gif": ".gif", "audio/mpeg": ".mp3", "audio/mp3": ".mp3", "audio/wav": ".wav", "audio/x-wav": ".wav",
       "audio/wave": ".wav", "audio/ogg": ".ogg", "audio/flac": ".flac", "audio/aac": ".aac", "audio/mp4": ".m4a", "audio/opus": ".opus"}
KIND_EXT = {"video": ".mp4", "image": ".png", "audio": ".mp3"}
_PH = re.compile(r"\{([a-z_]+(?::str)?)\}")
_OPT = re.compile(r"\[\[(.*?)\]\]", re.S)
_MISSING = object()


class GenerationError(Exception):
    """The service refused, failed the job, or answered in a way the configuration does not describe."""


class GenerationCancelled(GenerationError):
    def __init__(self, job_id: str | None):
        super().__init__("stopped on request")
        self.job_id = job_id


class GenerationTimeout(GenerationError):
    def __init__(self, seconds: float, job_id: str | None):
        super().__init__(f"no result within {seconds:g} s")
        self.job_id = job_id


@dataclass
class Request:
    prompt: str
    model: str = ""
    image: Path | None = None
    duration: float | None = None
    aspect_ratio: str | None = None
    voice: str | None = None


@dataclass
class Result:
    path: Path
    mime: str
    job_id: str | None
    seconds: float
    size: int


# --- templates ------------------------------------------------------------------------------------------------------------------

def _number(v):
    if isinstance(v, float) and v.is_integer():
        return int(v)
    return v


def values(api: dict, req: Request, image_value: str | None = None) -> dict:
    """The template values of one call: what the agent gave, else what the user fixed in api.values."""
    out = {k: v for k, v in (api.get("values") or {}).items() if v not in (None, "")}
    w = h = None
    ar = (req.aspect_ratio or "").strip().lower().replace("×", "x").replace("*", "x")
    if re.fullmatch(r"\d{2,5}x\d{2,5}", ar):  # an exact size: 1920x1080
        w, h = (int(x) for x in ar.split("x"))
        g = math.gcd(w, h)
        ar = f"{w // g}:{h // g}"
    elif ar in SIZES:
        w, h = SIZES[ar]
    given = {"prompt": req.prompt, "model": req.model, "image": image_value, "voice": req.voice,
             "duration": _number(float(req.duration)) if req.duration is not None else None, "aspect_ratio": ar or None,
             "size": f"{w}x{h}" if w else None, "size_star": f"{w}*{h}" if w else None, "width": w, "height": h}
    out.update({k: v for k, v in given.items() if v not in (None, "")})
    return out


def _value(name: str, vals: dict):
    v = vals.get(name.removesuffix(":str"))
    if v is None or v == "":
        return _MISSING
    return str(_number(v)) if name.endswith(":str") else v


def _text(s: str, vals: dict) -> str:
    def optional(m):
        inner = m.group(1)
        return "" if any(_value(n, vals) is _MISSING for n in _PH.findall(inner)) else _text(inner, vals)
    s = _OPT.sub(optional, s)
    return _PH.sub(lambda m: "" if (v := _value(m.group(1), vals)) is _MISSING else str(v), s)


def _fill(v, vals: dict):
    """(filled value, whether anything was left out)."""
    if isinstance(v, str):
        m = _PH.fullmatch(v)
        if m:
            got = _value(m.group(1), vals)
            return got, got is _MISSING
        return _text(v, vals), False
    if isinstance(v, dict):
        out, dropped = {}, False
        for k, x in v.items():
            got, d = _fill(x, vals)
            dropped |= d
            if got is _MISSING or (isinstance(got, dict) and not got and x):
                dropped = True
                continue
            out[k] = got
        return out, dropped
    if isinstance(v, list):
        out = []
        for x in v:
            got, d = _fill(x, vals)
            if got is _MISSING or (d and isinstance(x, dict)):  # a list item that lost a field is dropped whole
                continue
            out.append(got)
        return out, False
    return v, False


def fill(template, vals: dict):
    got, _ = _fill(template, vals)
    return None if got is _MISSING else got


def uses(api: dict, name: str) -> bool:
    """Does the request this service is sent have a place for this value (e.g. an input picture)?"""
    text = json.dumps([api.get("body"), api.get("submit_path"), api.get("values")], ensure_ascii=False)
    return "{" + name + "}" in text or "{" + name + ":str}" in text or bool((api.get("values") or {}).get(name))


def get(doc, path: str):
    """A dotted path in a JSON answer (data.0.url); "a|b" tries a, then b. None when nothing is there."""
    for alt in (p.strip() for p in (path or "").split("|")):
        if not alt:
            continue
        cur = doc
        for part in alt.split("."):
            if isinstance(cur, dict):
                cur = cur.get(part)
            elif isinstance(cur, list) and part.lstrip("-").isdigit() and -len(cur) <= int(part) < len(cur):
                cur = cur[int(part)]
            else:
                cur = None
            if cur is None:
                break
        if cur not in (None, "", [], {}):
            return cur
    return None


# --- HTTP ---------------------------------------------------------------------------------------------------------------------

def _url(base_url: str, path: str) -> str:
    if re.match(r"https?://", path or ""):
        return path
    return base_url.rstrip("/") + "/" + (path or "").lstrip("/")


def _auth(api: dict, key: str | None) -> dict:
    mode = api.get("auth") or "bearer"
    if not key or mode == "none":
        return {}
    if mode.startswith("header:"):
        return {mode.split(":", 1)[1]: key}
    return {"Authorization": f"Bearer {key}"}


def _clean(text: str, key: str | None) -> str:
    text = str(text)
    if key:
        text = text.replace(key, "***")
    return text[:400]


def _status_error(r: httpx.Response, api: dict, key: str | None, what: str) -> GenerationError:
    try:
        msg = get(r.json(), api.get("error_path") or "error.message|error|message")
    except ValueError:
        msg = None
    msg = msg if isinstance(msg, str) else json.dumps(msg, ensure_ascii=False) if msg else r.text[:300]
    return GenerationError(_clean(f"{what}: HTTP {r.status_code}: {msg}", key))


def _json(r: httpx.Response, key: str | None, what: str):
    try:
        return r.json()
    except ValueError:
        raise GenerationError(_clean(f"{what}: the service did not answer with JSON: {r.text[:200]}", key)) from None


class _Job:
    def __init__(self, gen, key: str | None, client: httpx.AsyncClient, vals: dict, cancelled: Callable[[], bool],
                 sleep: Callable[[float], Awaitable[Any]], clock: Callable[[], float]):
        self.gen, self.api, self.key, self.client, self._vals = gen, dict(gen.api or {}), key, client, vals
        self.cancelled, self.sleep, self.clock = cancelled, sleep, clock
        self.deadline = clock() + float(gen.timeout_s)
        self.job_id: str | None = None
        self.host = urlparse(gen.base_url).netloc.lower()

    def headers(self) -> dict:
        return {**{str(k): str(v) for k, v in (self.api.get("headers") or {}).items()}, **_auth(self.api, self.key)}

    def check(self) -> None:
        if self.cancelled():
            raise GenerationCancelled(self.job_id)
        if self.clock() > self.deadline:
            raise GenerationTimeout(float(self.gen.timeout_s), self.job_id)

    async def wait(self, seconds: float) -> None:
        end = self.clock() + seconds
        while True:
            self.check()
            left = end - self.clock()
            if left <= 0:
                return
            await self.sleep(min(0.25, left))

    async def io(self, awaitable):
        """Keep the job deadline and cancellation effective while a network operation is pending."""
        request = asyncio.ensure_future(awaitable)
        try:
            while True:
                self.check()
                done, _ = await asyncio.wait({request}, timeout=min(0.2, max(0, self.deadline - self.clock())))
                if done:
                    self.check()
                    return request.result()
        finally:
            if not request.done():
                request.cancel()
            await asyncio.gather(request, return_exceptions=True)

    async def request(self, method: str, url: str, *, body=None, retries: int = 0, what: str = "request",
                      submit: bool = False) -> httpx.Response:
        """submit: a job that may have been accepted is never sent twice (it would be paid twice): retried only when the
        service said it was too busy (429) or could not be reached at all."""
        delay = float(self.api.get("poll_s", 2.0))
        for attempt in range(retries + 1):
            self.check()
            try:
                r = await self.io(self.client.request(method, url, headers=self.headers(),
                                                      json=body if method in ("POST", "PUT") and body is not None else None))
            except (httpx.ConnectError, httpx.ConnectTimeout) as e:
                if attempt < retries:
                    await self.wait(delay)
                    delay *= 2
                    continue
                raise GenerationError(_clean(f"{what}: the service could not be reached: {type(e).__name__}", self.key)) from None
            except httpx.TimeoutException:
                if attempt < retries and not submit:
                    await self.wait(delay)
                    delay *= 2
                    continue
                raise GenerationError(f"{what}: the service did not answer in time") from None
            except httpx.HTTPError as e:
                if attempt < retries and not submit:
                    await self.wait(delay)
                    delay *= 2
                    continue
                raise GenerationError(_clean(f"{what}: {type(e).__name__}: {e}", self.key)) from None
            if (r.status_code == 429 or (r.status_code >= 500 and not submit)) and attempt < retries:
                await self.wait(delay)
                delay *= 2
                continue
            if r.status_code >= 400:
                raise _status_error(r, self.api, self.key, what)
            return r
        raise GenerationError(f"{what}: no answer")  # not reached

    async def cancel(self) -> None:
        """Ask the service to stop the job (best effort, a few seconds at most)."""
        path = self.api.get("cancel_path")
        if not path or not self.job_id:
            return
        try:
            await asyncio.wait_for(self.client.request(self.api.get("cancel_method") or "POST", _url(self.gen.base_url, path.replace("{id}", self.job_id)),
                                                       headers=self.headers()), 10)
        except Exception:
            pass

    def check_ok(self, doc, what: str) -> None:
        """A service that answers HTTP 200 and puts its own result code in the JSON (MiniMax: base_resp.status_code, 0 is
        success): ok_path names that code, ok_values the codes that mean success (0 when not given). Without this a
        refused request read as a success with no result in it."""
        path = self.api.get("ok_path")
        if not path or not isinstance(doc, (dict, list)):
            return
        code = get(doc, path)
        if code is None or str(code) in {str(x) for x in self.api.get("ok_values") or (0,)}:
            return
        msg = get(doc, self.api.get("error_path") or "error.message|error|message")
        why = msg if isinstance(msg, str) and msg else json.dumps(doc, ensure_ascii=False)[:200]
        raise GenerationError(_clean(f"{what}: the service refused the request (code {code}): {why}", self.key))

    async def run(self, body) -> tuple[Any, httpx.Response]:
        """Submit, then poll until done. (the answer holding the result, the last response)"""
        api = self.api
        r = await self.request(api.get("submit_method") or "POST", _url(self.gen.base_url, fill(api.get("submit_path") or "", self._vals)),
                               body=body, retries=2, what="submit", submit=True)
        if not api.get("poll_path"):
            if api.get("result_path") == "@body":
                return None, r
            doc = _json(r, self.key, "submit")
            self.check_ok(doc, "submit")
            return doc, r
        doc = _json(r, self.key, "submit")
        self.check_ok(doc, "submit")
        job = get(doc, api.get("id_path") or "id")
        if job is None:
            raise GenerationError(_clean(f"submit: no job id at {api.get('id_path') or 'id'!r} in the answer: {json.dumps(doc, ensure_ascii=False)[:200]}", self.key))
        self.job_id = str(job).strip()
        interval, top = float(api.get("poll_s", 2.0)), float(api.get("poll_max_s", 15.0))
        done = {str(x).lower() for x in api.get("done") or ("succeeded", "completed", "success")}
        failed = {str(x).lower() for x in api.get("failed") or ()}
        while True:
            await self.wait(interval)
            interval = min(top, interval * 1.5)
            vals = {**self._vals, "id": self.job_id}
            method = api.get("poll_method") or "GET"
            r = await self.request(method, _url(self.gen.base_url, _text(api["poll_path"], vals)),
                                   body=fill(api.get("poll_body") or {}, vals) if method == "POST" else None, retries=5, what="status")
            doc = _json(r, self.key, "status")
            self.check_ok(doc, "status")
            status = get(doc, api.get("status_path") or "status")
            state = str(status).lower() if status is not None else ""
            if state in failed:
                msg = get(doc, api.get("error_path") or "error.message|error|message")
                raise GenerationError(_clean(f"the service failed the job ({status}): {msg if isinstance(msg, str) else json.dumps(msg, ensure_ascii=False) if msg else 'no reason given'}", self.key))
            if state in done:
                return doc, r

    async def fetch(self, url: str, dest: Path, with_key: bool) -> tuple[Path, str, int]:
        """Download into dest (+ the right extension); redirects followed by hand: the key never leaves the service's host."""
        part = _part_file(dest)
        try:
            url, mime, size = await self.io(self._download(url, part, with_key))
            self.check()
            path = _publish(part, dest, _ext(mime, url, self.gen.kind))
            return path, mime or mimetypes.guess_type(path.name)[0] or "", size
        finally:
            part.unlink(missing_ok=True)

    async def _download(self, url: str, part: Path, with_key: bool) -> tuple[str, str, int]:
        for _ in range(6):
            self.check()
            same = urlparse(url).netloc.lower() == self.host
            headers = self.headers() if with_key and same else {}
            try:
                async with self.client.stream("GET", url, headers=headers) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urljoin(url, r.headers["location"])
                        continue
                    if r.status_code >= 400:
                        await r.aread()
                        raise _status_error(r, self.api, self.key, "download")
                    mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
                    size = 0
                    head = b""
                    with part.open("wb") as f:
                        async for chunk in r.aiter_bytes(1 << 16):
                            if len(head) < 1024:
                                head += chunk[:1024 - len(head)]
                            size += len(chunk)
                            if size > MAX_BYTES:
                                raise GenerationError(f"download: the file is larger than {MAX_BYTES // 1_000_000} MB")
                            self.check()
                            f.write(chunk)
                    _validate_file(head, mime)
                    return url, mime, size
            except httpx.TimeoutException:
                raise GenerationError("download: the service did not answer in time") from None
            except httpx.HTTPError as e:
                raise GenerationError(_clean(f"download: {type(e).__name__}: {e}", self.key)) from None
        raise GenerationError("download: too many redirects")

    def write(self, dest: Path, data: bytes, mime: str) -> tuple[Path, str, int]:
        self.check()
        return _write(dest, data, mime, self.gen.kind)


def _ext(mime: str, url: str, kind: str) -> str:
    if mime in EXT:
        return EXT[mime]
    suffix = Path(urlparse(url).path).suffix.lower()
    if suffix and len(suffix) <= 6 and suffix in set(EXT.values()) | {".jpeg", ".mkv"}:
        return suffix
    return KIND_EXT.get(kind, ".bin")


def _write(dest: Path, data: bytes, mime: str, kind: str) -> tuple[Path, str, int]:
    if len(data) > MAX_BYTES:
        raise GenerationError(f"the file is larger than {MAX_BYTES // 1_000_000} MB")
    _validate_file(data[:1024], mime)
    part = _part_file(dest)
    try:
        part.write_bytes(data)
        path = _publish(part, dest, _ext(mime, "", kind))
    finally:
        part.unlink(missing_ok=True)
    return path, mime, len(data)


def _validate_file(head: bytes, mime: str) -> None:
    sniff = head.removeprefix(b"\xef\xbb\xbf").lstrip().lower()
    if not head or mime.startswith(("text/", "application/json", "application/xhtml")) or sniff.startswith(
            (b"<!doctype html", b"<html", b"<head", b"<body", b"<form")):
        raise GenerationError("the service returned an empty file or a text page instead of media")


def _part_file(dest: Path) -> Path:
    import os
    import tempfile

    fd, name = tempfile.mkstemp(prefix=f".{dest.name}-", suffix=".part", dir=dest.parent)
    os.close(fd)
    return Path(name)


def _publish(part: Path, dest: Path, extension: str) -> Path:
    from itertools import count

    for index in count(1):
        suffix = "" if index == 1 else f"-{index}"
        path = dest.with_name(f"{dest.name}{suffix}{extension}")
        try:
            with path.open("xb"):
                pass
        except FileExistsError:
            continue
        try:
            return part.replace(path)
        except OSError:
            path.unlink(missing_ok=True)
            raise


def image_value(api: dict, image: Path) -> str:
    data = image.read_bytes()
    if len(data) > MAX_INPUT_BYTES:
        raise GenerationError(f"the input picture is larger than {MAX_INPUT_BYTES // 1_000_000} MB")
    raw = base64.b64encode(data).decode("ascii")
    if api.get("image_as") == "base64":
        return raw
    return f"data:{mimetypes.guess_type(image.name)[0] or 'image/png'};base64,{raw}"


def _decode(text: str) -> tuple[bytes, str]:
    if text.startswith("data:"):
        head, _, payload = text.partition(",")
        mime = head[5:].split(";")[0].lower()
        return base64.b64decode(payload), mime
    return base64.b64decode(text, validate=False), ""


async def generate(gen, key: str | None, req: Request, dest: Path, *, transport: httpx.AsyncBaseTransport | None = None,
                   cancelled: Callable[[], bool] = lambda: False, sleep: Callable[[float], Awaitable[Any]] = asyncio.sleep,
                   clock: Callable[[], float] = time.monotonic) -> Result:
    """Make one file. dest: the path without extension (the service's file type decides it). Raises GenerationError."""
    t0 = clock()
    api = dict(gen.api or {})
    if req.image is not None and not uses(api, "image"):
        raise GenerationError("this service's request has no place for an input picture ({image} is not in its body)")
    vals = values(api, Request(**{**req.__dict__, "model": req.model or gen.model}),
                  image_value(api, req.image) if req.image is not None else None)
    body = fill(api.get("body") or {"model": "{model}", "prompt": "{prompt}"}, vals)
    dest.parent.mkdir(parents=True, exist_ok=True)
    timeout = httpx.Timeout(60.0, connect=15.0)
    async with httpx.AsyncClient(transport=transport, timeout=timeout, follow_redirects=False) as client:
        job = _Job(gen, key, client, vals, cancelled, sleep, clock)
        try:
            doc, r = await job.run(body)
            if api.get("result_path") == "@body":
                mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
                if mime.startswith(("application/json", "text/")):
                    raise GenerationError(_clean(f"the service answered with text instead of a file: {r.text[:200]}", key))
                path, mime, size = job.write(dest, r.content, mime)
                return Result(path, mime, job.job_id, clock() - t0, size)
            if api.get("download_path"):
                url = _url(gen.base_url, _text(api["download_path"], {**vals, "id": job.job_id or ""}))
                path, mime, size = await job.fetch(url, dest, True)
                return Result(path, mime, job.job_id, clock() - t0, size)
            # the file itself as hex in the answer (MiniMax speech: data.audio); result_mime names its type
            hexed = get(doc, api["result_hex_path"]) if api.get("result_hex_path") else None
            if isinstance(hexed, str) and hexed.strip():
                try:
                    data = bytes.fromhex(hexed.strip())
                except ValueError:
                    raise GenerationError(f"the result at {api['result_hex_path']!r} is not hex: {hexed[:40]!r}") from None
                path, mime, size = job.write(dest, data, str(api.get("result_mime") or ""))
                return Result(path, mime, job.job_id, clock() - t0, size)
            found = get(doc, api.get("result_path") or "data.0.url")
            if isinstance(found, list):
                found = found[0] if found else None
            if isinstance(found, dict):
                found = get(found, "url|uri|b64_json")
            if found is None and api.get("result_b64_path"):
                b64 = get(doc, api["result_b64_path"])
                if isinstance(b64, str):
                    data, mime = _decode(b64)
                    path, mime, size = job.write(dest, data, mime)
                    return Result(path, mime, job.job_id, clock() - t0, size)
            if found is None:
                why = get(doc, api.get("error_path") or "error.message|error|message")
                if why:
                    raise GenerationError(_clean(f"the service failed the job: {why if isinstance(why, str) else json.dumps(why, ensure_ascii=False)}", key))
                raise GenerationError(_clean(f"the job finished but there is no result at {api.get('result_path')!r}: "
                                             f"{json.dumps(doc, ensure_ascii=False)[:200]}", key))
            found = str(found)
            if api.get("retrieve_path") and not re.match(r"https?://|data:", found):
                rr = await job.request("GET", _url(gen.base_url, _text(api["retrieve_path"], {**vals, "result": found})), retries=3, what="retrieve")
                found = get(_json(rr, key, "retrieve"), api.get("retrieve_url_path") or "url")
                if not isinstance(found, str):
                    raise GenerationError(f"retrieve: no download address at {api.get('retrieve_url_path')!r}")
            if re.match(r"https?://", found):
                path, mime, size = await job.fetch(found, dest, bool(api.get("download_auth")))
                return Result(path, mime, job.job_id, clock() - t0, size)
            try:
                data, mime = _decode(found)
            except (binascii.Error, ValueError):
                raise GenerationError(f"the result is neither an address nor base64: {found[:80]!r}") from None
            path, mime, size = job.write(dest, data, mime)
            return Result(path, mime, job.job_id, clock() - t0, size)
        except (GenerationCancelled, GenerationTimeout):
            await job.cancel()
            raise


# --- the settings page's test: no generation, nothing spent -------------------------------------------------------------------

def _names(doc) -> list[str]:
    rows = doc.get("data") if isinstance(doc, dict) and "data" in doc else doc.get("models") if isinstance(doc, dict) else doc
    out = []
    for m in rows or []:
        # Stable Diffusion WebUI lists {"title", "model_name", ...}
        name = m if isinstance(m, str) else (m.get("id") or m.get("name") or m.get("model_name") or m.get("title")) if isinstance(m, dict) else None
        if name:
            out.append(str(name).removeprefix("models/"))
    return sorted(dict.fromkeys(out))


async def probe(base_url: str, api: dict, key: str | None, *, transport: httpx.AsyncBaseTransport | None = None,
                timeout_s: float = 30.0) -> dict:
    """Does the service answer, with this key? Lists its models when it has a list. Never submits a job.
    {"reachable", "models", "status", "error", "latency_ms"}"""
    path = api.get("models_path") or ""
    url = _url(base_url, path) if path else base_url.rstrip("/")
    headers = {**{str(k): str(v) for k, v in (api.get("headers") or {}).items() if k.lower() != "x-dashscope-async"}, **_auth(api, key)}
    t0 = time.perf_counter()
    out = {"reachable": False, "models": [], "status": None, "error": None, "latency_ms": None, "listed": bool(path)}
    try:
        async with httpx.AsyncClient(transport=transport, timeout=httpx.Timeout(timeout_s, connect=10.0), follow_redirects=False) as c:
            r = await c.get(url, headers=headers)
    except httpx.HTTPError as e:
        out["error"] = _clean(f"{type(e).__name__}: {e}", key)
        return out
    out.update(reachable=True, status=r.status_code, latency_ms=int((time.perf_counter() - t0) * 1000))
    if r.status_code in (401, 403):
        out["error"] = _clean(f"HTTP {r.status_code}: {r.text[:200]}", key)
    elif path and r.status_code < 400:
        try:
            out["models"] = _names(r.json())
        except (ValueError, AttributeError):
            out["error"] = "the model list is not JSON"
    elif path:
        out["error"] = _clean(f"HTTP {r.status_code}: {r.text[:200]}", key)
    return out
