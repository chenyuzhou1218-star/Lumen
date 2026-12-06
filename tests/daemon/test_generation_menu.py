"""The model menu's 生成模型: the user picks, apart from the chat model, which generation service and model makes the video,
the picture and the audio. The choice goes with the message (body["gen"]), generate_video / image / audio use it, the lead hands
the job to a member that has the tools (Spark when the user made none), and the file comes back to the chat. Everything goes
through a fake HTTP transport and scripted models: no test reaches a real service or spends anything."""

from __future__ import annotations

import asyncio
import json
import os

import httpx
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from codedoctor import config as config_mod
from codedoctor import generation
from codedoctor.generation import presets
from codedoctor.agents import orchestration as orch
from codedoctor.agents.daemon import Daemon, gen_note
from codedoctor.agents.tools import TOOLS, ToolContext, execute_async

from conftest import unique_model
from test_generation import API, JOB_API, MP4, job_service
from test_web_shell import qapp  # noqa: F401  (the Qt application of the real window)
from test_team import ALLOWED, OK, ask, team_agents

TWO_VIDEO = [
    {"id": "vid", "kind": "video", "name": "Fake Video", "base_url": API, "model": "m-1", "api": {**JOB_API, "poll_s": 0.1, "poll_max_s": 0.2}},
    {"id": "vid2", "kind": "video", "name": "Second Video", "base_url": API, "models": ["m-2", "author/m-3"],
     "api": {**JOB_API, "poll_s": 0.1, "poll_max_s": 0.2}},
]
CALL = {"tool_calls": [{"name": "generate_video", "arguments": {"prompt": "a red fox running through snow", "duration": 5, "name": "fox"}}]}


# --- the choice itself ---------------------------------------------------------------------------------------------------

def test_a_choice_is_service_slash_model_and_only_what_can_run_is_kept(make_config):
    cfg = make_config(generation=TWO_VIDEO + [{"id": "pic", "kind": "image", "base_url": API, "model": "i-1"}])
    assert generation.split_pick("vid2/author/m-3") == ("vid2", "author/m-3")  # a model may hold a slash: the first one splits
    assert generation.split_pick("vid2") is None and generation.split_pick("/m") is None and generation.split_pick(None) is None
    kept = generation.clean_picks(cfg, {"video": "vid2/author/m-3", "image": "none", "audio": "vid/m-1", "extra": "x"})
    assert kept == {"video": "vid2/author/m-3", "image": "none"}  # no audio service here; a kind of its own only
    assert generation.clean_picks(cfg, {"video": "gone/m-1"}) == {} and generation.clean_picks(cfg, None) == {}
    assert generation.clean_picks(cfg, {"image": "vid/m-1"}) == {}  # a video service does not make pictures


def test_what_a_message_uses_is_the_choice_else_the_first_service_with_its_own_model(make_config):
    cfg = make_config(generation=[{"id": "a", "kind": "video", "base_url": API},  # no model of its own
                                  {"id": "b", "kind": "video", "base_url": API, "model": "b-1"},
                                  {"id": "none-yet", "kind": "audio", "base_url": API}])
    assert generation.effective(cfg, {}) == {}  # the first service has no model: nothing to show checked, the user picks one
    assert generation.effective(cfg, {"video": "a/typed", "audio": "none"}) == {"video": "a/typed", "audio": "none"}
    gen, model, why = generation.resolve(cfg, "video", {"video": "a/typed"}, "b")
    assert (gen.id, model, why) == ("a", "typed", "")  # the user's choice wins over the service the AI names
    assert generation.resolve(cfg, "video", {}, "b")[:2] == (cfg.generation[1], "b-1")  # the service the AI names, with its own model
    gen, model, why = generation.resolve(cfg, "video", {}, None)
    assert (gen.id, model, why) == ("a", "", "")  # the first one; the tool then asks for a model (below)
    gen, model, why = generation.resolve(cfg, "video", {"video": "none"}, None)
    assert gen is None and "chose not to use" in why
    first_has = make_config(generation=[{"id": "b", "kind": "video", "base_url": API, "model": "b-1"}])
    assert generation.effective(first_has, {}) == {"video": "b/b-1"}
    assert generation.resolve(cfg, "image", {}, None)[0] is None and "no image generation service" in generation.resolve(cfg, "image", {}, None)[2]


def test_the_models_of_a_service_come_from_its_list_then_the_users_then_its_own(make_config):
    cfg = make_config(generation=[{"id": "v", "kind": "video", "base_url": API, "models": ["u-1", "l-1"], "model": "own",
                                   "api": {"models_path": "/models"}},
                                  {"id": "mm", "kind": "video", "base_url": API, "api": {}}])
    v, mm = cfg.generation
    assert generation.models_of(v, ["l-1", "l-2"]) == ["l-1", "l-2", "u-1", "own"]
    assert generation.models_of(v) == ["u-1", "l-1", "own"] and generation.lists_models(v)
    assert generation.models_of(mm) == [] and not generation.lists_models(mm)  # MiniMax: nothing listed, the user types it


# --- it goes with the message ----------------------------------------------------------------------------------------------

def test_the_task_carries_the_choice_and_the_lead_is_told(make_config):
    agents = team_agents({})
    cfg = make_config(agents=agents, permissions=ALLOWED, generation=TWO_VIDEO)
    d = Daemon(cfg)
    sub = d.submit_task("lumen", "video", "做一段狐狸的视频", gen={"video": "vid2/m-2", "audio": "vid/m-1", "image": "none"})
    row = d.s.db.one("SELECT body FROM tasks WHERE id = ?", (sub["task_id"],))
    body = json.loads(row["body"])
    assert body["gen"] == {"video": "vid2/m-2", "image": "none"}  # no audio service: dropped
    assert "Second Video" in body["instructions"] and "m-2" in body["instructions"] and "image: the user turned it off" in body["instructions"]
    assert body["instructions"].startswith("做一段狐狸的视频")  # the user's words first; the note is behind the marker
    assert orch.gen_of(d.s, sub["task_id"]) == {"video": "vid2/m-2", "image": "none"}
    plain = d.submit_task("lumen", "x", "hello there, please make a video", gen=None)
    assert "gen" not in json.loads(d.s.db.one("SELECT body FROM tasks WHERE id = ?", (plain["task_id"],))["body"])
    assert gen_note(cfg, {}) == ""


def test_the_choice_is_in_the_message_schema(make_config):
    import re
    from pathlib import Path

    schema = json.loads((Path(config_mod.__file__).resolve().parents[2] / "schemas" / "agent" / "message.schema.json").read_text(encoding="utf-8"))
    pat = re.compile(schema["$defs"]["genPick"]["pattern"])
    for ok in ("none", "minimax-video/MiniMax-Hailuo-2.3", "rep/author/model", "a_b-1/m"):
        assert pat.search(ok), ok
    for bad in ("", "minimax-video", "UPPER/m", "a/ ", "/m", "a b/m"):
        assert not pat.search(bad), bad
    assert "gen" in json.dumps(schema["properties"])
    cfg = make_config(generation=TWO_VIDEO)  # and a message that carries one is accepted when it is prepared (bus.prepare)
    assert Daemon(cfg).submit_task("doctor", "t", "i", gen={"video": "vid/m-1"})["task_id"]


# --- the tools use it ----------------------------------------------------------------------------------------------------------

async def _drive(cfg, transport, *, gen, approval="full", decide=None, calls=(CALL,)):
    """The lead itself (the 'doctor' agent) calls generate_video; returns (daemon, tool results, cards asked)."""
    d = Daemon(cfg, poll_s=0.05)
    d.s.generation_transport = transport
    await d.start()
    try:
        sub = d.submit_task("doctor", "make a video", "make a short video of a fox", approval=approval, gen=gen)
        waiter = asyncio.create_task(d.wait_for_report(sub["task_id"]))
        asked = []
        if decide is not None:
            for _ in range(400):
                pending = d.s.computer.actions(statuses=("pending_user",))
                if pending:
                    asked.append(pending[0])
                    d.s.computer.user_decides(pending[0]["id"], decide)
                    break
                await asyncio.sleep(0.02)
        await asyncio.wait_for(waiter, 20)
        return d, [e for e in d.s.journal.read(task_id=sub["task_id"]) if e["type"] == "tool_result"], asked
    finally:
        await d.halt()


def _cfg(make_config, call=CALL, generation_=None):
    return make_config({unique_model(): [{"tool_calls": call["tool_calls"]}, {"text": "done"}]}, generation=generation_ or TWO_VIDEO)


async def test_the_chosen_service_and_model_make_the_file_and_the_card_says_so(make_config, project):
    seen, transport = job_service(states=("succeeded",))
    cfg = make_config({unique_model(): [{"tool_calls": [{"name": "generate_video", "arguments": {
        "prompt": "a red fox", "duration": 5, "name": "fox", "service": "vid"}}]}, {"text": "done"}]}, generation=TWO_VIDEO)  # the AI names the other one
    d, results, asked = await _drive(cfg, transport, gen={"video": "vid2/author/m-3"}, approval="auto", decide=True)
    assert asked and asked[0]["args"]["service"] == "Second Video" and asked[0]["args"]["model"] == "author/m-3"  # the card: the user's choice
    assert json.loads(seen[0][1].content)["model"] == "author/m-3"  # and the request
    assert results[0]["data"]["ok"] and (project / "generated" / "fox.mp4").read_bytes() == MP4
    assert "Second Video (author/m-3)" in str(d.s.journal.original(results[0])["payload"])


async def test_a_message_with_no_choice_uses_the_services_own_model(make_config, project):
    seen, transport = job_service(states=("succeeded",))
    d, results, _ = await _drive(_cfg(make_config), transport, gen=None)
    assert results[0]["data"]["ok"] and json.loads(seen[0][1].content)["model"] == "m-1"  # the first service that has one


async def test_a_kind_turned_off_makes_nothing_and_says_how_to_turn_it_on(make_config, project):
    seen, transport = job_service()
    d, results, asked = await _drive(_cfg(make_config), transport, gen={"video": "none"}, approval="auto")
    assert not results[0]["data"]["ok"] and seen == [] and not asked
    text = str(d.s.journal.original(results[0])["payload"])
    assert "chose not to use video generation" in text and "生成模型" in text


async def test_with_no_model_anywhere_the_error_sends_the_user_to_the_menu(make_config, project):
    seen, transport = job_service()
    cfg = _cfg(make_config, generation_=[{"id": "mm", "kind": "video", "name": "MiniMax 海螺视频", "base_url": API, "api": {**JOB_API}}])
    d, results, asked = await _drive(cfg, transport, gen=None, approval="auto")
    assert not results[0]["data"]["ok"] and seen == [] and not asked  # nobody is asked, nothing is sent
    text = str(d.s.journal.original(results[0])["payload"])
    assert "model menu" in text and "生成模型" in text and "视频" in text


async def test_a_typed_model_for_a_service_with_no_list_is_what_is_sent(make_config, project):
    seen, transport = job_service(states=("succeeded",))
    cfg = _cfg(make_config, generation_=[{"id": "mm", "kind": "video", "name": "MiniMax 海螺视频", "base_url": API, "api": {**JOB_API, "poll_s": 0.1}}])
    d, results, _ = await _drive(cfg, transport, gen={"video": "mm/typed-by-the-user"})
    assert results[0]["data"]["ok"] and json.loads(seen[0][1].content)["model"] == "typed-by-the-user"


async def test_the_tools_read_the_choice_of_the_task_they_work_under(make_config):
    """A job of a member is a task under the user's message: it reads the choice from the message's own task."""
    cfg = make_config({unique_model(): [{"text": "x"}]}, generation=TWO_VIDEO)
    d = Daemon(cfg)
    root = d.submit_task("doctor", "t", "make it", gen={"video": "vid2/m-2"})["task_id"]
    child = orch.create_subtask(d.s, sender="doctor", recipient="doctor", title="job", instructions="do it", parent_task_id=root)["task_id"]
    assert orch.gen_of(d.s, child) == {"video": "vid2/m-2"} and orch.gen_of(d.s, "task_nowhere") == {}
    ctx = ToolContext(services=d.s, agent_id="doctor", role="general", task_id=child, model={}, call_entry_id="jrn_x", thread_id="thr_x", known_agents=set())
    d.s.generation_transport = httpx.MockTransport(lambda r: pytest.fail("sent"))
    out = await execute_async(TOOLS["generate_video"], ctx, {"prompt": "a fox", "image": "missing.png"})
    assert not out.ok and "not a file" in out.content  # it got as far as the picture check: the service and model were found


# --- who makes it: only a generation model chosen, no member made ---------------------------------------------------------------

async def test_lumen_hands_the_job_to_spark_and_the_file_shows_in_the_chat(make_config, project):
    from codedoctor.desktop import web_chat

    seen, transport = job_service(states=("running", "succeeded"))
    told = {}

    def lumen_answers(msgs):
        told["reports"] = " ".join(m.content or "" for m in msgs)
        return {"text": "做好了：用 Second Video 的 m-2 做了一段狐狸的视频。"}

    agents = team_agents({
        "lumen": [ask(("spark", "Make a 5 second video of a red fox running through snow.")), lumen_answers],
        "spark": [CALL, {"text": "Made generated/fox.mp4 with Second Video (m-2)."}, OK],
        "beacon": [{"text": "Re-checked: nothing changed in the project."}],
    })
    assert not any(a.get("member") for a in agents)  # the user made no generation member
    cfg = make_config(agents=agents, permissions=ALLOWED, generation=TWO_VIDEO)
    d = Daemon(cfg, poll_s=0.02)
    d.s.generation_transport = transport
    await d.start()
    try:
        sub = d.submit_task("lumen", "fox video", "帮我做一段狐狸的视频", approval="full", gen={"video": "vid2/m-2"})
        report = await asyncio.wait_for(d.wait_for_report(sub["task_id"]), 30)
        assert report["body"]["outcome"] == "done" and "狐狸" in report["body"]["summary"]
        assert json.loads(seen[0][1].content)["model"] == "m-2"  # Spark's call used the user's choice: its task is under the message
        assert "generated/fox.mp4" in told["reports"] and (project / "generated" / "fox.mp4").read_bytes() == MP4
        kids = [dict(r)["agent"] for r in d.s.db.query("SELECT agent FROM tasks WHERE parent_task_id = ?", (sub["task_id"],))]
        assert "spark" in kids and not [k for k in kids if k not in ("spark", "beacon")]  # Spark made it; Beacon only re-checked
        media = web_chat._media(d, sub["task_id"])  # what the chat shows under Lumen's answer
        assert len(media) == 1 and media[0]["kind"] == "video" and media[0]["service"] == "Second Video" and media[0]["name"] == "fox.mp4"
    finally:
        await d.halt()


def test_every_member_that_may_make_files_can_also_reach_the_tools_through_the_engines(make_config):
    """Claude Code and Codex run the team's members too (agents/team_link.py): the generate tools go with them."""
    from codedoctor.agents import team, team_link

    assert set(team.GENERATE) <= set(team_link.ALLOWED)
    lead = team.system_prompt("lumen", "shop", ["spark", "prism"])
    assert "generation services go to spark" in lead  # no member made for it: Spark
    team.CUSTOM["made1"] = team.custom_member("made1", {"name": "Pixel"})
    try:
        assert "go to made1 (Pixel)" in team.system_prompt("lumen", "shop", ["spark", "made1"])  # one made: that one
    finally:
        team.CUSTOM.pop("made1", None)


# --- the window: the menu and the box's tag ---------------------------------------------------------------------------------------

@pytest.fixture
def window(qapp, tmp_path, monkeypatch):  # noqa: F811
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import prefs as ui_prefs
    from codedoctor.desktop import web_chat
    from codedoctor.generation import adapter
    from codedoctor.models import scripted

    if not web_chat.available():
        pytest.skip("the page is not built (web/: npx vite build)")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")

    async def no_network(*a, **k):  # the services' own model lists: nothing here reaches a real service
        return {"reachable": True, "models": [], "status": 200, "error": None, "latency_ms": 1, "listed": True}
    monkeypatch.setattr(adapter, "probe", no_network)
    ui = ui_prefs.load()
    ui["last_gen"] = {}
    ui_prefs.save(ui)
    scripted.register("gen-menu-demo", [{"text": "ok"}] * 4)
    root = tmp_path / "site"
    root.mkdir()
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": "site", "root": str(root), "data_dir": str(tmp_path / "data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": "scripted:", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "gen-menu-demo"}],
           "generation": [
               {"id": "minimax-video", "kind": "video", "name": "MiniMax 海螺视频", "provider": "minimax-video", "base_url": "https://api.minimaxi.com/v1",
                "api": presets.BY_ID["minimax-video"].api},
               {"id": "pic", "kind": "image", "name": "Fake Pictures", "base_url": API, "model": "draw-1", "models": ["draw-2"],
                "api": presets.OPENAI_IMAGES},
               {"id": "speech", "kind": "audio", "name": "Fake Speech", "base_url": API, "api": {"submit_path": "/audio/speech"}}]}
    path = tmp_path / "codedoctor.toml"
    config_mod.save_raw(raw, path)
    cfg = config_mod.load(path)
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.2))
    win._gen_listed = {"pic": ["draw-1", "draw-listed"]}  # what the service itself listed (no network here)
    try:
        yield win
    finally:
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


def test_the_menu_lists_each_kind_with_its_services_and_models(window):
    win = window
    box = json.loads(win.web.bridge.home())["box"]
    gen = box["gen"]
    assert [k["kind"] for k in gen["kinds"]] == ["video", "image", "audio"]
    video, image, audio = gen["kinds"]
    assert video["label"] == "视频" and image["label"] == "图片" and audio["label"] == "音频"
    mm = video["services"][0]
    assert mm["name"] == "MiniMax 海螺视频" and mm["models"] == [] and mm["lists"] is False  # MiniMax lists none: the user types one
    assert mm["docs"].startswith("https://platform.minimax.cn/")  # and the link says where the names are
    pic = image["services"][0]
    assert pic["models"] == ["draw-1", "draw-listed", "draw-2"] and pic["lists"] is True and pic["docs"] == ""  # its own list, the user's, its model
    assert audio["services"][0]["models"] == []
    assert video["pick"] == "" and image["pick"] == "pic/draw-1" and audio["pick"] == ""  # checked: what a message would use
    assert gen["tags"] == [{"kind": "image", "model": "draw-1", "service": "Fake Pictures"}]
    assert "默认" not in json.dumps(gen, ensure_ascii=False)
    assert win.home.composer.gen_choice == {} and win.home.composer.options()["gen"] == {"image": "pic/draw-1"}  # shown checked = sent


def test_choosing_off_and_a_model_is_remembered_and_shown_in_the_tag(window):
    from codedoctor.desktop import prefs as ui_prefs

    win, bridge = window, window.web.bridge
    box = json.loads(bridge.set_gen("home", "image", "pic/draw-listed"))
    assert box["gen"]["kinds"][1]["pick"] == "pic/draw-listed" and box["gen"]["tags"][0]["model"] == "draw-listed"
    box = json.loads(bridge.set_gen("home", "image", "none"))
    assert box["gen"]["kinds"][1]["off"] is True and box["gen"]["tags"] == []  # 不用: nothing of that kind, no tag
    assert win.home.composer.options()["gen"] == {"image": "none"}
    assert ui_prefs.load()["last_gen"] == {"image": "none"}  # next chat, next start
    json.loads(bridge.set_gen("home", "video", "gone/model"))  # a service that is not there: nothing changes
    assert win.home.composer.gen_choice == {"image": "none"}
    win.navigate("home")
    assert json.loads(bridge.home())["box"]["gen"]["kinds"][1]["off"] is True


def test_it_works_together_with_the_mixed_mode_choice(window):
    from codedoctor.agents import mix

    win, bridge = window, window.web.bridge
    win.home.composer.model_choice, win.home.composer.level = dict(mix.PICK), "t3"
    json.loads(bridge.set_gen("home", "audio", "speech/typed-voice-model"))
    opts = win.home.composer.options()
    assert opts["mix"] is True and opts["gen"]["audio"] == "speech/typed-voice-model"  # both go with the same message
    assert json.loads(bridge.home())["box"]["gen"]["tags"][-1]["model"] == "typed-voice-model"


def test_a_model_typed_in_the_menu_is_kept_in_that_service_and_chosen(window):
    from codedoctor.desktop import prefs as ui_prefs

    win, bridge = window, window.web.bridge
    box = json.loads(bridge.set_gen_model("home", "video", "minimax-video", "  MiniMax-Typed-1 "))
    assert "gen_error" not in box and box["gen"]["kinds"][0]["pick"] == "minimax-video/MiniMax-Typed-1"
    assert box["gen"]["kinds"][0]["services"][0]["models"] == ["MiniMax-Typed-1"]  # listed from now on
    assert box["gen"]["tags"][0] == {"kind": "video", "model": "MiniMax-Typed-1", "service": "MiniMax 海螺视频"}
    saved = config_mod.load_raw(win.cfg.source)["generation"][0]  # written back to the service in the configuration file
    assert saved["models"] == ["MiniMax-Typed-1"] and saved["model"] == "MiniMax-Typed-1"
    assert win.cfg.generation[0].models == ("MiniMax-Typed-1",)  # and used at once
    assert win.models_page.raw["generation"][0]["models"] == ["MiniMax-Typed-1"]  # the settings page's copy agrees
    assert ui_prefs.load()["last_gen"]["video"] == "minimax-video/MiniMax-Typed-1"
    again = json.loads(bridge.set_gen_model("home", "video", "minimax-video", "Second-One"))
    assert again["gen"]["kinds"][0]["services"][0]["models"] == ["MiniMax-Typed-1", "Second-One"]
    assert config_mod.load_raw(win.cfg.source)["generation"][0]["model"] == "MiniMax-Typed-1"  # its own model is not replaced


def test_a_bad_model_name_or_a_missing_service_is_refused_with_why(window):
    bridge = window.web.bridge
    for bad in ("", "   ", "two words"):
        out = json.loads(bridge.set_gen_model("home", "video", "minimax-video", bad))
        assert "空格" in out["gen_error"] and window.home.composer.gen_choice == {}
    out = json.loads(bridge.set_gen_model("home", "video", "not-there", "m-1"))
    assert "不在了" in out["gen_error"]
    assert config_mod.load_raw(window.cfg.source)["generation"][0].get("models") is None  # nothing was written


def test_nothing_is_shown_without_a_generation_service(qapp, make_config, monkeypatch):  # noqa: F811
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod
    from codedoctor.desktop import web_chat

    if not web_chat.available():
        pytest.skip("the page is not built (web/: npx vite build)")
    monkeypatch.setenv("LUMEN_WEB_CHAT", "1")
    cfg = make_config(agents=[{"id": "doctor", "role": "general", "endpoint": "fake", "model": unique_model("w")}])
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.2))
    try:
        assert json.loads(win.web.bridge.home())["box"]["gen"] is None
        assert "gen" not in win.home.composer.options()
    finally:
        win.close()


# --- the MiniMax H3 preset (the v2 interface) -------------------------------------------------------------------------------------

def _v2_server(states=("queued", "running", "succeeded"), flat=False):
    """MiniMax's v2 shape: POST /v2/video_generation -> {"task_id"}; GET /v2/query/video_generation/<id> -> {"task": {status,
    content.url}}; the file on a CDN. A refusal is {"error": {"message"}} with an HTTP error."""
    seen, polls = [], iter(states)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.method == "POST" and request.url.path == "/v2/video_generation":
            return httpx.Response(200, json={"task_id": "424010985738629"})
        if request.url.path == "/v2/query/video_generation/424010985738629":
            state = next(polls, states[-1])
            task = {"id": "424010985738629", "status": state}
            if state == "succeeded":
                task["content"] = {"url": "https://cdn.example.net/files/h3.mp4"}
            if state == "failed":
                task["error"] = {"code": "1026", "message": "video description contains sensitive content"}
            return httpx.Response(200, json=task if flat else {"task": task})
        if request.url.host == "cdn.example.net":
            return httpx.Response(200, content=MP4, headers={"content-type": "video/mp4"})
        return httpx.Response(404, json={"type": "error", "error": {"type": "bad_request_error", "message": "no route", "http_code": "404"}})

    return seen, httpx.MockTransport(handler)


def _v2_service():
    p = presets.BY_ID["minimax-video-v2"]
    return config_mod.GenerationEndpoint(id="h3", kind="video", base_url=p.base_url, name=p.name, model="typed-by-the-user",
                                         api={**p.api, "poll_s": 0.1, "poll_max_s": 0.2})


def test_the_h3_preset_names_no_model_and_points_at_its_docs():
    p = presets.BY_ID["minimax-video-v2"]
    assert p.name == "MiniMax H3 视频" and p.kind == "video" and p.key_env == "MINIMAX_API_KEY"
    assert p.base_url == "https://api.minimaxi.com" and p.api["submit_path"] == "/v2/video_generation"  # the root: no /v1
    assert p.docs.endswith("/video-generation-v2-create") and "H3" in p.note
    assert "H3" not in json.dumps(p.api) and "Hailuo" not in json.dumps(p.api)  # the model is the user's
    assert "minimax-video" in presets.BY_ID and presets.BY_ID["minimax-video"].api["submit_path"] == "/video_generation"  # the old one stays
    assert config_mod.parse_generation([{"id": "h3", "kind": "video", "base_url": p.base_url, "api": p.api}])  # the schema takes it


@pytest.mark.parametrize("flat", [False, True])
def test_the_h3_request_is_submitted_polled_and_the_file_fetched(tmp_path, flat):
    from codedoctor.generation import adapter

    seen, transport = _v2_server(flat=flat)
    res = asyncio.run(adapter.generate(_v2_service(), "sk-fake", adapter.Request(prompt="a red fox in snow", model="typed-by-the-user"),
                                       tmp_path / "fox", transport=transport))
    assert res.path.read_bytes() == MP4 and res.path.suffix == ".mp4" and res.job_id == "424010985738629"
    submit = seen[0]
    assert str(submit.url) == "https://api.minimaxi.com/v2/video_generation" and submit.headers["authorization"] == "Bearer sk-fake"
    assert json.loads(submit.content) == {"model": "typed-by-the-user", "content": [{"type": "text", "text": "a red fox in snow"}],
                                          "resolution": "480P", "duration": 5, "ratio": "16:9"}  # a cheap test clip; no picture: no image item
    assert str(seen[1].url) == "https://api.minimaxi.com/v2/query/video_generation/424010985738629"
    assert "authorization" not in seen[-1].headers  # the key never goes to the download host


def test_the_h3_request_takes_the_length_the_ratio_and_a_first_frame(tmp_path):
    from codedoctor.generation import adapter

    seen, transport = _v2_server(states=("succeeded",))
    pic = tmp_path / "start.png"
    pic.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 16)
    asyncio.run(adapter.generate(_v2_service(), "sk-fake", adapter.Request(prompt="it walks", model="m", image=pic, duration=8, aspect_ratio="9:16"),
                                 tmp_path / "w", transport=transport))
    body = json.loads(seen[0].content)
    assert body["duration"] == 8 and body["ratio"] == "9:16" and body["resolution"] == "480P" and body["model"] == "m"
    assert [c["type"] for c in body["content"]] == ["text", "image_url"] and body["content"][1]["role"] == "first_frame"
    assert body["content"][1]["image_url"]["url"].startswith("data:image/png;base64,")


def test_h3_says_why_when_the_task_fails_or_the_request_is_refused(tmp_path):
    from codedoctor.generation import adapter

    _, transport = _v2_server(states=("running", "failed"))
    with pytest.raises(adapter.GenerationError, match="sensitive content"):
        asyncio.run(adapter.generate(_v2_service(), "sk-fake", adapter.Request(prompt="x", model="m"), tmp_path / "a", transport=transport))
    refuse = httpx.MockTransport(lambda r: httpx.Response(402, json={"type": "error", "error": {
        "type": "insufficient_balance_error", "message": "insufficient balance (1008)", "http_code": "402"}}))
    with pytest.raises(adapter.GenerationError, match="insufficient balance") as e:
        asyncio.run(adapter.generate(_v2_service(), "sk-fake", adapter.Request(prompt="x", model="m"), tmp_path / "b", transport=refuse))
    assert "sk-fake" not in str(e.value)
