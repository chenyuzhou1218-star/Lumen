"""Antigravity as the third engine (codedoctor/antigravity.py): a stand-in `agy` (a small script printing the same
stream-json events as `agy --output-format stream-json`) does the work; nothing reaches Google here."""
from __future__ import annotations

import json
import sys
import textwrap
from pathlib import Path

import pytest

from codedoctor import antigravity, engines
from codedoctor.agents.daemon import Daemon
from codedoctor.ui_text import describe_tool_call

FAKE = textwrap.dedent('''
    import json, os, sys, pathlib
    args = sys.argv[1:]
    line = json.loads(sys.stdin.readline())
    text = line["message"]["content"]
    log = pathlib.Path(os.environ["FAKE_AGY_LOG"])
    ws = pathlib.Path.cwd()
    mcp = ws / ".agents" / "mcp_config.json"
    settings = json.loads(pathlib.Path(args[args.index("--settings") + 1]).read_text(encoding="utf-8"))
    log.write_text(json.dumps({"args": args, "cwd": str(ws), "prompt": text, "mcp": mcp.is_file(),
                               "settings": settings}), encoding="utf-8")
    def emit(kind, data): print(json.dumps({"event": kind, kind: data}), flush=True)
    emit("init", {"cwd": str(ws), "tools": ["run_command", "write_to_file"]})
    if "QUOTA" in text:
        emit("result", {"conversation_id": "c", "status": "ERROR", "response": "",
                        "error": "RESOURCE_EXHAUSTED: You have exhausted your quota", "usage": {}})
        sys.exit(1)
    root = pathlib.Path(args[args.index("--add-dir") + 1])
    (root / "game.html").write_text("<canvas></canvas>", encoding="utf-8")
    emit("step_update", {"conversation_id": "c", "step_index": 1, "state": "DONE", "step_type": "agent_response",
                         "usage": {"input_tokens": 900, "output_tokens": 40}})
    emit("step_update", {"conversation_id": "c", "step_index": 2, "state": "DONE", "step_type": "tool", "tool_name": "write_file",
                         "tool_info": {"name": "write_file", "parameters": {"Path": str(root / "game.html")}, "output": "ok"}})
    emit("step_update", {"conversation_id": "c", "step_index": 3, "state": "DONE", "step_type": "tool", "tool_name": "run_command",
                         "tool_info": {"name": "run_command", "parameters": {"CommandLine": "npm test"}, "output": "1 passed"}})
    emit("result", {"conversation_id": "c", "status": "SUCCESS", "response": "Made game.html and checked it.\\nSTATUS: done",
                    "num_turns": 1, "usage": {"input_tokens": 1000, "output_tokens": 50, "thinking_tokens": 20,
                                              "cache_read_tokens": 3000, "total_tokens": 4070}})
''')

LISTED = ("Fetching available models...\ngemini-4-neon-high\tGemini 4 Neon (High)\ngemini-4-neon-low\tGemini 4 Neon (Low)\n"
          "gemini-4-hydrogen-medium\tGemini 4 Hydrogen (Medium)\ngemini-4-hydrogen-xhigh\tGemini 4 Hydrogen (XHigh)\n"
          "gemini-pro-orchestrator\tOrchestrator (Carbon)\nclaude-opus-5-5-high\tClaude Opus 5.5 (High)\n")


@pytest.fixture
def fake_agy(tmp_path, monkeypatch):
    script = tmp_path / "fake_agy.py"
    script.write_text(FAKE, encoding="utf-8")
    log = tmp_path / "agy.json"
    monkeypatch.setenv("FAKE_AGY_LOG", str(log))
    monkeypatch.setattr(antigravity, "executable", lambda: str(script))
    real = antigravity.argv
    monkeypatch.setattr(antigravity, "argv", lambda exe, *a, **k: [sys.executable, *real(exe, *a, **k)])
    monkeypatch.setattr(antigravity, "_menu", antigravity.parse_models(LISTED))
    return log


def test_its_models_are_folded_by_level():
    menu = antigravity.parse_models(LISTED)
    neon = next(m for m in menu if m["id"] == "gemini-4-neon")
    assert neon["name"] == "Gemini 4 Neon" and neon["efforts"] == ["low", "high"]
    assert next(m for m in menu if m["id"] == "gemini-4-hydrogen")["default_effort"] == "medium"
    assert antigravity.slug("gemini-4-neon", "high") == "gemini-4-neon-high"
    assert antigravity.slug("gemini-4-hydrogen-xhigh", None) == "gemini-4-hydrogen-xhigh"  # as Lumen names it in ask_team
    assert "antigravity" in engines.NAMES and engines.TITLES["antigravity"] == "Antigravity"
    assert engines.out_of_quota("antigravity", "RESOURCE_EXHAUSTED: quota exceeded")
    assert not engines.out_of_quota("antigravity", "invalid model selection")


async def test_antigravity_does_the_job_and_lumen_shows_and_counts_it(make_config, project, fake_agy):
    cfg = make_config(permissions={"run_command": "deny", "write_files": True})
    d = Daemon(cfg, poll_s=0.05)
    await d.start()
    try:
        sub = d.submit_task("doctor", "game", "Make a game", engine="antigravity", engine_model="gemini-4-neon",
                            engine_effort="high")
        import asyncio

        report = await asyncio.wait_for(d.wait_for_report(sub["task_id"]), 30)
        journal = d.s.journal.read(task_id=sub["task_id"])
    finally:
        await d.halt()
    seen = json.loads(fake_agy.read_text(encoding="utf-8"))
    args = seen["args"]
    assert args[args.index("--model") + 1] == "gemini-4-neon-high" and args[args.index("--add-dir") + 1] == str(cfg.root)
    assert "--input-format" in args and "--dangerously-skip-permissions" not in args  # only this run's own allowances
    assert args[args.index("--mode") + 1] == "accept-edits"
    assert Path(seen["cwd"]) != Path(cfg.root) and not Path(seen["cwd"]).exists()  # a scratch workspace, removed after
    assert str(cfg.root) in seen["prompt"]
    assert report["body"]["outcome"] == "done" and (project / "game.html").is_file()
    steps = [describe_tool_call(e["data"]["tool"], e["data"]["arguments"]) for e in journal if e["type"] == "tool_call"]
    assert steps == ["Antigravity · 写入 game.html", "Antigravity · 执行命令 npm test"], steps
    used = report["body"]["usage"]
    assert used["input_tokens"] == 4000 and used["output_tokens"] == 70
    resp = [e["data"] for e in journal if e["type"] == "model_response"]
    assert resp[-1]["engine"] == "antigravity" and resp[-1]["model"] == "gemini-4-neon-high"


async def test_its_quota_used_up_is_said_so_mixed_mode_can_move_the_job(make_config, project, fake_agy):
    from codedoctor.agents.runtime import Usage  # noqa: F401

    cfg = make_config(permissions={"run_command": "deny", "write_files": True})
    d = Daemon(cfg, poll_s=0.05)
    sub = d.submit_task("doctor", "q", "QUOTA please")
    rt = d.agents["doctor"]
    outcome, summary, found = await antigravity.run(rt, {"from": "user"}, {"task_id": sub["task_id"], "title": "q",
                                                                            "instructions": "QUOTA please"})
    assert outcome == "failed" and found["quota"]["until"] == 0 and "额度用完" in summary
    await d.s.aclose()


def test_lumen_never_writes_its_memory_with_antigravity(monkeypatch):
    """Its terms: whole jobs as a working agent only; Lumen's own text calls go to another engine."""
    from types import SimpleNamespace

    from codedoctor.memory import digest

    rt = SimpleNamespace(_engine_body=lambda body: {"engine": "antigravity", "engine_model": "gemini-4-neon"})
    monkeypatch.setattr(engines, "get", lambda name: SimpleNamespace(executable=lambda: name == "codex"))
    assert digest.choice_of(rt, {}) == {"engine": "codex", "model": None}
    monkeypatch.setattr(engines, "get", lambda name: SimpleNamespace(executable=lambda: None))
    assert digest.choice_of(rt, {}) is None


async def test_a_report_only_recheck_runs_it_in_plan_mode(make_config, project, fake_agy):
    """综合模式 from 低 to 高: a re-check only reads (agents/team.py); Antigravity playing it gets plan mode, no commands."""
    cfg = make_config(permissions={"run_command": "deny", "write_files": True})
    d = Daemon(cfg, poll_s=0.05)
    sub = d.submit_task("doctor", "c", "check it")
    await antigravity.run(d.agents["doctor"], {"from": "user"},
                          {"task_id": sub["task_id"], "title": "c", "instructions": "check it", "check": "report"})
    seen = json.loads(fake_agy.read_text(encoding="utf-8"))
    args = seen["args"]
    assert args[args.index("--mode") + 1] == "plan" and "command(regex:.*)" not in seen["settings"]["permissions"]["allow"]
    await d.s.aclose()
