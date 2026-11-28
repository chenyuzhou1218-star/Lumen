"""Ollama through its own /api/chat (models/ollama.py): tools reach a small local model reliably there, and each request
asks for enough context for itself (Ollama's default, 4096 tokens, is smaller than one of Lumen's requests)."""

from __future__ import annotations

import asyncio
import json

import httpx

from codedoctor.config import Endpoint
from codedoctor.models import factory
from codedoctor.models.base import ChatMessage, ToolCall, ToolSpec
from codedoctor.models.ollama import OllamaClient, context_for, is_ollama, native_base

READ = ToolSpec("read_file", "Read a project file", {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]})


def run(coro):
    return asyncio.run(coro)


def test_ollama_is_recognised_by_its_preset_or_its_port():
    assert is_ollama("http://127.0.0.1:11434/v1") and is_ollama("http://localhost:11434/v1")
    assert is_ollama("http://192.168.1.9:9999/v1", provider="ollama")
    assert not is_ollama("http://127.0.0.1:1234/v1") and not is_ollama("https://api.deepseek.com/v1")
    assert native_base("http://127.0.0.1:11434/v1/") == "http://127.0.0.1:11434"


def test_the_factory_gives_an_ollama_endpoint_the_native_client():
    ep = Endpoint(id="ollama", kind="openai_compatible", base_url="http://127.0.0.1:11434/v1", local=True)
    assert isinstance(factory.build_client(ep), OllamaClient)
    other = Endpoint(id="lms", kind="openai_compatible", base_url="http://127.0.0.1:1234/v1", local=True)
    assert not isinstance(factory.build_client(other), OllamaClient)


def test_a_tool_call_comes_back_and_the_request_has_room_for_itself():
    sent = []

    def ollama(request):
        sent.append((request.url.path, json.loads(request.content)))
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "", "thinking": "I should read it",
                                                     "tool_calls": [{"function": {"name": "read_file", "arguments": {"path": "README.md"}}}]},
                                         "done_reason": "stop", "prompt_eval_count": 900, "eval_count": 30})

    client = OllamaClient("http://127.0.0.1:11434/v1", 30, httpx.MockTransport(ollama))
    convo = [ChatMessage("system", "You help."), ChatMessage("user", "Read README.md"),
             ChatMessage("assistant", None, [ToolCall("c1", "read_file", {"path": "a.txt"})]), ChatMessage("tool", "hello", tool_call_id="c1", name="read_file")]
    res = run(client.chat("qwen3:0.6b", convo, [READ], reasoning="medium"))
    path, body = sent[0]
    assert path == "/api/chat" and body["stream"] is False and body["think"] is True
    assert body["tools"][0]["function"]["name"] == "read_file"
    assert body["options"]["num_ctx"] >= 8192 and "temperature" not in body["options"]  # the model's own temperature
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"path": "a.txt"}  # arguments as an object
    assert body["messages"][3] == {"role": "tool", "content": "hello", "tool_name": "read_file"}
    assert res.tool_calls[0].name == "read_file" and res.tool_calls[0].arguments == {"path": "README.md"}
    assert res.input_tokens == 900 and res.output_tokens == 30 and res.reasoning == {"thinking_text": "I should read it"}


def test_a_model_without_thinking_is_asked_again_without_the_setting():
    sent = []

    def ollama(request):
        body = json.loads(request.content)
        sent.append(body)
        if "think" in body:
            return httpx.Response(400, json={"error": "\"llama3.2:1b\" does not support thinking"})
        return httpx.Response(200, json={"message": {"role": "assistant", "content": "hi"}, "prompt_eval_count": 5, "eval_count": 1})

    client = OllamaClient("http://127.0.0.1:11434", 30, httpx.MockTransport(ollama))
    assert run(client.chat("llama3.2:1b", [ChatMessage("user", "hi")], [], reasoning="high")).text == "hi"
    run(client.chat("llama3.2:1b", [ChatMessage("user", "hi")], [], reasoning="high"))
    assert ["think" in b for b in sent] == [True, False, False]  # remembered: not tried again


def test_the_context_grows_with_the_request():
    small = context_for([ChatMessage("user", "hi")], [READ], None)
    big = context_for([ChatMessage("user", "x" * 90_000)], [READ] * 40, 4096)
    assert small == 8192 and big > 32_000 and big % 4096 == 0
    assert context_for([ChatMessage("user", "x" * 10_000_000)], [], None) == 65536


def test_models_are_listed_from_the_servers_own_list():
    def ollama(request):
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"name": "qwen3:0.6b", "model": "qwen3:0.6b"}, {"name": "llama3.1:8b"}]})

    assert run(OllamaClient("http://127.0.0.1:11434/v1", 30, httpx.MockTransport(ollama)).list_models()) == ["qwen3:0.6b", "llama3.1:8b"]
