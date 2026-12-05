"""A project set up before it had tests gets its test command when it gets tests (agents/testrun.command). The gap: a
project's test command was looked for only when it was set up, so one started empty never had its tests run by the
system, whatever tests the team or the user added later. Now, when the configuration names no command, the project's
tests are looked for whenever it matters and the command found is written into the file, as 设置's 检测 does; a
command the user set, or the tests they turned off, stay as they are."""

from __future__ import annotations

from pathlib import Path

from codedoctor import config as config_mod
from codedoctor.agents import testrun
from codedoctor.agents.daemon import Daemon
from codedoctor.agents.tools import TOOLS, ToolContext, execute


def _saved(project: Path, tmp_path: Path, **permissions) -> Path:
    raw = {"cd_schema": "cd.config.project/0",
           "project": {"name": "shop-demo", "root": str(project), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "none"}],
           "permissions": {"write_files": True, **permissions}}
    path = tmp_path / "shop-demo.toml"
    config_mod.save_raw(raw, path)
    return path


def ctx(d):
    return ToolContext(services=d.s, agent_id="doctor", role="worker", task_id="task_x", model={}, call_entry_id="jrn_x",
                       thread_id="thr_x", known_agents=set())


def _runs(d) -> list[dict]:
    return [e["data"] for e in d.s.journal.read(task_id="task_x") if e["type"] == "test_run"]


async def test_a_project_without_tests_gets_its_command_when_a_test_file_is_added(project, tmp_path):
    path = _saved(project, tmp_path)
    d = Daemon(config_mod.load(path))
    try:
        assert testrun.command(d.s) == ""  # nothing to run yet, and nothing written
        assert "test_command" not in config_mod.load_raw(path)["permissions"]
        execute(TOOLS["edit_file"], ctx(d), {"path": "README.md", "old": "Shop demo", "new": "Shop demo (fixed)"})
        assert _runs(d) == []  # still no tests: the system runs nothing and says nothing ran
        res = execute(TOOLS["create_file"], ctx(d), {"path": "tests/test_total.py",
                                                     "content": "def test_total():\n    assert 1 + 1 == 3\n"})
        assert res.ok
        saved = config_mod.load_raw(path)["permissions"]["test_command"]
        assert saved == f"{testrun.lumen_python()} -m pytest -q -p no:cacheprovider"  # written in, as 检测 does
        assert config_mod.load(path).permissions.test_command == saved
        run = _runs(d)[-1]
        assert "1 failed" in run["summary"] and run["open"] == ["tests/test_total.py::test_total"]
        # the project had no tests when this work began: the new failing test is a new one, not "failing before"
        assert run["baseline_failed"] == [] and run["regressions"] == []
        execute(TOOLS["edit_file"], ctx(d), {"path": "tests/test_total.py", "old": "== 3", "new": "== 2"})
        assert "1 passed" in _runs(d)[-1]["summary"]
    finally:
        await d.s.aclose()


async def test_a_command_the_user_set_is_never_changed(project, tmp_path):
    mine = 'python -c "print(\'1 passed in 0.01s\')"'
    path = _saved(project, tmp_path, test_command=mine)
    d = Daemon(config_mod.load(path))
    try:
        assert execute(TOOLS["create_file"], ctx(d), {"path": "tests/test_total.py", "content": "def test_x():\n    pass\n"}).ok
        assert config_mod.load_raw(path)["permissions"]["test_command"] == mine
        assert testrun.command(d.s) == mine and "1 passed" in _runs(d)[-1]["summary"]
    finally:
        await d.s.aclose()


async def test_tests_the_user_turned_off_stay_off(project, tmp_path):
    path = _saved(project, tmp_path, test_command="")
    d = Daemon(config_mod.load(path))
    try:
        assert execute(TOOLS["create_file"], ctx(d), {"path": "tests/test_total.py", "content": "def test_x():\n    pass\n"}).ok
        assert config_mod.load_raw(path)["permissions"]["test_command"] == "" and _runs(d) == []
    finally:
        await d.s.aclose()


def test_clearing_the_command_in_the_settings_turns_the_tests_off():
    """设置 → 代码: a cleared command is written as "" (off); a project that never had one keeps none (found later)."""
    from codedoctor.desktop.web_cfgpages import act_code

    raw = {"permissions": {"test_command": "pytest -q"}}
    act_code(raw, "code", {"test_command": ""})
    assert raw["permissions"]["test_command"] == ""
    raw = {"permissions": {}}
    act_code(raw, "code", {"test_command": ""})
    assert "test_command" not in raw["permissions"]
