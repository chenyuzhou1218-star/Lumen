"""The light Lumen (codedoctor/light.py): the same window without Chromium, the built-in browser and the big tools, for a small
computer (2026-12-22). It is asked for before the program starts, so the window is tried in a process of its own."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

pytest.importorskip("PySide6")
DAEMON = Path(__file__).resolve().parents[2] / "daemon"

SEEN = r"""
import json, os, sys, time
from pathlib import Path
from codedoctor import config as config_mod, engine_sessions, light, update
from codedoctor.agents import tools
from codedoctor.backend import Backend
from codedoctor.desktop import app as app_mod, first_run, i18n, projects

base = Path(sys.argv[1])
i18n.set_language("zh")
qapp = app_mod.make_app()
projects.save_setup(first_run.build_setup({"chosen": ["api"], "preset": "custom", "url": "http://127.0.0.1:9/v1", "key": "", "model": "m", "fix": True})[0])
cfg = config_mod.load(str(projects.for_folder(base / "shop")))
win = app_mod.MainWindow(cfg, Backend(cfg))
win.prepare()
win.resize(1100, 720)
win.show()


def pump(seconds, until=None):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        if until and until():
            return True
        time.sleep(0.02)
    return bool(until and until())


seen = {"light": light.ON, "asset": update.ASSET, "kept": [engine_sessions.IDLE_S, engine_sessions.MOST]}
pump(1)
seen["slower"] = pump(8, lambda: win.timer.interval() == light.IDLE_MS)  # nothing runs: it looks for news less often
seen["hint"] = win.home.composer.edit.placeholderText()
seen["hidden"] = [b.isHidden() for b in (win.sidebar.plugins_btn, win.sidebar.mini_browser, win.sidebar.rail.browser)]
pages = {}
for key in ("settings", "agent_models", "tests", "look", "home"):
    win.navigate(key)
    pump(0.2)
    pages[key] = [type(win.pages.currentWidget()).__name__, getattr(win.pages.currentWidget(), "section", ""), win.sidebar.isVisible()]
seen["pages"] = pages
win.models_page.tab_row.resize(300, 40)
row = win.models_page.tab_row.layout()
seen["tabs"] = [row.heightForWidth(2000), row.heightForWidth(300)]
seen["chromium"] = sorted(m for m in sys.modules if "WebEngine" in m or "QtQuick" in m)
seen["tools"] = {n: tools.usable(n, cfg) for n in ("browser_open", "read_file")}
from codedoctor.agents.daemon import with_context
said = win.b.run(win.d.submit_task, "lumen", "看看", with_context("看看这个项目", "Lumen's own tools on this computer"))
win.open_task(said["task_id"])
pump(1)
seen["bubbles"] = [q.text() for q in win.task_view.questions]
seen["round"] = [q.parentWidget().height() for q in win.task_view.questions]

# --- the agent's questions and the user's yes, in the window itself (desktop/ask_card.py, computer_view.py) ---
import asyncio
from types import SimpleNamespace
from PySide6.QtWidgets import QLabel, QPushButton
from codedoctor.agents import ask_user
from codedoctor.computer.gate import describe
from codedoctor.desktop.computer_view import ApprovalCard

ctx = SimpleNamespace(services=win.d.s, task_id=said["task_id"], agent_id="lumen")
later = lambda coro: asyncio.run_coroutine_threadsafe(coro, win.b.loop)
words = lambda w: [x.text() for x in w.findChildren(QLabel) if x.text() and not x.isHidden()]
bar = win.computer_bar
questions = [{"question": "用哪种语言写？", "options": ["Python", "JavaScript"]},
             {"question": "还要什么？", "options": ["说明", "测试", "图标"], "multi": True},
             {"question": "什么时候要？", "options": ["今天", "明天"]}]
asked = later(ask_user.ask_user(ctx, {"questions": questions}))
pump(10, lambda: bool(bar.asks))
card = next(iter(bar.asks.values()))
buttons = lambda: [b.text() for b in (card.back, card.skip, card.next) if not b.isHidden()]
q1 = [words(card), buttons(), bar.isVisible()]
card.options["JavaScript"].clicked.emit()
card.options["Python"].clicked.emit()  # one answer: the second choice takes the first one's place
card.next.click()
q2 = [words(card), buttons()]
card.options["说明"].clicked.emit()
card.options["测试"].clicked.emit()
card.options["说明"].clicked.emit()  # and off again
card.own.setText("要快")
card.back.click()
back = [t for t, row in card.options.items() if row.mark.on]
card.next.click()
kept = [[t for t, row in card.options.items() if row.mark.on], card.own.text()]
card.next.click()
card.options["今天"].clicked.emit()
last = buttons()
card.skip.click()
pump(10, asked.done)
pump(8, lambda: not bar.asks)
seen["asked"] = {"q1": q1, "q2": q2, "back": back, "kept": kept, "last": last, "answer": asked.result(1).content, "gone": not bar.asks and not bar.isVisible()}

gone = later(ask_user.ask_user(ctx, {"questions": questions[:1]}))
pump(10, lambda: bool(bar.asks))
win.b.run(win.d.s.__dict__["_questions"].clear)  # it ended without an answer (cancelled, half an hour): its card goes
pump(8, lambda: not bar.asks)
seen["ended"] = not bar.asks


def allow(kind, args, yes):
    got = later(win.d.s.computer.ask_plain(SimpleNamespace(task_id=said["task_id"], agent_id="spark"), kind, args, "spark wants to use create_file"))
    here = lambda: [c for c in bar.findChildren(ApprovalCard) if c.isVisible()]
    pump(10, lambda: bool(here()) or got.done())
    text = words(here()[0])
    next(b for b in here()[0].findChildren(QPushButton) if (b.objectName() == "Primary") is yes).click()
    pump(10, got.done)
    return [text, got.result(1)]


seen["allowed"] = allow("create", {"path": "hello.py"}, True)
seen["outside"] = allow("outside", {"path": "D:/other/a.txt"}, False)
pump(1)
seen["panel"] = win.task_view.actions_panel.isHidden()

# --- a chat keeps its own model and approval choice; the model chosen last is there at the next start ---
home, box = win.home.composer, win.task_view.composer
home._set_approval("ask")
first = win.b.run(win.d.submit_task, "lumen", "一", "一", **home.options())
win.open_task(first["task_id"])
one = [box.approval, box.approve_btn.key, box.options().get("approval")]
win.open_task(said["task_id"])
other = [box.approval, box.approve_btn.key]
win.navigate("home")
seen["choice"] = {"one": one, "other": other, "home": [home.approval, home.approve_btn.key]}
endpoint = next(iter(cfg.endpoints))
home._set_model({"endpoint": endpoint, "model": "m2"}, "")
home.picked.emit()
second = win.b.run(win.d.submit_task, "lumen", "二", "二", **home.options())
win.open_task(second["task_id"])
new = app_mod.MainWindow(cfg, win.b)
seen["model"] = [box.model_choice["model"], new.home.composer.model_choice["model"]]
print("SEEN " + json.dumps(seen), flush=True)
app_mod.end_process(0)
"""


@pytest.fixture(scope="module")
def seen(tmp_path_factory) -> dict:
    base = tmp_path_factory.mktemp("light")
    (base / "shop").mkdir()
    (base / "shop" / "README.md").write_text("# shop\n", encoding="utf-8")
    (base / "home").mkdir()
    (base / "home" / "ui.json").write_text('{"language": "zh", "welcome": false}', encoding="utf-8")
    script = base / "seen.py"
    script.write_text(SEEN, encoding="utf-8")
    env = {**os.environ, "LUMEN_LIGHT": "1", "PYTHONPATH": str(DAEMON), "CODEDOCTOR_HOME": str(base / "home"), "QT_QPA_PLATFORM": "offscreen",
           "LUMEN_NO_PHONE": "1", "LUMEN_NO_SCHEDULER": "1", "PYTHONUTF8": "1"}
    env.pop("LUMEN_WEB_CHAT", None)
    done = subprocess.run([sys.executable, str(script), str(base)], env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    line = next((x for x in done.stdout.splitlines() if x.startswith("SEEN ")), None)
    assert line, done.stdout[-2000:] + done.stderr[-4000:]
    return json.loads(line[5:])


def test_the_light_window_loads_no_chromium(seen):
    assert seen["light"] is True
    assert seen["chromium"] == []


def test_the_ai_is_given_no_browser(seen):
    assert seen["tools"] == {"browser_open": False, "read_file": True}


def test_the_chat_shows_the_users_own_words_only(seen):
    """What Lumen adds for the AI stood in the user's own bubble (found in the first real try, 2026-12-22)."""
    assert seen["bubbles"] == ["看看这个项目"]
    assert min(seen["round"]) >= 44  # lower, and Qt draws its corners square


def test_a_question_is_answered_in_the_window(seen):
    """Without the card the agent waited half an hour for an answer nobody knew it wanted (2026-12-23)."""
    q = seen["asked"]
    text, buttons, shown = q["q1"]
    assert shown and text[0] == "Lumen 想先问你几个问题" and "第 1 / 3 题" in text and "用哪种语言写？" in text and "可多选" not in text
    assert buttons == ["跳过", "下一步"]
    assert "可多选" in q["q2"][0] and q["q2"][1] == ["上一步", "跳过", "下一步"]
    assert q["back"] == ["Python"] and q["kept"] == [["测试"], "要快"]  # what was given is still there after 上一步
    assert q["last"] == ["上一步", "跳过", "提交答案"]
    assert q["answer"] == ("The user answered:\n\nQ: 用哪种语言写？\nA: Python\n\nQ: 还要什么？\nA: 测试; (the user wrote) 要快\n\n"
                           "Q: 什么时候要？\nA: (skipped by the user: decide this yourself)")
    assert q["gone"] and seen["ended"]


def test_the_users_yes_is_asked_in_plain_words(seen):
    text, yes = seen["allowed"]
    assert yes is True and "Spark 想要：" in text and "新建文件 hello.py" in text
    assert not any("wants to use" in x or "act_" in x for x in text)
    text, yes = seen["outside"]
    assert yes is False and "改动项目外的文件：D:/other/a.txt" in text
    assert seen["panel"]  # 电脑操作 lists what was done on the screen, not files


def test_a_chat_keeps_its_model_and_approval_choice(seen):
    """The box of a chat said 帮我审查 where the user had chosen 全部问我, and its next message went to another model."""
    assert seen["choice"] == {"one": ["ask", "ask", "ask"], "other": ["auto", "auto"], "home": ["auto", "auto"]}
    assert seen["model"] == ["m2", "m2"]


def test_it_shows_only_what_it_has(seen):
    assert seen["hidden"] == [True, True, True]  # 插件 and the built-in browser are not in it
    assert "剪视频" not in seen["hint"] and "写代码" in seen["hint"]


def test_settings_open_in_the_window_itself(seen):
    assert seen["pages"]["settings"] == ["ModelsPage", "services", True]
    assert seen["pages"]["agent_models"] == ["ModelsPage", "agents", True]
    assert seen["pages"]["tests"] == ["ModelsPage", "code", True]
    assert seen["pages"]["look"] == ["ModelsPage", "appearance", True]
    assert seen["pages"]["home"][0] != "ModelsPage"


def test_the_settings_tabs_go_on_in_a_second_row(seen):
    one, more = seen["tabs"]
    assert more >= 2 * one > 0


def test_it_rests_while_nothing_runs(seen):
    assert seen["slower"] is True
    assert seen["kept"] == [90, 1]  # one engine kept ready, for a minute and a half


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="there is a light package for Linux only")
def test_it_updates_itself_from_the_light_package(seen):
    assert seen["asset"].startswith("Lumen-light-linux-")


def test_the_normal_one_is_unchanged():
    from codedoctor import engine_sessions, light

    if light.ON:
        pytest.skip("this is the light Lumen itself")
    assert engine_sessions.IDLE_S == 20 * 60 and engine_sessions.MOST == 3
