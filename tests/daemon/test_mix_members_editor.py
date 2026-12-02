"""综合模式, members the user makes, and the picture editor (the user's requests of 2026-12-01).

- 综合模式: each member on the model it was given; Lumen may hand one job to another of the user's models, only to one
  it was told of (agents/mix.py, team.ask_team).
- A member the user makes: any name and an emoji, for the generation services (agents/team.py custom members).
- A generated picture opens in an editor; the edit is saved as a new file beside it and shows in the chat.
"""
from __future__ import annotations

import base64
import json
import struct
import zlib
from types import SimpleNamespace

import pytest

from codedoctor.agents import mix, team
from codedoctor.config import Endpoint


def _ep(eid, local=False):
    return Endpoint(id=eid, kind="openai_compatible", base_url="https://x.invalid/v1", local=local, name=eid)


def test_lumen_gives_the_thinking_work_to_the_strong_model_and_the_legwork_to_the_cheap_one():
    eps = {"ds": _ep("ds"), "oa": _ep("oa"), "ol": _ep("ol", local=True)}
    choices = [("DeepSeek · deepseek-reasoner", "ds", "deepseek-reasoner"), ("OpenAI · gpt-5-mini", "oa", "gpt-5-mini"),
               ("Ollama · qwen3:0.6b", "ol", "qwen3:0.6b")]
    plan = mix.auto_plan(eps, choices, ["lumen", "spark", "prism", "ray", "lantern", "beacon"])
    assert plan["lumen"] == plan["spark"] == plan["prism"] == ("ds", "deepseek-reasoner")
    assert plan["ray"] == plan["lantern"] == plan["beacon"] == ("oa", "gpt-5-mini")  # cheap, but not the tiny local one
    assert mix.auto_plan(eps, choices[:1], ["lumen", "ray"]) == {"lumen": ("ds", "deepseek-reasoner"), "ray": ("ds", "deepseek-reasoner")}
    assert mix.auto_plan(eps, [], ["lumen"]) == {}
    text = mix.brief(eps, choices, plan)
    assert "- oa/gpt-5-mini (" in text and "- ol/qwen3:0.6b (" in text and "local, free" in text and "lumen: ds/deepseek-reasoner" in text


ENGINE_MODELS = [("Claude Code · Opus", "claude-code", "claude-opus-5-5"), ("Claude Code · Haiku", "claude-code", "claude-haiku-5-5"),
                 ("Codex · GPT-6.1-Sol", "codex", "gpt-6.1-sol")]


def test_mixed_mode_runs_only_on_claude_code_and_codex_never_an_api(monkeypatch):
    """"那个综合模式就最好不要再调用 API 了" (2026-12-01): the plan, the brief and every task of a mixed-mode message are on
    the user's own Claude Code or Codex, even for a member set to an API model."""
    from codedoctor.agents.runtime import AgentRuntime
    from codedoctor.config import ModelChoice

    monkeypatch.setattr(mix, "options", lambda: list(ENGINE_MODELS))
    plan = mix.auto_plan({}, ENGINE_MODELS, ["lumen", "spark", "ray", "beacon"])
    assert plan["lumen"] == plan["spark"] == ("claude-code", "claude-opus-5-5")
    assert plan["ray"] == plan["beacon"] == ("claude-code", "claude-haiku-5-5")
    eps = {"ds": _ep("ds")}
    # a member on an API model works on the engine model its share of the work gets; one given an engine model keeps it
    assert mix.engine_for(eps, "ray", "ds", "deepseek-chat") == ("claude_code", "claude-haiku-5-5", None)
    assert mix.engine_for(eps, "spark-h2", "ds", "deepseek-chat") == ("claude_code", "claude-opus-5-5", None)
    assert mix.engine_for(eps, "made1", "ds", "deepseek-chat") == ("claude_code", "claude-haiku-5-5", None)
    assert mix.engine_for(eps, "ray", "codex", "gpt-6.1-sol") == ("codex", "gpt-6.1-sol", None)
    assert mix.engine_for(eps, "ray", "ds", "x", choices=[]) is None  # neither installed: nothing to move it to
    conf = SimpleNamespace(endpoints=eps, agents={
        "lumen": SimpleNamespace(team=True, primary=ModelChoice("ds", "deepseek-reasoner")),
        "ray": SimpleNamespace(team=True, primary=ModelChoice("codex", "gpt-6.1-sol")),
        "doctor": SimpleNamespace(team=False, primary=ModelChoice("ds", "deepseek-chat"))})
    assert mix.plan_of(conf) == {"lumen": ("claude-code", "claude-opus-5-5"), "ray": ("codex", "gpt-6.1-sol")}
    text = mix.brief(eps, ENGINE_MODELS, mix.plan_of(conf))
    assert "no API service is used" in text and "- claude-code/claude-haiku-5-5 (" in text and "ds/" not in text

    # the runtime: a task of a mixed-mode message goes to the engine, the same task outside it to the API model
    rt = SimpleNamespace(id="ray", s=SimpleNamespace(config=SimpleNamespace(endpoints=eps)),
                         cfg=SimpleNamespace(primary=ModelChoice("ds", "deepseek-chat")))
    rt._mixed = lambda body: bool(body.get("mix"))
    rt._root_body = lambda body: body
    rt._swap_out = lambda *a: None
    got = AgentRuntime._engine_body(rt, {"task_id": "t", "mix": True})
    assert got["engine"] == "claude_code" and got["engine_model"] == "claude-haiku-5-5" and "model" not in got
    picked = AgentRuntime._engine_body(rt, {"task_id": "t", "mix": True, "model": {"endpoint": "codex", "model": "gpt-6.1-sol"}})
    assert (picked["engine"], picked["engine_model"]) == ("codex", "gpt-6.1-sol")  # Lumen gave this one job to Codex
    assert "engine" not in AgentRuntime._engine_body(rt, {"task_id": "t"})


def test_a_member_the_user_made_is_known_by_its_name_and_emoji():
    from codedoctor.config import AgentConfig, ModelChoice

    cfg = AgentConfig(id="made1", role="worker", primary=ModelChoice("fake", "m"), team=True,
                      member=(("emoji", "🎨"), ("name", "小画"), ("job", "产品海报")))
    team.adopt({"made1": cfg})
    try:
        m = team.member("made1")
        assert m.name == "小画" and m.emoji == "🎨" and set(team.GENERATE) <= set(m.tools)
        assert team.member("made1-h2") is m  # its one-off helpers are it
        prompt = team.system_prompt("lumen", "p", ["lumen", "spark", "made1"])
        assert "- made1 (小画): makes pictures, videos and audio" in prompt and "产品海报" in prompt
        from codedoctor.desktop.web_chat import _avatar

        assert _avatar("made1").startswith("data:image/svg+xml") and "%F0%9F%8E%A8" in _avatar("made1")  # the emoji, drawn
    finally:
        team.CUSTOM.pop("made1", None)


def test_the_configuration_keeps_a_made_member_and_its_tools_follow_the_code(make_config):
    raw_agent = {"id": "made1", "role": "worker", "endpoint": "fake", "model": "m", "team": True, "tools": ["read_file"],
                 "member": {"name": "Pixel", "emoji": "🖌️", "colour": "#E879F9"}}
    raw = {"agents": [{"id": "lumen", "role": "general", "endpoint": "fake", "model": "m", "team": True,
                       "tools": list(team.BY_ID["lumen"].tools)}, raw_agent]}
    team.add_to_raw(raw)
    assert raw_agent["tools"] == list(team.MADE_TOOLS)
    cfg = make_config(agents=[{"id": "doctor", "role": "general", "endpoint": "fake", "model": "m"},
                              {**raw_agent, "tools": list(team.MADE_TOOLS)}])
    assert dict(cfg.agents["made1"].member) == {"name": "Pixel", "emoji": "🖌️", "colour": "#E879F9"}


def test_a_job_names_only_a_model_lumen_was_told_of_and_only_in_mixed_mode(monkeypatch):
    from codedoctor.agents import orchestration as orch
    from codedoctor.agents.tools import ToolContext

    bodies = {"root": {"instructions": "hi" + "\n- fake/cheap (Fake · cheap)", "mix": True}}
    s = SimpleNamespace(config=SimpleNamespace(agents={"lumen": 1, "ray": 1}, endpoints={"fake": 1}, code_data_class="internal"), daemon=None)
    monkeypatch.setattr(orch, "root_of", lambda services, tid: "root")
    monkeypatch.setattr(orch, "task_row", lambda services, tid: {"id": tid})
    monkeypatch.setattr(orch, "body_of", lambda row: bodies.get(row.get("id"), {}))
    monkeypatch.setattr(team.interfaces, "remember", lambda *a: None)
    made = []
    monkeypatch.setattr(orch, "create_subtask", lambda services, **kw: made.append(kw) or {"task_id": "sub"})

    async def no_wait(*a):
        return None
    monkeypatch.setattr(team, "_wait", no_wait)
    monkeypatch.setattr(orch, "digest", lambda *a, **k: {"state": "done"})
    monkeypatch.setattr(team, "history", lambda *a: [])
    ctx = SimpleNamespace(services=s, task_id="t", agent_id="lumen", data_class="internal")
    import asyncio

    bodies["root"]["instructions"] += "\n- codex/gpt-6.1-sol (Codex · GPT-6.1-Sol)"
    eng = asyncio.run(team.ask_team(ctx, {"jobs": [{"member": "ray", "task": "look", "model": "codex/gpt-6.1-sol"}]}))
    assert eng.ok and made.pop()["extra"] == {"model": {"endpoint": "codex", "model": "gpt-6.1-sol"}}  # no service entry needed
    bad = asyncio.run(team.ask_team(ctx, {"jobs": [{"member": "ray", "task": "look", "model": "fake/strong"}]}))
    assert not bad.ok and "not one of the user's models" in bad.content and not made
    good = asyncio.run(team.ask_team(ctx, {"jobs": [{"member": "ray", "task": "look", "model": "fake/cheap"}]}))
    assert good.ok and made[0]["extra"] == {"model": {"endpoint": "fake", "model": "cheap"}}
    bodies["root"]["mix"] = False
    made.clear()
    one = asyncio.run(team.ask_team(ctx, {"jobs": [{"member": "ray", "task": "look", "model": "fake/cheap"}]}))
    assert not one.ok and "mixed mode" in one.content and not made
    assert ToolContext  # imported for the shape


# --- in the window ------------------------------------------------------------------------------------------------

pytest.importorskip("PySide6")
pytest.importorskip("PySide6.QtWebEngineWidgets")

from test_web_shell import js, pump  # noqa: E402


def _png(w, h, rgb=(200, 40, 40)) -> bytes:
    row = b"\x00" + bytes(rgb) * w
    raw = zlib.compress(row * h)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


@pytest.fixture
def window(qapp, make_config, monkeypatch):
    from conftest import unique_model

    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import web_chat
    from codedoctor.models import scripted

    if not web_chat.available():
        pytest.skip("the page is not built")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")
    model = unique_model("mix")
    scripted.register(model, [{"text": "好的，画好了。"}] * 6)
    cfg = make_config(agents=[{"id": "doctor", "role": "general", "endpoint": "fake", "model": model}])
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.05))
    win.resize(1280, 820)
    win.show()
    assert pump(qapp, 20, until=lambda: js(qapp, win, "!!document.querySelector('.side .nav')", 1))
    win._test_model = model
    try:
        yield win
    finally:
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


@pytest.fixture
def qapp():
    from codedoctor.desktop.app import make_app

    return make_app()


def test_mixed_mode_is_in_the_model_menu_and_goes_with_the_message(qapp, window, monkeypatch):
    win = window
    monkeypatch.setattr(mix, "options", lambda: list(ENGINE_MODELS))  # as if Claude Code and Codex were installed
    monkeypatch.setattr(mix, "engine_for", lambda *a, **k: None)  # the test's scripted model answers, not a real Claude Code
    box = json.loads(win.web.bridge.set_model("home", json.dumps(mix.PICK)))
    assert box["model"] == "综合模式" and any(m["pick"] == mix.PICK for m in box["models"])
    assert win.valid_pick(mix.PICK)
    # the level menu offers the tiers, 普通 first chosen, each with its models; 自定义 last (the user, 2026-12-01)
    assert [lv["key"] for lv in box["levels"]] == ["t1", "t2", "t3", "t4", "t5", "t6", "custom"] and box["level"] == "t3"
    assert [lv["name"] for lv in box["levels"]][:3] == ["低", "偏低", "普通"] and box["level_label"] == "档位"
    assert "Opus" in next(lv["note"] for lv in box["levels"] if lv["key"] == "t6")
    box = json.loads(win.web.bridge.set_level("home", "t5"))
    assert box["level"] == "t5"
    assert json.loads(win.web.bridge.send("home", "做张海报"))["ok"]
    tid = win.task_view.task_id
    from codedoctor.agents import orchestration as orch

    body = orch.body_of(orch.task_row(win.d.s, tid))
    assert body.get("mix") is True and "model" not in body and "reasoning" not in body
    assert body["mix_tier"] == "t5" and body["mix_plan"]["lead"] == {"endpoint": "claude-code", "model": "claude-opus-5-5"}
    assert "- claude-code/claude-haiku-5-5 (" in body["instructions"]  # Lumen is told which models there are
    assert "极高" in body["instructions"] and "on every job" in body["instructions"]  # and the table it routes by
    assert f"- fake/{win._test_model} (" not in body["instructions"]  # and no API model among them
    assert win.pick_of_turn(orch.task_row(win.d.s, tid)) == (mix.PICK, "t5")
    win.remember_pick(win.home.composer)  # the tier is kept with the pick for the next box
    from codedoctor.desktop import prefs

    assert prefs.load()["last_level"] == "t5"


def test_a_generated_picture_is_edited_and_saved_beside_it(qapp, window):
    win = window
    win.web.bridge.set_model("home", json.dumps({"endpoint": "fake", "model": win._test_model}))
    assert json.loads(win.web.bridge.send("home", "画一张图"))["ok"]
    tid = win.task_view.task_id
    assert pump(qapp, 20, until=lambda: js(qapp, win, "(document.querySelector('.md') || {}).textContent || ''", 1).startswith("好的"))
    from pathlib import Path

    root = Path(win.cfg.root)
    pic = root / "generated" / "poster.png"
    pic.parent.mkdir(exist_ok=True)
    pic.write_bytes(_png(64, 40))
    win.d.s.journal.append("doctor", "state_change", {"state": "generated", "kind": "image", "file": "generated/poster.png",
                                                      "path": str(pic), "size": pic.stat().st_size, "service": "test",
                                                      "preview": str(pic), "poster": None}, task_id=tid)
    loaded = json.loads(win.web.bridge.image_data(str(pic)))
    assert loaded["ok"] and loaded["data"].startswith("data:image/png;base64,")
    assert not json.loads(win.web.bridge.image_data(str(root.parent / "elsewhere.png")))["ok"]  # only the project's files
    # the editor itself, in the page: open it, paint a stroke, save
    win.web.bridge.changed.emit("{}")
    assert pump(qapp, 10, until=lambda: js(qapp, win, "!!document.querySelector('.mcard.image .m-act')", 1))
    js(qapp, win, "[...document.querySelectorAll('.mcard.image .m-act')].find(b => b.textContent.includes('编辑')).click(); true")
    assert pump(qapp, 10, until=lambda: js(qapp, win, "(document.querySelector('.ie-canvas') || {}).width || 0", 1) == 64)
    js(qapp, win, """(() => {
        const st = document.querySelector('.ie-stage'); const c = document.querySelector('.ie-canvas').getBoundingClientRect();
        const ev = (type, x, y) => st.dispatchEvent(new PointerEvent(type, {bubbles: true, clientX: c.left + x * c.width / 64,
            clientY: c.top + y * c.height / 40, button: 0, buttons: 1, pointerId: 1, pointerType: 'mouse', pressure: 0.5}));
        ev('pointerdown', 5, 20); ev('pointermove', 30, 20); ev('pointermove', 60, 20); ev('pointerup', 60, 20); return true; })()""")
    assert js(qapp, win, "!document.querySelector('.ie-b[title^=\"撤销\"]').disabled")  # the stroke is in the history
    js(qapp, win, "document.querySelector('.ie-primary').click(); true")
    edited = root / "generated" / "poster-edited.png"
    assert pump(qapp, 10, until=lambda: edited.is_file())
    assert edited.read_bytes() != pic.read_bytes() and pic.read_bytes() == _png(64, 40)  # the original untouched
    from codedoctor.desktop.web_chat import _media

    shown = [m["name"] for m in _media(win.d, tid)]
    assert shown == ["poster.png", "poster-edited.png"]
    # a second save never overwrites the first
    again = json.loads(win.web.bridge.save_image(tid, str(pic), "data:image/png;base64," + base64.b64encode(_png(4, 4)).decode()))
    assert again["ok"] and again["name"] == "poster-edited-2.png"
    assert not json.loads(win.web.bridge.save_image(tid, str(pic), "data:text/html;base64,PGI+"))["ok"]
