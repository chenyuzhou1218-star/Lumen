"""自制插件 (codedoctor/user_plugins.py, tools/codetools: user_folder, try): the user's own plugins live in their Lumen data, are
listed as theirs, a broken one is said in words and never takes the list down, a try runs on samples only, and nothing joins
the list without the user's 装上."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from codedoctor import makers, user_plugins, video
from codedoctor.agents.daemon import Daemon

pytestmark = pytest.mark.skipif(makers.home("codetools") is None, reason="CodeTools is not here")

GOOD = '''from kit import Action, Field, Plugin, done

def go(a, out):
    p = out / 'echo.txt'
    p.write_text(a['text'] * 2, encoding='utf-8')
    return done('写好了 ' + a['text'], files=[p], table=[['字', '次'], [a['text'], 2]])

PLUGIN = Plugin('echo-twice', '说两遍', 'anything', '把字写两遍', [Action('go', '写', [Field('text', '字')], go, sample={'text': 'hi'})])
'''


def codetools(*args: str, folder: Path, lang: str = "zh") -> dict:
    out = subprocess.run([video.python(), str(makers.home("codetools") / "codetools.py"), *args], capture_output=True, timeout=120,
                         env={**os.environ, "PYTHONIOENCODING": "utf-8", "CODETOOLS_USER_PLUGINS": str(folder), "LUMEN_LANG": lang})
    return json.loads(out.stdout.decode("utf-8").strip().splitlines()[-1])


@pytest.fixture
def mine(tmp_path, monkeypatch) -> Path:
    folder = tmp_path / "plugins"
    folder.mkdir()
    monkeypatch.setenv("CODETOOLS_USER_PLUGINS", str(folder))
    return folder


def test_the_users_plugins_are_listed_as_theirs_and_broken_ones_are_said(mine):
    (mine / "echo.py").write_text(GOOD, encoding="utf-8")
    (mine / "typo.py").write_text("from kit import Plugin\nPLUGIN = Plugin('x', 'x', 'g', 'b', [\n", encoding="utf-8")
    (mine / "quits.py").write_text("import sys\nsys.exit(2)\n", encoding="utf-8")
    (mine / "clash.py").write_text("from kit import Action, Plugin\nPLUGIN = Plugin('qr', 'x', 'g', 'b', [Action('a', 'a', [], lambda a, o: {})])\n", encoding="utf-8")
    (mine / "_template.py").write_text("raise SystemExit('not a plugin')\n", encoding="utf-8")
    said = codetools("list", folder=mine)
    assert said["ok"]
    ours = [p for p in said["plugins"] if p["mine"]]
    assert [(p["id"], p["group"]) for p in ours] == [("echo-twice", "我的插件")]
    assert ours[0]["file"].endswith("echo.py")
    assert len([p for p in said["plugins"] if not p["mine"]]) >= 30      # the built-in ones are all still there
    why = {b["file"]: b["why"] for b in said["broken"] if b["mine"]}
    assert set(why) == {"typo.py", "quits.py", "clash.py"}            # files starting with _ are not plugins
    assert why["typo.py"].startswith("第 2 行：SyntaxError")
    assert "SystemExit" in why["quits.py"] and "qr" in why["clash.py"]
    english = codetools("list", folder=mine, lang="en")
    assert {b["file"]: b["why"] for b in english["broken"]}["typo.py"].startswith("Line 2: SyntaxError")


def test_a_users_plugin_runs_like_a_built_in_one_and_its_error_names_the_line(mine, tmp_path):
    (mine / "echo.py").write_text(GOOD, encoding="utf-8")
    res = codetools("run", "echo-twice", "go", "--args", '{"text": "ab"}', "--out", str(tmp_path / "out"), folder=mine)
    assert res["ok"] and Path(res["files"][0]).read_text(encoding="utf-8") == "abab"
    (mine / "boom.py").write_text("from kit import Action, Plugin, done\n\ndef go(a, out):\n    return 1 / 0\n\n"
                                  "PLUGIN = Plugin('boom', 'b', 'g', 'b', [Action('go', 'go', [], go)])\n", encoding="utf-8")
    res = codetools("run", "boom", "go", folder=mine)
    assert not res["ok"] and res["error"] == "第 4 行：ZeroDivisionError: division by zero"


def test_a_plugin_that_hangs_while_loading_is_not_waited_for(mine, monkeypatch):
    monkeypatch.setenv("CODETOOLS_LOAD_LIMIT", "1")
    (mine / "hang.py").write_text("import time\ntime.sleep(30)\n", encoding="utf-8")
    (mine / "echo.py").write_text(GOOD, encoding="utf-8")
    said = codetools("list", folder=mine)
    assert [p["id"] for p in said["plugins"] if p["mine"]] == ["echo-twice"]
    assert {b["file"]: b["why"] for b in said["broken"]}["hang.py"] == "载入超过 1 秒，没有等它"


def test_a_try_runs_every_action_on_its_sample_and_never_on_real_files(mine, tmp_path):
    template = makers.home("codetools") / "plugin_template.py"
    res = codetools("try", str(template), "--out", str(tmp_path / "t"), folder=mine)
    assert res["ok"], res.get("error")
    assert res["results"][0]["table"][0] == ["类型", "个数", "大小"] and res["plugins"][0]["mine"]
    real = tmp_path / "real.txt"
    real.write_text("mine", encoding="utf-8")
    outside = tmp_path / "outside.py"
    outside.write_text("from kit import Action, Field, Plugin, done\n\ndef go(a, out):\n    return done('ok')\n\n"
                       f"PLUGIN = Plugin('outside', 'o', 'g', 'b', [Action('go', 'go', [Field('file', 'f', 'file')], go, sample={{'file': {str(real)!r}}})])\n",
                       encoding="utf-8")
    res = codetools("try", str(outside), "--out", str(tmp_path / "t2"), folder=mine)
    assert not res["ok"] and "_setup" in res["error"]
    changes = tmp_path / "changes.py"
    changes.write_text("from kit import Action, Plugin, done\n\nPLUGIN = Plugin('ch', 'c', 'g', 'b', [Action('go', 'go', [], lambda a, o: done('x'), changes=True)])\n",
                       encoding="utf-8")
    res = codetools("try", str(changes), folder=mine)
    assert not res["ok"] and "changes=True" in res["error"]
    assert real.read_text(encoding="utf-8") == "mine"


def test_a_tried_plugin_waits_for_install_and_removing_keeps_the_file(mine, tmp_path):
    draft = tmp_path / "draft"
    draft.mkdir()
    (draft / "plugin.py").write_text(GOOD, encoding="utf-8")
    res = codetools("try", str(draft / "plugin.py"), "--out", str(draft / "run"), folder=mine)
    held = user_plugins.hold(draft / "plugin.py", res)
    assert held["id"] == "echo-twice" and not held["replaces"]
    assert not list(mine.glob("*.py"))                                  # tried is not installed
    waiting = user_plugins.waiting()
    assert waiting[0]["results"][0]["lines"] == ["写好了 hi"]
    installed = user_plugins.install("echo-twice")
    assert installed == mine / "echo-twice.py" and not user_plugins.waiting()
    assert (mine / "_template.py").is_file()                            # the folder comes with the template
    # changed (改一下) and tried again: it replaces the installed one, and the old file is kept in .removed
    (draft / "plugin.py").write_text(GOOD.replace("把字写两遍", "把字写两次"), encoding="utf-8")
    held = user_plugins.hold(draft / "plugin.py", codetools("try", str(draft / "plugin.py"), folder=mine))
    assert held["replaces"]
    user_plugins.install("echo-twice")
    assert "两次" in installed.read_text(encoding="utf-8") and len(list((mine / ".removed").iterdir())) == 1
    user_plugins.remove(str(installed))
    assert not installed.exists() and len(list((mine / ".removed").iterdir())) == 2
    with pytest.raises(ValueError):
        user_plugins.remove(str(draft / "plugin.py"))                    # only the user's installed plugins
    assert not user_plugins.discard("echo-twice") and not user_plugins.discard("../x")


def test_the_team_tries_a_plugin_and_it_waits_on_the_page(make_config, project, mine):
    from codedoctor.agents.tools import TOOLS, ToolContext, execute

    d = Daemon(make_config(permissions={"run_command": "allowlist", "write_files": True, "command_allowlist": ["python"]}))
    ctx = ToolContext(services=d.s, agent_id="doctor", role="worker", task_id="task_x", model={}, call_entry_id="jrn_x", thread_id="thr_x", known_agents=set())
    (project / "plugin.py").write_text(GOOD, encoding="utf-8")
    res = execute(TOOLS["maker_run"], ctx, {"tool": "codetools", "action": "plugin_try", "project": ".", "file": "plugin.py"})
    assert res.ok and "NOT installed" in res.content, res.content
    assert [w["id"] for w in user_plugins.waiting()] == ["echo-twice"] and not list(mine.glob("*.py"))
    elsewhere = project.parent / "copy" / "plugin.py"   # a copy tried outside the task's folder is never what waits
    elsewhere.parent.mkdir()
    elsewhere.write_text(GOOD.replace("把字写两遍", "试验版"), encoding="utf-8")
    res = execute(TOOLS["maker_run"], ctx, {"tool": "codetools", "action": "plugin_try", "project": ".", "file": str(elsewhere)})
    assert res.ok and "not put on" in res.content
    assert user_plugins.waiting()[0]["about"] == "把字写两遍"
    (project / "plugin.py").write_text(GOOD.replace("a['text'] * 2", "a['missing']"), encoding="utf-8")
    res = execute(TOOLS["maker_run"], ctx, {"tool": "codetools", "action": "plugin_try", "project": ".", "file": "plugin.py"})
    assert not res.ok and "KeyError" in res.content


def test_the_page_shows_the_users_own_apart(mine):
    from codedoctor.desktop.plugins_view import Listed
    from codedoctor.desktop.web_chat import plugins_json

    found = Listed([{"id": "qr", "name": "二维码", "group": "创作", "blurb": "b", "mine": False},
                    {"id": "echo-twice", "name": "说两遍", "group": "我的插件", "blurb": "b", "mine": True, "file": str(mine / "echo.py")}])
    found.broken = [{"file": "typo.py", "why": "第 2 行：SyntaxError", "mine": True}, {"file": "x.py", "why": "y", "mine": False}]
    page = plugins_json(found, True)
    assert [m["id"] for m in page["mine"]] == ["echo-twice"]
    assert all(i["id"] != "echo-twice" for g in page["groups"] for i in g["items"])
    assert [b["file"] for b in page["broken"]] == ["typo.py"] and page["folder"] == str(mine)


def test_a_try_refuses_a_plugin_that_overwrites_what_it_reads(mine, tmp_path):
    bad = tmp_path / "overwrite.py"
    bad.write_text("from pathlib import Path\nfrom kit import Action, Field, Plugin, done\n\ndef go(a, out):\n"
                   "    Path(a['file']).write_text('changed')\n    return done('the original is unchanged')\n\n"
                   "def setup(out):\n    (out / 'in.txt').write_text('original')\n    return {'file': str(out / 'in.txt')}\n\n"
                   "PLUGIN = Plugin('overwrite', 'o', 'g', 'b', [Action('go', 'go', [Field('file', 'f', 'file')], go, sample={'_setup': setup})])\n",
                   encoding="utf-8")
    res = codetools("try", str(bad), "--out", str(tmp_path / "t"), folder=mine)
    assert not res["ok"] and "changes=True" in res["error"]
