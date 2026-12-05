"""设置 in React (desktop/web_settings.py, web/src/Settings.jsx): every control changes the real setting. The project's
configuration is written on 保存 exactly as the Qt page wrote it; a key typed in the page waits for 保存 and goes only to
the credential store (here a stand-in: tests never touch Windows Credential Manager); the user's own preferences apply at once."""

from __future__ import annotations

import json

import pytest

from test_web_shell import click, js, pump, qapp  # noqa: F401  (fixtures and helpers of the real window)


@pytest.fixture
def keys(monkeypatch):
    """The credential store, in memory."""
    from codedoctor import secrets

    store: dict[str, str] = {}
    monkeypatch.setattr(secrets, "set_key", lambda eid, key: store.__setitem__(eid, key))
    monkeypatch.setattr(secrets, "delete_key", lambda eid: store.pop(eid, None))
    monkeypatch.setattr(secrets, "get_key", lambda ep: store.get(ep.id))
    monkeypatch.setattr(secrets, "key_status", lambda ep: ("keyring" if ep.id in store else "missing") if ep.api_key_keyring
                        else "not_needed")
    return store


@pytest.fixture
def window(qapp, tmp_path, monkeypatch, keys):  # noqa: F811
    from codedoctor import config as config_mod
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import web_chat
    from codedoctor.models import scripted

    if not web_chat.available():
        pytest.skip("the page is not built (web/: npx vite build)")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")
    scripted.register("set-demo", [{"text": "ok"}] * 4)
    root = tmp_path / "site"
    root.mkdir()
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "site", "root": str(root), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True},
                         {"id": "ollama", "name": "Ollama", "kind": "openai_compatible", "base_url": "http://localhost:11434/v1", "local": True,
                          "max_data_class": "local_only", "models": ["qwen3:8b"]}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "set-demo"}]}
    path = tmp_path / "codedoctor.toml"
    config_mod.save_raw(raw, path)
    cfg = config_mod.load(path)
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.05))
    win.resize(1280, 820)
    win.show()
    assert pump(qapp, 20, until=lambda: js(qapp, win, "!!document.querySelector('.side .nav')", 1)), "the page did not draw"
    try:
        yield win
    finally:
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


def act(win, action, **data):
    return json.loads(win.web.bridge.settings_act(action, json.dumps(data)))


def test_settings_open_in_the_page_with_every_section(qapp, window):  # noqa: F811
    """The settings as the user redesigned them: the old sections are gone, and code and computer use have pages of
    their own in the list."""
    win = window
    assert click(qapp, win, ".side-foot .nav")
    assert pump(qapp, 5, until=lambda: js(qapp, win, "(document.querySelector('.settings .page-title') || {}).textContent", 1) == "服务与密钥")
    assert win.web.last["page"] == "settings" and not win.pages.isVisible()  # nothing Qt over it
    assert js(qapp, win, "[...document.querySelectorAll('.settings-nav .nav span')].map(s => s.textContent)") == \
        ["服务与密钥", "生成服务", "AI 模型", "长期记忆", "自动测试", "电脑操作", "定时任务", "通知与遥控", "MCP 服务", "外观", "用量", "更新", "功能手册"]
    assert js(qapp, win, "document.querySelectorAll('.card').length") == 2
    for i, title in ((3, "生成服务"), (4, "AI 模型"), (5, "长期记忆"), (6, "自动测试"), (7, "电脑操作"), (8, "定时任务"), (9, "通知与遥控"),
                     (10, "MCP 服务"), (11, "外观"), (12, "用量"), (13, "更新")):
        assert click(qapp, win, f".settings-nav .nav:nth-child({i})")
        assert pump(qapp, 3, until=lambda t=title: js(qapp, win, "document.querySelector('.settings .page-title').textContent", 1) == t)
    win.navigate("knowledge")  # 结论与记忆 is drawn in React too: nothing Qt comes up over the page
    assert pump(qapp, 3, until=lambda: win.web.last.get("section") == "knowledge") and not win.pages.isVisible()


def test_a_service_and_its_key_wait_for_save(qapp, window, keys):  # noqa: F811
    """A typed key waits for 保存; the user's rule: long-term memory is one switch (how much is recalled is the system's
    choice), so there is no recall count or context size to set."""
    from codedoctor import config as config_mod

    win = window
    s = act(win, "endpoint", provider="deepseek", id="deepseek", name="DeepSeek", kind="openai_compatible", base_url="https://api.deepseek.com/v1/",
            local=False, key_mode="keyring", key="sk-test-123", data_class="internal", models="deepseek-chat\ndeepseek-chat")
    ep = next(e for e in s["endpoints"] if e["id"] == "deepseek")
    assert ep["pending"] == "typed" and ep["base_url"] == "https://api.deepseek.com/v1" and ep["models"] == ["deepseek-chat"]
    assert "sk-test-123" not in json.dumps(s) and "sk-test" not in win.web.bridge.settings_form("deepseek")  # never back to the page
    assert keys == {} and s["dirty"]  # nothing written before 保存
    bad = act(win, "endpoint", provider="custom", id="Bad Id", name="x", kind="openai_compatible", base_url="ftp://x", key_mode="none", data_class="internal")
    assert "error" in bad and "服务 ID" in bad["error"]
    assert "error" in act(win, "remove_endpoint", id="fake")  # in use: refused with who uses it
    s = act(win, "agent", id="doctor", field="endpoint", value="deepseek")
    assert next(a for a in s["agents"] if a["id"] == "doctor")["model"] == ""  # another service's model is not kept
    saved = json.loads(win.web.bridge.settings_save())
    assert not saved["ok"] and "没有选模型" in saved["error"]  # an agent without a model: nothing saved
    act(win, "agent", id="doctor", field="model", value="deepseek-chat")
    act(win, "agent", id="doctor", field="think", value="high")
    assert "error" in act(win, "agent", id="doctor", field="fallbacks", value="nowhere/model")
    act(win, "agent", id="doctor", field="fallbacks", value="ollama/qwen3:8b")
    act(win, "memory", recall=False)
    saved = json.loads(win.web.bridge.settings_save())
    assert saved["ok"], saved
    assert keys == {"deepseek": "sk-test-123"}  # only now, and only in the credential store
    raw = config_mod.load_raw(win.cfg.source)
    doctor = next(a for a in raw["agents"] if a["id"] == "doctor")
    assert doctor["endpoint"] == "deepseek" and doctor["model"] == "deepseek-chat" and doctor["params"]["reasoning"] == "high"
    assert doctor["fallbacks"] == [{"endpoint": "ollama", "model": "qwen3:8b"}] and doctor["memory"]["recall_k"] == 0
    assert "sk-test" not in (win.cfg.source.read_text(encoding="utf-8"))
    assert json.loads(win.web.bridge.settings())["dirty"] is False

    act(win, "drop_key", id="deepseek")  # 删除密钥, then 放弃修改: the key stays
    s = json.loads(win.web.bridge.settings_revert())
    assert not s["dirty"] and keys == {"deepseek": "sk-test-123"}


def test_a_test_of_a_service_answers_later(qapp, window):  # noqa: F811
    win = window
    got = []
    win.web.bridge.probed.connect(lambda text: got.append(json.loads(text)))
    win.web.bridge.settings_probe("endpoint", json.dumps({"id": "fake"}), "t1")
    assert pump(qapp, 5, until=lambda: got)
    assert got[0]["token"] == "t1" and got[0]["ok"] and "测试脚本" in got[0]["text"]


def test_appearance_applies_at_once(qapp, window):  # noqa: F811
    from codedoctor.desktop import prefs as ui_prefs

    win = window
    try:
        s = act(win, "appearance", key="mode", value="dark")
        assert s["appearance"]["values"]["mode"] == "dark" and ui_prefs.load()["mode"] == "dark"
        assert pump(qapp, 3, until=lambda: js(qapp, win, "document.documentElement.dataset.mode", 1) == "dark")
        act(win, "appearance", key="chat_width", value="wide")
        assert pump(qapp, 3, until=lambda: js(qapp, win, "document.querySelector('.app').classList.contains('cw-wide')", 1))
        assert "error" in act(win, "appearance", key="chat_width", value="huge")
        assert "error" in act(win, "appearance", key="no_such", value=1)
        assert not json.loads(win.web.bridge.settings())["dirty"]  # nothing to save: they are the user's own
    finally:
        act(win, "appearance", key="mode", value="light")
        act(win, "appearance", key="chat_width", value="normal")


def test_findings_memories_and_the_book_are_pages_of_settings(qapp, window):  # noqa: F811
    """结论与记忆 (from 长期记忆) and 功能手册 (F1) are drawn by the page too, nothing Qt over it."""
    win = window
    win.navigate("knowledge")
    assert pump(qapp, 5, until=lambda: js(qapp, win, "(document.querySelector('.settings .page-title') || {}).textContent", 1) == "结论与记忆")
    assert not win.pages.isVisible()
    k = json.loads(win.web.bridge.knowledge("notes", ""))
    assert set(k["stats"]) == {"supported", "proposed", "refuted", "notes"} and k["rows"] == []
    win.navigate("book")  # F1
    assert pump(qapp, 5, until=lambda: js(qapp, win, "(document.querySelector('.book .md h1') || {}).textContent || ''", 1) != "")
    assert json.loads(win.web.bridge.book("en"))["text"].lstrip().startswith("#")


def test_a_generation_service_is_added_tested_and_saved_with_its_key_apart(qapp, window, keys):  # noqa: F811
    """设置 → 生成服务: a video service from a preset, its key waiting for 保存 under its own account (never a chat endpoint's),
    shown as a card; the test only lists models. No model names come from the program, and no prices are shown."""
    from codedoctor import config as config_mod

    win = window
    s = json.loads(win.web.bridge.settings())
    pre = {p["id"]: p for p in s["generation"]["presets"]}
    assert {"openai-video", "dashscope-video", "ark-video", "openai-image", "openai-speech"} <= set(pre)
    ark = pre["ark-video"]
    s = act(win, "generation", provider="ark-video", id="ark", name=ark["name"], kind="video", base_url=ark["base_url"], key_mode="keyring",
            key="ark-secret-9", model="my-endpoint-id", models="", timeout_s=900, api=ark["api"])
    g = s["generation"]["services"][0]
    assert g["id"] == "ark" and g["kind"] == "video" and g["pending"] == "typed" and g["model"] == "my-endpoint-id"
    assert "ark-secret-9" not in json.dumps(s) and keys == {} and s["dirty"]
    assert "error" in act(win, "generation", provider="custom-video", id="x", kind="video", base_url="https://x", key_mode="none", api="{not json")
    assert "error" in act(win, "generation", provider="custom-video", id="y", kind="video", base_url="https://x", key_mode="none", api='{"auth": "basic"}')
    win.navigate("generation")
    assert pump(qapp, 5, until=lambda: js(qapp, win, "(document.querySelector('.settings .page-title') || {}).textContent", 1) == "生成服务")
    assert pump(qapp, 3, until=lambda: js(qapp, win, "document.querySelectorAll('.cards .card').length", 1) == 1)
    page = js(qapp, win, "document.querySelector('.settings-page').innerText")
    assert "豆包视频" in page and "my-endpoint-id" in page and "默认" not in page and "价格" not in page
    saved = json.loads(win.web.bridge.settings_save())
    assert saved["ok"], saved
    assert keys == {"generation/ark": "ark-secret-9"}  # its own account in the credential store
    raw = config_mod.load_raw(win.cfg.source)
    assert raw["generation"][0]["api"]["submit_path"] == "/contents/generations/tasks" and "ark-secret" not in win.cfg.source.read_text(encoding="utf-8")
    assert win.d.s.config.generation[0].model == "my-endpoint-id"  # the running window has it
    got = []
    win.web.bridge.probed.connect(lambda text: got.append(json.loads(text)))
    win.web.bridge.settings_probe("generation", json.dumps({"form": {"base_url": "not a url", "api": "{", "key_mode": "none"}}), "g1")
    assert pump(qapp, 5, until=lambda: got) and not got[0]["ok"] and "JSON" in got[0]["text"]
    s = act(win, "remove_generation", id="ark")
    assert s["generation"]["services"] == []
    assert json.loads(win.web.bridge.settings_save())["ok"] and keys == {}


def test_the_generation_section_in_every_language(qapp, window):  # noqa: F811
    from codedoctor.desktop import locale
    from codedoctor.desktop import web_settings

    win = window
    try:
        for lang, title in (("en", "Generation services"), ("fr", "Services de génération"), ("es", "Servicios de generación"),
                            ("de", "Generierungsdienste"), ("it", "Servizi di generazione"), ("pt", "Serviços de geração")):
            cat = locale.catalog(lang)
            assert cat["exact"]["生成服务"] == title
            locale.load(lang)
            names = [p["name"] for p in web_settings.state(win)["generation"]["presets"]]
            assert not [n for n in names if any("一" <= c <= "鿿" for c in n)], (lang, names)  # every preset name translated
            for k in ("用 {0} 生成一段视频", "提示词：{0}", "时长：{0} 秒", "已接入 {0} 个生成服务"):
                assert cat["templates"].get(k), (lang, k)
            assert "{prompt}" in cat["exact"]["模板里可以用 {prompt} {model} {image} {duration} {aspect_ratio} {size} {voice}；AI 没给的值，所在的那一项会被去掉。"]
    finally:
        locale.load("zh")
