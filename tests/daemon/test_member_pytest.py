"""Members run the tests on Lumen's own pytest and install nothing (agents/testrun.py). A real run, 2026-12-04: Claude Code
found no pytest in the project's Python, tried `pip install pytest` (no network) and in the end called the test functions
by hand - while Lumen's own Python has pytest. Engines are told in their rules, a missing pytest in a command's output
says where it is, and the test command Lumen proposes runs on python.exe, never the window's pythonw.exe."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

from codedoctor import claude_code, codex
from codedoctor.agents import testrun


def _conf(test_command=""):
    return SimpleNamespace(permissions=SimpleNamespace(test_command=test_command, write_files=True,
                                                       command_allowlist=()), code_data_class="internal")


def test_lumens_python_is_the_console_one(monkeypatch, tmp_path):
    (tmp_path / "python.exe").write_bytes(b"")
    (tmp_path / "pythonw.exe").write_bytes(b"")
    monkeypatch.setattr(sys, "executable", str(tmp_path / "pythonw.exe"))
    assert testrun.lumen_python() == (tmp_path / "python.exe").as_posix()
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "test_cart.py").write_text("def test_x():\n    pass\n", encoding="utf-8")
    assert testrun.detect(proj) == f"{(tmp_path / 'python.exe').as_posix()} -m pytest -q -p no:cacheprovider"


def test_lumens_own_python_has_pytest():
    """What the members are pointed at must really run pytest (the portable build keeps it: tools/make_portable.py)."""
    import subprocess

    out = subprocess.run([testrun.lumen_python(), "-m", "pytest", "--version"], capture_output=True, timeout=60)
    assert out.returncode == 0 and b"pytest" in out.stdout + out.stderr
    from tools import make_portable

    assert not "pytest==9".startswith(make_portable.TEST_ONLY) and "pytest-asyncio==1".startswith(make_portable.TEST_ONLY)


def test_every_engine_is_told_where_pytest_is_and_to_install_nothing(monkeypatch):
    text = testrun.how_to_test(_conf())
    assert f'"{testrun.lumen_python()}" -m pytest' in text and "Never install packages" in text
    assert "python -m pytest -q" in testrun.how_to_test(_conf("python -m pytest -q"))  # the project's own command first
    args = claude_code.argv(_conf(), "claude")
    assert text in args[args.index("--append-system-prompt") + 1]
    assert text in codex.prompt(_conf(), {"title": "t", "instructions": "fix it"})


async def test_a_team_member_played_by_an_engine_is_told_too(make_config):
    from codedoctor import engines
    from codedoctor.agents import team
    from codedoctor.agents.daemon import Daemon

    agents = [{"id": m, "role": team.BY_ID[m].role, "endpoint": "fake", "model": "m", "team": True,
               "tools": list(team.BY_ID[m].tools)} for m in ("lumen", "torch", "lantern")]
    d = Daemon(make_config({"m": [{"text": "x"}]}, agents=agents, permissions={"write_files": True}), poll_s=0.05)
    body = {"task_id": "task_x", "title": "t", "instructions": "x"}
    torch = await engines.team_setup(d.agents["torch"], body, "mcp__codedoctor__")
    lantern = await engines.team_setup(d.agents["lantern"], body, "mcp__codedoctor__")
    assert "Lumen's own Python has pytest" in torch["persona"]  # torch runs commands
    assert "pytest" not in lantern["persona"]  # lantern has no shell
    await d.s.aclose()


async def test_a_missing_pytest_in_a_command_says_where_it_is(make_config, project):
    from codedoctor.agents.tools import ToolContext, run_command
    from codedoctor.services import Services

    s = Services.open(make_config(permissions={"write_files": True}))
    try:
        ctx = ToolContext(services=s, agent_id="doctor", role="general", task_id="task_x", model={}, call_entry_id="jrn_x",
                          thread_id="th", known_agents={"doctor"})
        res = run_command(ctx, {"command": f'"{sys.executable}" -c "raise SystemExit(\'No module named pytest\')"'})
        assert "(Lumen) Running tests:" in res.content and testrun.lumen_python() in res.content
        ok = run_command(ctx, {"command": f'"{sys.executable}" -c "print(1)"'})
        assert "(Lumen)" not in ok.content
    finally:
        await s.aclose()
