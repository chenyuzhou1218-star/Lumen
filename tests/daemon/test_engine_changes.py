"""What an engine changed (codedoctor/engine_changes.py). A real run, 2026-12-04: Claude Code fixed cart.py and added a test,
and `show` said "changes": [], tests "还没有修改", runs 0, while `undo` said it would undo 0 files and then put back 2.
Now the scans around every engine run record its changes as the team's own edits are recorded, and the system runs
the tests after them. A stand-in `claude` (a small script streaming the same events) and stand-in engines do the work."""

from __future__ import annotations

import asyncio
import sys
import textwrap
from types import SimpleNamespace

import pytest

from codedoctor import claude_code, engine_changes, engines, ids, interface, workspace
from codedoctor.agents.daemon import Daemon
from codedoctor.agents.runtime import Usage

# Writes server/shop.py from its shell (a step that names no file, as `python fix.py` or `sed -i` would) and creates a
# test with Write: both must be on the list.
FAKE = textwrap.dedent('''
    import json, sys, pathlib
    sys.stdin.read()
    def emit(e): print(json.dumps(e), flush=True)
    emit({"type": "system", "subtype": "init", "model": "stand-in"})
    shop = pathlib.Path("server/shop.py")
    emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash",
          "input": {"command": "python fix.py"}}]}})
    shop.write_text(shop.read_text() + "\\n# fixed by claude\\n", encoding="utf-8")
    emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t1", "content": "ok"}]}})
    test = pathlib.Path("tests/test_total.py")
    test.parent.mkdir(exist_ok=True)
    test.write_text("def test_total():\\n    assert True\\n", encoding="utf-8")
    emit({"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t2", "name": "Write",
          "input": {"file_path": str(test.resolve()), "content": "..."}}]}})
    emit({"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": "t2", "content": "ok"}]}})
    emit({"type": "result", "subtype": "success", "is_error": False, "result": "Fixed the total.\\nSTATUS: DONE",
          "num_turns": 3, "usage": {"input_tokens": 10, "output_tokens": 5}})
''')

PASSING = f'"{sys.executable}" -c "print(\'PASSED tests/test_total.py::test_total\'); print(\'1 passed in 0.01s\')"'


@pytest.fixture
def fake_claude(tmp_path, monkeypatch):
    script = tmp_path / "fake_claude_writes.py"
    script.write_text(FAKE, encoding="utf-8")
    real = claude_code.argv

    def argv(conf, exe, mcp_config=None, model=None, effort=None, **kw):
        return [sys.executable, str(script), *real(conf, exe, mcp_config, model, effort, **kw)[1:]]
    monkeypatch.setattr(claude_code, "argv", argv)
    monkeypatch.setattr(claude_code, "executable", lambda: "claude")


async def test_show_lists_what_claude_code_changed_and_undo_says_the_same_number(make_config, project, fake_claude):
    cfg = make_config(permissions={"write_files": True, "test_command": PASSING})
    d = Daemon(cfg, poll_s=0.05)
    await d.start()
    try:
        sub = d.submit_task("doctor", "fix the total", "The cart total is wrong", engine="claude_code")
        report = await asyncio.wait_for(d.wait_for_report(sub["task_id"]), 30)
        assert report["body"]["outcome"] == "done"
        assert "系统跑了测试" in report["body"]["summary"] and "1 passed" in report["body"]["summary"]
        r = interface.result(d.s, sub["task_id"])
        assert [(c["path"], c["added"], c["removed"], c["by"]) for c in r["changes"]] == [
            ("server/shop.py", 2, 0, ["doctor"]), ("tests/test_total.py", 2, 0, ["doctor"])], r["changes"]
        assert r["tests"]["runs"] == 1 and r["tests"]["level"] == "green", r["tests"]
        # the window's 详细 reads the same list
        from codedoctor.desktop import web_details

        card = web_details._changes(SimpleNamespace(s=d.s), sub["task_id"])
        assert [row["cells"][0]["text"] for row in card["rows"]] == ["server/shop.py", "tests/test_total.py"]
        assert "1 次" in card["note"]
        out = workspace.revert(d.s, sub["task_id"])
        assert out["restored"] == ["server/shop.py"] and out["removed"] == ["tests/test_total.py"] and not out["skipped"]
        assert len(out["restored"]) + len(out["removed"]) == len(r["changes"])
        assert "# fixed by claude" not in (project / "server/shop.py").read_text(encoding="utf-8")
    finally:
        await d.halt()


async def test_without_a_test_command_the_changes_are_still_listed(make_config, project, fake_claude):
    d = Daemon(make_config(permissions={"write_files": True}), poll_s=0.05)
    await d.start()
    try:
        sub = d.submit_task("doctor", "fix", "The cart total is wrong", engine="claude_code")
        await asyncio.wait_for(d.wait_for_report(sub["task_id"]), 30)
        r = interface.result(d.s, sub["task_id"])
        assert [c["path"] for c in r["changes"]] == ["server/shop.py", "tests/test_total.py"]
        assert r["tests"]["runs"] == 0 and r["tests"]["verdict"] == "还没有跑过测试"
    finally:
        await d.halt()


def _team_config(make_config):
    from codedoctor.agents import team

    agents = [{"id": m, "role": team.BY_ID[m].role, "endpoint": "fake", "model": "m", "team": True,
               "tools": list(team.BY_ID[m].tools)} for m in ("lumen", "spark", "lantern")]
    return make_config({"m": [{"text": "x"}]}, agents=agents, permissions={"write_files": True, "test_command": PASSING})


async def test_team_members_played_by_engines_each_get_their_own_changes(make_config, project, monkeypatch):
    """Lumen (who only reads) runs while its members work: their changes are not his. Two members writing at the same time
    keep the files their own steps name; one alone keeps whatever changed, its shell's writes too; a file the team's own
    edit_file wrote meanwhile is that tool's record, not counted again."""
    from codedoctor.agents import tools_edit

    gate = {"lumen": asyncio.Event(), "spark": asyncio.Event(), "lantern": asyncio.Event()}

    def fake(name):
        async def run(rt, msg, body):
            if rt.id == "lumen":
                await gate["lumen"].wait()
            elif rt.id == "spark":  # writes a.py with an Edit step, while lantern writes b.py
                (project / "a.py").write_text("a = 1\n", encoding="utf-8")
                rt.s.journal.append(rt.id, "tool_call", {"tool": "claude_code", "arguments": {"tool": "Edit", "path": "a.py"}},
                                    task_id=body["task_id"])
                gate["spark"].set()
                await gate["lantern"].wait()
            elif body.get("alone"):  # lantern on its own: a file written from its shell, named by no step
                (project / "c.py").write_text("c = 3\n", encoding="utf-8")
                tools_edit._write(project / "d.py", "d = 4\n")  # the team's edit_file, meanwhile
            else:
                await gate["spark"].wait()
                (project / "b.py").write_text("b = 2\n", encoding="utf-8")
                rt.s.journal.append(rt.id, "tool_call", {"tool": "codex", "arguments": {"tool": "Write", "path": "b.py"}},
                                    task_id=body["task_id"])
                gate["lantern"].set()
            return "done", f"done by {rt.id}", {"evidence": [], "claims": [], "usage": Usage()}
        return SimpleNamespace(run=run)

    monkeypatch.setattr(engines, "get", fake)
    d = Daemon(_team_config(make_config), poll_s=0.05)

    def task(agent, parent=None):
        tid = ids.new_id("task")
        d.agents[agent]._begin_task({"from": "user", "thread_id": "th", "id": ids.new_id("msg")},
                                    {"task_id": tid, "title": "t", "parent_task_id": parent})
        return tid

    root = task("lumen")
    jobs = {m: task(m, root) for m in ("spark", "lantern")}

    def body(tid, **kw):
        return {"task_id": tid, "title": "t", "instructions": "x", "engine": "claude_code", **kw}

    lead = asyncio.ensure_future(d.agents["lumen"]._engine_run({"from": "user"}, body(root)))
    await asyncio.sleep(0.2)
    spark, lantern = await asyncio.gather(d.agents["spark"]._engine_run({"from": "lumen"}, body(jobs["spark"])),
                                          d.agents["lantern"]._engine_run({"from": "lumen"}, body(jobs["lantern"])))
    gate["lumen"].set()
    await lead

    def changed(tid):
        return [e["data"]["path"] for e in d.s.journal.read(task_id=tid) if e["type"] == "file_changed"]

    assert changed(jobs["spark"]) == ["a.py"] and changed(jobs["lantern"]) == ["b.py"] and changed(root) == []
    assert "系统跑了测试" in spark[1] and "系统跑了测试" in lantern[1]
    alone = task("lantern", root)
    await d.agents["lantern"]._engine_run({"from": "lumen"}, body(alone, alone=True))
    assert changed(alone) == ["c.py"]
    r = interface.result(d.s, root)
    assert {c["path"]: c["by"] for c in r["changes"]} == {"a.py": ["spark"], "b.py": ["lantern"], "c.py": ["lantern"]}
    assert r["tests"]["runs"] == 3
    await d.s.aclose()


def test_who_may_write():
    def rt(team, tools, write=True):
        return SimpleNamespace(cfg=SimpleNamespace(team=team, tools=tools),
                               s=SimpleNamespace(config=SimpleNamespace(permissions=SimpleNamespace(write_files=write))))
    assert not engine_changes.may_write(rt(True, ("read_file", "ask_team")))  # Lumen only reads and hands out work
    assert engine_changes.may_write(rt(True, ("read_file", "edit_file")))
    assert engine_changes.may_write(rt(True, ("read_file", "run_command"), write=False))  # a shell can write
    assert engine_changes.may_write(rt(False, ()))  # outside the team an engine always has a shell


def test_a_blob_put_at_the_same_moment_by_another_thread_is_not_an_error(tmp_path, monkeypatch):
    """Windows refuses os.replace onto a file another thread is putting at that moment: two engine runs scanning one
    project put the same contents at once."""
    import os

    from codedoctor.store.blobs import BlobStore

    store = BlobStore(tmp_path / "blobs")
    real = os.replace

    def racing(src, dst):
        real(src, dst)  # the other thread got there first ...
        raise PermissionError(5, "拒绝访问。")  # ... and this one is refused

    monkeypatch.setattr(os, "replace", racing)
    digest = store.put(b"same bytes")
    assert store.get(digest) == b"same bytes" and not list((tmp_path / "blobs").rglob(".tmp-*"))


async def test_an_engine_that_adds_the_first_tests_gives_the_project_its_test_command(project, tmp_path, fake_claude):
    """The project had no tests when it was set up; Claude Code adds tests/test_total.py: the command is found and written
    into the configuration, and the system runs it after the engine's change."""
    from codedoctor import config as config_mod
    from codedoctor.agents import testrun

    raw = {"cd_schema": "cd.config.project/0",
           "project": {"name": "shop-demo", "root": str(project), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "none"}],
           "permissions": {"write_files": True}}
    path = tmp_path / "shop-demo.toml"
    config_mod.save_raw(raw, path)
    d = Daemon(config_mod.load(path), poll_s=0.05)
    await d.start()
    try:
        sub = d.submit_task("doctor", "fix", "The cart total is wrong", engine="claude_code")
        report = await asyncio.wait_for(d.wait_for_report(sub["task_id"]), 60)
        assert config_mod.load_raw(path)["permissions"]["test_command"] == \
            f"{testrun.lumen_python()} -m pytest -q -p no:cacheprovider"
        r = interface.result(d.s, sub["task_id"])
        assert r["tests"]["runs"] == 1 and r["tests"]["level"] == "green", r["tests"]
        assert "1 passed" in report["body"]["summary"]
    finally:
        await d.halt()
