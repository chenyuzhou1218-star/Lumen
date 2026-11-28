"""Ollama's own /api/chat, for a model on this computer.

Ollama also speaks /v1/chat/completions, but through it a small local model called its tools far less reliably: the same
request with one tool, qwen3:0.6b, Ollama 0.40.6 (2026-11-28) - the native API called read_file 3 times out of 3, the
OpenAI-compatible one once in 3, and once in 4 with the model's own temperature. The native API also takes the context
length per request (options.num_ctx): Ollama's default (4096 tokens) is smaller than one of Lumen's requests with its tools,
and what does not fit is cut off silently. So each request asks for enough room for itself.
"""

from __future__ import annotations

import json
import math
from urllib.parse import urlparse

import httpx

from codedoctor.models import text_tools
from codedoctor.models.base import ChatMessage, ChatResult, LazyHTTP, ModelError, ToolCall, ToolSpec

MIN_CTX, MAX_CTX, CTX_STEP = 8192, 65536, 4096
CHARS_PER_TOKEN = 3.0  # conservative, as the runtime's budget


def is_ollama(base_url: str, provider: str = "") -> bool:
    """The Ollama preset, or anything at Ollama's port on this computer."""
    if provider == "ollama":
        return True
    u = urlparse(base_url or "")
    return (u.hostname or "").lower() in ("127.0.0.1", "localhost", "::1") and u.port == 11434


def native_base(base_url: str) -> str:
    """http://127.0.0.1:11434/v1 -> http://127.0.0.1:11434 (the native API is at the server's root)."""
    base = (base_url or "").rstrip("/")
    return base[: -len("/v1")] if base.endswith("/v1") else base


def context_for(messages: list[ChatMessage], tools: list[ToolSpec], max_output_tokens: int | None) -> int:
    """Room for this request and its answer, in steps of 4096 tokens, at least 8192 and at most 65536."""
    chars = sum(len(m.content or "") + len(json.dumps([tc.arguments for tc in m.tool_calls], ensure_ascii=False)) for m in messages)
    chars += len(json.dumps([{"name": t.name, "description": t.description, "parameters": t.parameters} for t in tools], ensure_ascii=False))
    need = chars / CHARS_PER_TOKEN + (max_output_tokens or 4096) + 512
    return int(min(MAX_CTX, max(MIN_CTX, math.ceil(need / CTX_STEP) * CTX_STEP)))


def _status_error(resp: httpx.Response) -> ModelError:
    body = resp.text[:500]
    return ModelError(f"HTTP {resp.status_code}: {body}", retryable=resp.status_code == 429 or resp.status_code >= 500,
                      status=resp.status_code)


class OllamaClient:
    provider = "ollama"

    def __init__(self, base_url: str, timeout_s: float, transport: httpx.AsyncBaseTransport | None = None, *, text_tool_calls: bool = True):
        self.text_tool_calls = text_tool_calls
        self._no_think: set[str] = set()  # models that refused a thinking setting (asked again without)
        self._http = LazyHTTP(base_url=native_base(base_url), timeout=timeout_s, transport=transport)

    @staticmethod
    def _encode(messages: list[ChatMessage]) -> list[dict]:
        out = []
        for m in messages:
            if m.role == "tool":
                out.append({"role": "tool", "content": m.content or "", **({"tool_name": m.name} if m.name else {})})
            elif m.role == "assistant":
                msg: dict = {"role": "assistant", "content": m.content or ""}
                if m.tool_calls:
                    msg["tool_calls"] = [{"function": {"name": tc.name, "arguments": tc.arguments}} for tc in m.tool_calls]
                if m.reasoning and m.reasoning.get("thinking_text"):
                    msg["thinking"] = m.reasoning["thinking_text"]
                out.append(msg)
            else:
                msg = {"role": m.role, "content": m.content or ""}
                if m.images:  # vision models: base64 without the data: prefix
                    msg["images"] = [i["data"] for i in m.images]
                out.append(msg)
        return out

    async def chat(self, model, messages, tools, *, temperature=None, max_output_tokens=None, reasoning=None) -> ChatResult:
        options: dict = {"num_ctx": context_for(messages, tools, max_output_tokens)}
        if temperature is not None:
            options["temperature"] = temperature  # else the model's own (its Modelfile), unlike the OpenAI-compatible API
        if max_output_tokens is not None:
            options["num_predict"] = max_output_tokens
        body: dict = {"model": model, "messages": self._encode(messages), "stream": False, "options": options}
        if tools:
            body["tools"] = [{"type": "function", "function": {"name": t.name, "description": t.description, "parameters": t.parameters}}
                             for t in tools]
        think = None if reasoning is None or model in self._no_think else reasoning != "off"
        try:
            resp = await self._http.post("/api/chat", json={**body, **({"think": think} if think is not None else {})})
            if resp.status_code == 400 and think is not None and "think" in resp.text.lower():
                self._no_think.add(model)  # a model without thinking: never fail for the setting
                resp = await self._http.post("/api/chat", json=body)
        except httpx.HTTPError as e:
            raise ModelError(f"{type(e).__name__}: {e} (is Ollama running?)", retryable=True) from e
        if resp.status_code != 200:
            raise _status_error(resp)
        try:
            data = resp.json()
            msg = data["message"]
        except (ValueError, KeyError) as e:
            raise ModelError(f"malformed response: {resp.text[:300]}", retryable=True) from e
        calls = []
        for i, tc in enumerate(msg.get("tool_calls") or []):
            fn = tc.get("function") or {}
            args, parse_error = fn.get("arguments") or {}, None
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except json.JSONDecodeError as e:
                    args, parse_error = {}, f"arguments are not valid JSON: {e}"
            if not isinstance(args, dict):
                args, parse_error = {}, "arguments must be a JSON object"
            calls.append(ToolCall(id=tc.get("id") or f"call_{i}", name=fn.get("name", ""), arguments=args, parse_error=parse_error))
        text = msg.get("content") or None
        if not calls and tools and self.text_tool_calls:
            calls, text = text_tools.extract(text, [t.name for t in tools])
        return ChatResult(
            text=text, tool_calls=calls, finish="tool_calls" if calls else (data.get("done_reason") or "stop"),
            input_tokens=data.get("prompt_eval_count", 0) or 0, output_tokens=data.get("eval_count", 0) or 0, raw=data,
            reasoning={"thinking_text": msg["thinking"]} if msg.get("thinking") else None,
        )

    async def embed(self, model: str, texts: list[str]) -> list[list[float]]:
        try:
            resp = await self._http.post("/api/embed", json={"model": model, "input": texts})
        except httpx.HTTPError as e:
            raise ModelError(f"{type(e).__name__}: {e} (is Ollama running?)", retryable=True) from e
        if resp.status_code != 200:
            raise _status_error(resp)
        try:
            vectors = [[float(x) for x in v] for v in resp.json()["embeddings"]]
        except (ValueError, KeyError, TypeError) as e:
            raise ModelError(f"malformed embeddings response: {resp.text[:300]}", retryable=False) from e
        if len(vectors) != len(texts):
            raise ModelError(f"asked for {len(texts)} embeddings, got {len(vectors)}", retryable=False)
        return vectors

    async def list_models(self) -> list[str]:
        try:
            resp = await self._http.get("/api/tags")
        except httpx.HTTPError as e:
            raise ModelError(f"{type(e).__name__}: {e} (is Ollama running?)", retryable=True) from e
        if resp.status_code != 200:
            raise _status_error(resp)
        return [m.get("model") or m.get("name", "") for m in resp.json().get("models", [])]

    async def aclose(self) -> None:
        await self._http.aclose()
