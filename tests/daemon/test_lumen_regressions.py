"""Regression checks for data loss and inconsistent state across normal task entry points."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import httpx
import pytest

from codedoctor import schedule, workspace
from codedoctor.agents.daemon import Daemon
from codedoctor.agents.runtime import AgentRuntime
from codedoctor.desktop import chat_tools
from codedoctor.desktop.web_chat import Bridge, chat_json
from codedoctor.generation import adapter
from codedoctor.models.base import ToolCall
from conftest import unique_model
from test_web_shell import click, js, pump, qapp, type_into, window  # noqa: F401


def test_a_sent_home_message_does_not_return_when_the_window_reopens(qapp, window, monkeypatch):
    from codedoctor.backend import Backend
    from codedoctor.desktop.app import MainWindow

    text = "Please tighten the closing paragraph of the paper."
    type_into(qapp, window, ".composer textarea", text)
    assert pump(qapp, 5, until=lambda: window.web_draft == text)
    assert click(qapp, window, ".composer .send")
    assert pump(qapp, 15, until=lambda: window.web.last.get("page") == "chat")
    assert pump(qapp, 10, until=lambda: js(qapp, window, "document.querySelector('.bubble')?.textContent") == text)
    assert pump(qapp, 10, until=lambda: all(r["state"] == "finished" for r in window.d.recent_tasks(20)))
    assert window.close()
    monkeypatch.setattr(window.b, "close", lambda: None)  # The fixture's cleanup also closes the backend.
    assert chat_tools.draft(window.draft_key) == ""
    reopened = MainWindow(window.cfg, Backend(window.cfg, poll_s=.05))
    try:
        reopened.show()
        assert pump(qapp, 10, until=lambda: js(qapp, reopened, "!!document.querySelector('.composer textarea')"))
        assert js(qapp, reopened, "document.querySelector('.composer textarea').value") == ""
    finally:
        reopened.close()


async def test_undo_preserves_a_user_edit_in_the_same_file_and_their_backup(make_config, project):
    d = Daemon(make_config(permissions={"write_files": True}))
    sub = d.submit_task("doctor", "Edit draft", "Fix one line in the paper")
    tid = sub["task_id"]
    file = project / "my draft.txt"
    backup = project / "my draft.txt.cd-undo"
    file.write_bytes(b"agent=old\r\nhuman=old")
    backup.write_bytes(b"the user's backup")
    try:
        workspace.snapshot(d.s, tid, "start")
        result = await d.agents["doctor"]._run_tool(
            ToolCall("edit", "edit_file", {"path": file.name, "old": "agent=old", "new": "agent=new"}), tid, sub["thread_id"], {})
        assert result.ok
        file.write_bytes(b"agent=new\r\nhuman=saved")
        workspace.snapshot(d.s, tid, "end")
        assert workspace.revert(d.s, tid)["restored"] == [file.name]
        assert file.read_bytes() == b"agent=old\r\nhuman=saved"
        assert backup.read_bytes() == b"the user's backup"
    finally:
        await d.stop()


async def test_queued_turn_recovers_and_only_sees_previous_turns(make_config, monkeypatch):
    model = unique_model()
    cfg = make_config({model: [{"text": "Beta reply"}, {"text": "Gamma reply"}]})
    old = Daemon(cfg)
    entered = asyncio.Event()

    async def hold(self, message, body):
        entered.set()
        await asyncio.Future()

    monkeypatch.setattr(old.agents["doctor"], "_run_task", hold.__get__(old.agents["doctor"], AgentRuntime))
    a = old.submit_task("doctor", "First question", "Prompt alpha")
    b = old.submit_task("doctor", "Second question", "Prompt beta", chat_of=a["task_id"])
    try:
        assert await old.agents["doctor"].step(parallel=True)
        await asyncio.wait_for(entered.wait(), 3)
        assert await old.agents["doctor"].step(parallel=True)
        assert old.task(b["task_id"])["state"] == "queued"
    finally:
        await old.stop()
    new = Daemon(cfg, poll_s=.01)
    c = new.submit_task("doctor", "Third question", "Future message gamma", chat_of=a["task_id"])
    await new.start()
    try:
        assert (await new.wait_for_report(a["task_id"], 8))["body"]["outcome"] == "interrupted"
        assert (await new.wait_for_report(b["task_id"], 8))["body"]["summary"].startswith("Beta reply")
        assert (await new.wait_for_report(c["task_id"], 8))["body"]["outcome"] == "done"
        sent = [m.content for m in new.s.models.client("fake").calls[0]["messages"]]
        assert "Prompt alpha" in sent
        assert all("Future message gamma" not in (text or "") for text in sent)
    finally:
        await new.stop()


def test_report_lookup_and_search_use_visible_text_past_the_message_limit(make_config):
    from codedoctor.agents.daemon import with_context

    d = Daemon(make_config())
    my_path = r'C:\Docs\paper'
    sub = d.submit_task("doctor", "Paper", with_context(f"Read {my_path}", "PRIVATE CONTEXT"))
    try:
        for i in range(210):
            d.s.bus.post(sender="doctor", recipient="user", kind="answer", thread_id=sub["thread_id"],
                         reply_to=sub["message_id"], body={"text": str(i)})
        d.s.bus.post(sender="doctor", recipient="user", kind="report", thread_id=sub["thread_id"], reply_to=sub["message_id"],
                     body={"task_id": sub["task_id"], "outcome": "done", "summary": 'The "blue moon" paragraph.',
                           "claims": [], "evidence": [], "usage": {"steps": 0, "model_calls": 0, "input_tokens": 0,
                                                                  "output_tokens": 0, "wall_ms": 0}})
        assert chat_json(d, sub["task_id"])["turns"][0]["answer"] == 'The "blue moon" paragraph.'
        bridge = Bridge(SimpleNamespace(d=d))
        for needle in (my_path, '"blue moon"'):
            assert json.loads(bridge.search(needle))[0]["task"] == sub["task_id"]
        assert chat_tools.search_chats(d, "PRIVATE CONTEXT") == []
        assert "PRIVATE CONTEXT" not in chat_tools.as_markdown(d, sub["task_id"])
    finally:
        d.s.db.close()


def test_once_claim_survives_in_history_and_old_completion_cannot_replace_newer(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path))
    start = datetime(2026, 12, 7, 9)
    cfg = str(tmp_path / "paper.toml")
    task = schedule.add({"text": "Check the paper", "when": {"kind": "once", "at": "2026-12-07T10:00"}},
                        now=start, config=cfg, project="Paper")
    now = datetime(2026, 12, 7, 10)
    due, missed = schedule.claim_due(now)
    assert not missed and len(due) == 1
    first = schedule.get(task["id"])["last"]
    assert first["status"] == "starting" and first["slot"] == "2026-12-07T10:00"
    assert schedule.get(task["id"])["next_at"] is None
    second = schedule.run_info(now.replace(second=1))
    schedule.record(task["id"], {**second, "status": "done"})
    schedule.record(task["id"], {**first, "status": "failed"})
    saved = schedule.get(task["id"])
    assert [r["status"] for r in saved["history"]] == ["done", "failed"]
    assert saved["last"]["run_id"] == second["run_id"]


def generation_service(timeout_s=2.0):
    return SimpleNamespace(base_url="https://example.invalid", model="demo", kind="video", timeout_s=timeout_s,
                           api={"submit_path": "/start", "result_path": "@body"})


async def test_concurrent_generation_saves_both_files_and_rejects_an_html_response(tmp_path):
    calls = iter([b"first sample", b"second sample", b"<!doctype html><html>Sign in</html>"])
    transport = httpx.MockTransport(lambda _: httpx.Response(200, headers={"Content-Type": "video/mp4"}, content=next(calls)))
    req = adapter.Request(prompt="Sample scene")
    generate = lambda: adapter.generate(generation_service(), None, req, tmp_path / "video", transport=transport)
    a, b = await asyncio.gather(generate(), generate())
    assert a.path != b.path and {a.path.read_bytes(), b.path.read_bytes()} == {b"first sample", b"second sample"}
    with pytest.raises(adapter.GenerationError, match="text page"):
        await generate()
    assert set(tmp_path.iterdir()) == {a.path, b.path}


async def test_generation_deadline_stops_an_unanswered_network_request(tmp_path):
    async def wait(_request):
        await asyncio.Future()

    transport = httpx.MockTransport(wait)
    with pytest.raises(adapter.GenerationTimeout):
        await asyncio.wait_for(adapter.generate(generation_service(.05), None, adapter.Request(prompt="Example"),
                                                tmp_path / "video", transport=transport), timeout=2)
    assert list(tmp_path.iterdir()) == []


async def test_clearing_memory_during_a_rewrite_cannot_restore_the_old_text(make_config, monkeypatch):
    from codedoctor.memory import digest

    d = Daemon(make_config())
    began, ended = asyncio.Event(), asyncio.Event()

    async def reply(*args, **kwargs):
        began.set()
        await ended.wait()
        return "<<about_user>>\nOld preference\n<<project>>\nOld project notes"

    monkeypatch.setattr(digest, "ask_model", reply)
    job = asyncio.create_task(digest.rewrite(d.s, [], choice={"endpoint": "fake"}, history="Old preference"))
    try:
        await asyncio.wait_for(began.wait(), 3)
        digest.forget_pending(d.s)
        ended.set()
        assert not await job
        assert digest.text(d.s) == ""
        assert datetime.fromisoformat(digest._state(d.s)["since"]).tzinfo == timezone.utc
    finally:
        ended.set()
        await d.stop()


def test_backup_preserves_same_second_archives_and_checks_all_files_before_restore(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "tools" / "codetools"))
    from plugins import files

    left, right, target, dest = (tmp_path / name for name in ("left", "right", "backups", "restore"))
    for folder in (left, right, dest):
        folder.mkdir()
    (left / "note.txt").write_bytes(b"left")
    (right / "note.txt").write_bytes(b"right")
    (left / "next.txt").write_bytes(b"another file")
    (dest / "note.txt").write_bytes(b"current version")
    data = {"folder": str(left), "to": str(target)}
    files.backup(data, target)
    files.backup(data, target)
    assert len(list(target.glob("*.zip"))) == 1
    files.backup({**data, "folder": str(right)}, target)
    files.backup_restore({**data, "folder": str(right), "dest": str(dest)}, tmp_path)
    assert (dest / "note.txt").read_bytes() == b"right"
    entry = files._backup_entries(target, data)
    (target / entry["next.txt"]["in"]).unlink()
    with pytest.raises(ValueError, match="找不到备份压缩包"):
        files.backup_restore({**data, "dest": str(dest)}, tmp_path)
    assert (dest / "note.txt").read_bytes() == b"right"
