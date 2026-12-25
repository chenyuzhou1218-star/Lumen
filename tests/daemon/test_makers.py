"""The making tools (codedoctor/makers.py and tools/<id>): what can be checked without a model, Blender or a browser."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

import pytest

from codedoctor import makers, video
from codedoctor.agents.daemon import Daemon

def have(tool: str) -> bool:
    # Where Lumen itself looks (code-doctor/tools or the folder beside it), not one fixed folder: these
    # tests were skipped on every run once the tools moved into code-doctor/tools.
    return makers.home(tool) is not None


def run(tool: str, *args: str, cwd=None) -> dict:
    out = subprocess.run([video.python(), str(makers.home(tool) / f"{tool}.py"), *args], capture_output=True, cwd=cwd, env={"PYTHONIOENCODING": "utf-8", **__import__("os").environ})
    return json.loads(out.stdout.decode("utf-8").strip().splitlines()[-1])


def test_every_maker_can_be_called_in():
    assert set(makers.IDS) <= set(video.TOOLSETS)


@pytest.mark.parametrize("tool", makers.IDS)
def test_a_message_can_call_in_each_tool(make_config, project, tool):
    """The list of allowed tools also stands in the message schema: a window that offers @CodeSound once only said 提交失败."""
    if makers.home(tool) is None:
        pytest.skip("not here")
    d = Daemon(make_config(permissions={"run_command": "allowlist", "write_files": True, "command_allowlist": ["python"]}))
    task = d.submit_task("doctor", "make", "make something", tools=[tool])["task_id"]
    assert set(makers.NAMES) <= set(d.agents["doctor"]._task_tools(task))
    plain = d.submit_task("doctor", "fix", "the cart total is wrong")["task_id"]
    assert not set(makers.NAMES) & set(d.agents["doctor"]._task_tools(plain))


@pytest.mark.skipif(not have("codetools"), reason="CodeTools is not here")
def test_every_plugin_runs_on_its_sample():
    res = run("codetools", "check")
    assert res["ok"], res.get("error")
    assert res["plugins"] >= 30


@pytest.mark.skipif(not have("codetools"), reason="CodeTools is not here")
def test_a_plugin_runs_through_the_bridge_and_stays_in_the_project(make_config, project):
    from codedoctor.agents.tools import TOOLS, ToolContext, execute

    d = Daemon(make_config(permissions={"run_command": "allowlist", "write_files": True, "command_allowlist": ["python"]}))
    ctx = ToolContext(services=d.s, agent_id="doctor", role="worker", task_id="task_x", model={}, call_entry_id="jrn_x", thread_id="thr_x", known_agents=set())
    res = execute(TOOLS["maker_run"], ctx, {"tool": "codetools", "action": "plugin", "project": "made", "plugin": "qr", "plugin_action": "make", "args": {"text": "hello"}})
    assert res.ok and res.images, res.content
    # A folder outside the project may be read: since 2026-11-14 agents work anywhere the user can name (outside.py),
    # and the 批准方式 guards changes. What stays in the project is the result: it is written under `project`.
    before = sorted(p.name for p in project.parent.iterdir())
    res = execute(TOOLS["maker_run"], ctx, {"tool": "codetools", "action": "plugin", "project": "made", "plugin": "disk", "plugin_action": "map", "args": {"folder": "../.."}})
    assert res.ok and res.images, res.content
    assert (project / "made").is_dir() and not (project / "made" / ".plugin_args.json").exists()
    assert sorted(p.name for p in project.parent.iterdir()) == before  # nothing written beside the project


@pytest.mark.skipif(not have("codefilm"), reason="CodeFilm is not here")
def test_a_sentence_becomes_a_storyboard_without_invented_words(tmp_path):
    res = run("codefilm", "plan", str(tmp_path / "f"), "--idea", "做一个30秒的古风宣传片《山河》")
    assert res["ok"] and res["style"] == "古风" and res["seconds"] == 30
    film = json.loads((tmp_path / "f" / "film.json").read_text(encoding="utf-8"))
    assert film["title"] == "山河" and all(not s["say"] for s in film["shots"]) and res["warnings"]
    assert run("codefilm", "check", str(tmp_path / "f"))["ok"]


def test_a_log_reader_never_gets_start_or_stop():
    lab = makers.MAKERS["codelab"]
    assert lab.runs == ("report",)  # a page about a log; the training jobs stay the user's own
    assert not {"start", "stop", "run"} & set(lab.reads + lab.runs + makers.RUN_ACTIONS) - {"run"}
    assert not makers.needs_running(["codelab"])  # reading a log asks for nothing


@pytest.mark.skipif(not have("codesound"), reason="CodeSound is not here")
def test_a_short_song_renders_and_is_measured(tmp_path):
    folder = tmp_path / "song"
    assert run("codesound", "init", str(folder))["ok"]
    (folder / "song.py").write_text("import cs\ncs.song(tempo=120, key='C major')\np = cs.track('piano')\nwith cs.section('a', 2):\n    p.tune('1 2 3 5 | 5:4')\n", encoding="utf-8")
    res = run("codesound", "render", str(folder))
    assert res["ok"], res
    assert (folder / "out" / "latest.wav").stat().st_size > 10000
    assert res["measured"]["seconds"] > 4
    assert (folder / "out" / "latest.png").is_file()


@pytest.mark.skipif(not have("codesound"), reason="CodeSound is not here")
def test_a_bar_that_does_not_add_up_is_reported(tmp_path):
    folder = tmp_path / "song"
    run("codesound", "init", str(folder))
    (folder / "song.py").write_text("import cs\ncs.song()\np = cs.track('piano')\nwith cs.section('a', 2):\n    p.tune('1 2 3 | 5:4')\n", encoding="utf-8")
    assert any("3 拍" in w for w in run("codesound", "score", str(folder))["warnings"])


@pytest.mark.skipif(not have("codepage"), reason="CodePage is not here")
def test_a_page_builds_from_data_alone(tmp_path):
    folder = tmp_path / "site"
    assert run("codepage", "init", str(folder))["ok"]
    page = json.loads((folder / "page.json").read_text(encoding="utf-8"))
    page["blocks"] = [{"id": "a", "type": "search-pill", "values": {"hint": "找<东西>"}}, {"id": "b", "type": "row2", "children": [[{"id": "c", "type": "heading"}], []]}]
    (folder / "page.json").write_text(json.dumps(page, ensure_ascii=False), encoding="utf-8")
    assert run("codepage", "build", str(folder))["ok"]
    html = (folder / "out" / "index.html").read_text(encoding="utf-8")
    assert "找&lt;东西&gt;" in html and "cp-row-2" in html and "data-node" not in html


@pytest.mark.skipif(not have("codedata"), reason="CodeData is not here")
def test_data_is_looked_at_and_the_numbers_repeat(tmp_path):
    folder = tmp_path / "sales"
    assert run("codedata", "init", str(folder))["ok"]
    (folder / "data.csv").write_text("地区,销售额\n华东,10\n华北,5\n华东,3\n华东,3\n", encoding="utf-8")
    assert any("一模一样" in w for w in run("codedata", "look", str(folder))["files"][0]["warnings"])
    (folder / "analysis.py").write_text("import cd\nt = cd.read('data.csv')\nby = t.group('地区', sum='销售额')\ncd.say('合计', evidence=by)\ncd.table(by)\n", encoding="utf-8")
    assert run("codedata", "run", str(folder))["ok"]
    assert "16" in (folder / "out" / "report.html").read_text(encoding="utf-8")
    assert run("codedata", "recheck", str(folder))["ok"]


@pytest.mark.skipif(not have("codelab"), reason="CodeLab is not here")
def test_a_log_is_read_and_nan_is_called_out(tmp_path):
    log = tmp_path / "train.log"
    log.write_text("\n".join(f"step {i}/100 loss: {1 / (i + 1):.4f}" for i in range(50)) + "\nstep 50/100 loss: nan\n", encoding="utf-8")
    res = run("codelab", "watch", str(log), cwd=tmp_path)
    assert res["ok"] and res["progress_percent"] == 50.0
    assert any("NaN" in w for w in res["warnings"])


def _bridge(make_config):
    from codedoctor.agents.tools import TOOLS, ToolContext, execute

    d = Daemon(make_config(permissions={"run_command": "allowlist", "write_files": True, "command_allowlist": ["python"]}))
    ctx = ToolContext(services=d.s, agent_id="doctor", role="worker", task_id="task_x", model={}, call_entry_id="jrn_x", thread_id="thr_x", known_agents=set())
    return lambda **a: execute(TOOLS["maker_run"], ctx, a)


@pytest.mark.skipif(not have("codedata"), reason="CodeData is not here")
def test_a_table_written_as_text_becomes_a_real_excel_file(make_config, project):
    """CodeTools' 做 Excel moved into CodeData (2026-12-20): numbers, money and dates are values; formulas keep their worked-out values."""
    import zipfile

    run = _bridge(make_config)
    res = run(tool="codedata", action="xlsx", project="sheets", args={"name": "报价单", "text": "项目|数量|单价|小计\n设计|2|¥800|=B2*C2\n合计|||=SUM(D2:D2)"})
    assert res.ok, res.content
    sheet = zipfile.ZipFile(project / "sheets" / "报价单.xlsx").read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert '<f>B2*C2</f><v>1600</v>' in sheet and '<f>SUM(D2:D2)</f><v>1600</v>' in sheet and 'state="frozen"' in sheet
    assert not list((project / "sheets").glob(".*"))  # the text handed over is not left behind
    assert not run(tool="codedata", action="xlsx", project="sheets", args={}).ok


@pytest.mark.skipif(not have("codepdf"), reason="CodePDF is not here")
def test_a_pdf_gives_its_text_and_its_pages_as_pictures(make_config, project):
    """CodeTools' PDF 工具 moved into CodePDF (2026-12-20): text and pictures join images, merge, split ..."""
    from PIL import Image

    Image.new("RGB", (400, 300), "white").save(project / "page.png")
    run = _bridge(make_config)
    assert run(tool="codepdf", action="run", project="pdf", plugin="images", args={"files": ["page.png"], "size": "A4"}).ok
    made = next((project / "pdf").glob("*.pdf"))
    res = run(tool="codepdf", action="run", project="pdf", plugin="text", args={"file": f"pdf/{made.name}"})
    assert res.ok and "OCR" in res.content, res.content  # a picture has no text layer: said, not made up
    res = run(tool="codepdf", action="run", project="pdf", plugin="pictures", args={"file": f"pdf/{made.name}", "dpi": 72})
    assert res.ok, res.content
    assert len(list((project / "pdf").glob("*-pages/page_001.png"))) == 1


@pytest.mark.skipif(not have("codefilm") or sys.platform != "win32", reason="CodeFilm and Windows' voices are not here")
def test_text_is_read_aloud_with_subtitles_timed_to_the_speech(make_config, project):
    """CodeTools' 配音 moved into CodeFilm (2026-12-20): offline Windows voices, one take a sentence."""
    run = _bridge(make_config)
    res = run(tool="codefilm", action="voice", project="voice", args={"text": "你好。今天天气很好！", "sentences": True, "mp3": False})
    assert res.ok, res.content
    assert (project / "voice" / "voice.wav").stat().st_size > 1000
    assert (project / "voice" / "voice.srt").read_text(encoding="utf-8").count("-->") == 2
    assert not run(tool="codefilm", action="voice", project="voice", args={"text": "x", "voice": "No Such Voice"}).ok


# --- the way a model goes: maker_read and maker_run, from an empty folder to a finished thing (2026-12-24) ---------------------

def hands(make_config):
    from codedoctor.agents.tools import TOOLS, ToolContext, execute

    d = Daemon(make_config(permissions={"run_command": "allowlist", "write_files": True, "command_allowlist": ["python"]}))
    ctx = ToolContext(services=d.s, agent_id="doctor", role="worker", task_id="task_x", model={}, call_entry_id="jrn_x", thread_id="thr_x", known_agents=set())

    def go(name, **args):
        res = execute(TOOLS[name], ctx, args)
        assert res.ok, res.content[:1500]
        return res, json.loads(res.content[res.content.index("{"):]) if "{" in res.content and res.content.rstrip().endswith("}") else {}
    return go


WALKS = {
    "codesound": [("maker_run", dict(action="new", project="song", args={"style": "芯片", "seconds": 8, "seed": 2, "level": "平台"})), ("maker_read", dict(action="score", project="song")),
                  ("maker_run", dict(action="render", project="song", quality="check")), ("maker_run", dict(action="midi", project="song"))],
    "codepage": [("maker_run", dict(action="init", project="shop", args={"template": "餐厅小店"})), ("maker_read", dict(action="check", project="shop")), ("maker_run", dict(action="build", project="shop", args={"site": True}))],
    "codegame": [("maker_run", dict(action="init", project="game", args={"kind": "跳台"})), ("maker_read", dict(action="check", project="game")),
                 ("maker_run", dict(action="play", project="game", steps='[{"keys": ["KeyW"], "seconds": 0.4, "look": "a"}]', args={"phone": True}))],
    "codedeck": [("maker_run", dict(action="init", project="talk")), ("maker_run", dict(action="build", project="talk"))],
    "codedata": [("maker_run", dict(action="auto", project="data", args={"file": "orders.csv", "value": "金额", "by": ["城市"]})), ("maker_run", dict(action="recheck", project="data"))],
    "codelab": [("maker_run", dict(action="report", project="runs", file="train.log", args={"title": "第一次"}))],
}
MADE = {"codesound": ["song/out/latest.wav", "song/out/song.mid"], "codepage": ["shop/out/site.zip", "shop/out/phone.png"], "codegame": ["game/out/play_a.png"],
        "codedeck": ["talk/out/deck.pptx", "talk/out/deck.pdf", "talk/out/page_01.png"], "codedata": ["data/out/report.pdf", "data/out/report.png"], "codelab": []}


@pytest.mark.parametrize("tool", sorted(WALKS))
def test_each_tool_makes_something_the_way_a_model_uses_it(make_config, project, tool):
    if not have(tool):
        pytest.skip(f"{tool} is not here")
    if tool == "codedata":
        (project / "data").mkdir()
        (project / "data" / "project.json").write_text(json.dumps({"name": "data", "script": "analysis.py"}), encoding="utf-8")
        (project / "data" / "orders.csv").write_text("日期,城市,金额\n" + "\n".join(f"2026-0{1 + i % 9}-1{i % 9},{'北京上海广州深圳'[i % 4 * 2:i % 4 * 2 + 2]},{100 + i * 7}" for i in range(60)), encoding="utf-8")
    if tool == "codelab":
        (project / "train.log").write_text("\n".join(f"step {i} loss {2.5 / (1 + i * .05):.4f}" for i in range(60)), encoding="utf-8")
    go = hands(make_config)
    go("maker_read", tool=tool, action="schema")
    seen = 0
    for name, args in WALKS[tool]:
        res, _ = go(name, tool=tool, **args)
        seen += len(res.images)
    for made in MADE[tool]:
        assert (project / made).is_file(), made
    if tool == "codelab":
        assert list((project / "runs").rglob("*.html"))
    if tool in ("codepage", "codegame", "codedeck", "codedata"):
        assert seen, "the model sees what it made"
