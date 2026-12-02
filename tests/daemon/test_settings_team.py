"""设置 → Lumen 团队 (2026-12-01): a member the user makes joins at once; 综合模式's models are assigned by Lumen or by hand
and used from the next message on, with no restart."""
from __future__ import annotations

import json
import os

import pytest

from test_web_settings import act, keys  # noqa: F401
from test_web_shell import js, pump, qapp  # noqa: F401


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, keys):  # noqa: F811
    from codedoctor import config as config_mod
    from codedoctor.agents import team
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import web_chat
    from codedoctor.models import scripted

    if not web_chat.available():
        pytest.skip("the page is not built")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")
    scripted.register("team-demo", [{"text": "ok"}] * 4)
    root = tmp_path / "site"
    root.mkdir()
    agents = [{"id": m, "role": team.BY_ID[m].role, "endpoint": "fake", "model": "team-demo", "team": True,
               "tools": list(team.BY_ID[m].tools)} for m in ("lumen", "spark", "ray")]
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "site", "root": str(root), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True},
                         {"id": "ollama", "name": "Ollama", "kind": "openai_compatible", "base_url": "http://localhost:11434/v1",
                          "local": True, "max_data_class": "local_only", "models": ["qwen3:8b"]}],
           "agents": agents}
    path = tmp_path / "codedoctor.toml"
    config_mod.save_raw(raw, path)
    cfg = config_mod.load(path)
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.05))
    win.resize(1280, 860)
    win.show()
    assert pump(qapp, 20, until=lambda: js(qapp, win, "!!document.querySelector('.side .nav')", 1))
    try:
        yield win
    finally:
        team.CUSTOM.clear()
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


def test_a_member_is_made_and_joins_the_running_team(qapp, window):
    from codedoctor.agents import team

    win = window
    s = act(win, "member", name="小画", emoji="🎨", colour="#F472B6", job="产品海报")
    made = next(a for a in s["agents"] if a.get("made"))
    assert made["name"] == "小画" and made["avatar"].startswith("data:image/svg+xml") and made["removable"]
    assert act(win, "member", name="小画", emoji="🖌️")["error"]  # one name, one member
    assert act(win, "member", name="Spark")["error"]
    assert act(win, "member", name=" ")["error"]
    assert json.loads(win.web.bridge.settings_save())["ok"]
    assert pump(qapp, 5, until=lambda: "made1" in win.d.agents)  # no restart
    assert team.member("made1").name == "小画" and set(team.GENERATE) <= set(win.d.s.config.agents["made1"].tools)
    s = act(win, "member", existing="made1", name="小画", emoji="🖌️", colour="#0EA5E9")
    assert next(a for a in s["agents"] if a["id"] == "made1")["look"]["emoji"] == "🖌️"
    lead = team.system_prompt("lumen", "site", sorted(win.d.s.config.agents))
    assert "go to made1 (小画)" in lead  # Lumen sends that work to it, not to Spark
    if os.environ.get("SHOTS"):  # a picture for a look by eye, when asked for
        win.web.bridge.show.emit(json.dumps({"page": "settings", "section": "agent_models"}))
        pump(qapp, 3, until=lambda: js(qapp, win, "!!document.querySelector('.crew')", 1))
        js(qapp, win, "document.querySelector('.crew').scrollIntoView(); true")
        pump(qapp, 1)
        win.grab().save(os.path.join(os.environ["SHOTS"], "7-settings-team.png"))
        js(qapp, win, "document.querySelector('.crew-new').click(); true")
        pump(qapp, 1)
        win.grab().save(os.path.join(os.environ["SHOTS"], "7-settings-team.png"))


def test_mixed_mode_models_are_assigned_and_used_without_a_restart(qapp, window, monkeypatch):
    from codedoctor import engines
    from codedoctor.agents import mix

    win = window
    listed = {"claude_code": [{"id": "claude-opus-5-5", "name": "Opus", "efforts": [], "yours": True},
                              {"id": "claude-haiku-5-5", "name": "Haiku", "efforts": [], "yours": False}]}
    monkeypatch.setattr(engines, "models", lambda name: listed.get(name, []))
    monkeypatch.setattr(mix, "options", lambda: [("Claude Code · Opus", "claude-code", "claude-opus-5-5"),
                                                 ("Claude Code · Haiku", "claude-code", "claude-haiku-5-5")])
    s = act(win, "agent", id="ray", field="endpoint", value="ollama")
    s = act(win, "agent", id="ray", field="model", value="qwen3:8b")
    assert json.loads(win.web.bridge.settings_save())["ok"]
    ray = win.d.s.config.agents["ray"]
    assert (ray.primary.endpoint, ray.primary.model) == ("ollama", "qwen3:8b")  # the running agent's own config
    assert win.d.agents["ray"].cfg.primary.endpoint == "ollama"
    s = act(win, "mix_auto")
    rows = {a["id"]: (a["endpoint"], a["model"]) for a in s["agents"]}
    # Claude Code only, no API (2026-12-01): the strong model for the thinking work, the cheap one for the legwork
    assert rows["lumen"] == rows["spark"] == ("claude-code", "claude-opus-5-5")
    assert rows["ray"] == ("claude-code", "claude-haiku-5-5")
    assert any(e["id"] == "claude-code" and e["kind"] == "engine" for e in s["endpoints"])  # it went in as a service
    tiers = {x["key"]: x for x in s["mix_tiers"]}  # 设置 shows the six tiers as these engines have them
    assert list(tiers) == ["t1", "t2", "t3", "t4", "t5", "t6"] and tiers["t6"]["name"] == "最高"
    assert ("统筹", "Claude Code · Opus") in {(r["role"], r["model"]) for r in tiers["t6"]["rows"]}
    assert json.loads(win.web.bridge.settings_save())["ok"]
    assert win.d.s.config.agents["ray"].primary.endpoint == "claude-code"
    monkeypatch.setattr(mix, "options", lambda: [])
    assert "Claude Code" in act(win, "mix_auto")["error"]  # neither installed: nothing to assign, said so


def test_a_new_member_gets_the_cheap_claude_code_or_codex_model(qapp, window, monkeypatch):
    """With the user's Claude Code set up as a service, a member they make starts on its cheap model, not Lumen's strong
    one (the mixed-mode real run, 2026-12-01, where only Claude Code and Codex were set up)."""
    from codedoctor.agents import mix

    monkeypatch.setattr(mix, "options", lambda: [("Claude Code · Opus", "claude-code", "claude-opus-5-5"),
                                                 ("Claude Code · Haiku", "claude-code", "claude-haiku-5-5")])
    act(window, "mix_auto")  # puts Claude Code in as a service; Lumen is on Opus now
    s = act(window, "member", name="Pixel", emoji="🦄")
    made = next(a for a in window.models_page.raw["agents"] if a["id"] == "made1")
    assert (made["endpoint"], made["model"]) == ("claude-code", "claude-haiku-5-5"), s.get("error")


def test_a_removed_member_leaves_the_running_team(qapp, window):
    from codedoctor.agents import team

    win = window
    act(win, "member", name="Pixel", emoji="🦄")
    assert json.loads(win.web.bridge.settings_save())["ok"]
    assert pump(qapp, 5, until=lambda: "made1" in win.d.agents)
    act(win, "remove_agent", id="made1")
    assert json.loads(win.web.bridge.settings_save())["ok"]
    assert pump(qapp, 5, until=lambda: "made1" not in win.d.agents)
    assert team.member("made1") is None
