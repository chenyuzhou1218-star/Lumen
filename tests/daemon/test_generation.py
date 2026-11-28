"""Media generation services as tools (codedoctor/generation, agents/tools_generate.py), through a fake HTTP transport only:
no test ever reaches a real service or spends anything. Submit, poll with back-off, download; failure, timeout, stop; the
key only ever goes to the service's own host; the user approves each call unless the chat is 完全放开."""

from __future__ import annotations

import asyncio
import base64
import json

import httpx
import pytest

from codedoctor import config as config_mod
from codedoctor.agents.daemon import Daemon, tools_guide
from codedoctor.agents.tools import usable
from codedoctor.config import GenerationEndpoint
from codedoctor.generation import adapter, presets
from codedoctor.generation.adapter import GenerationCancelled, GenerationError, GenerationTimeout, Request

from conftest import unique_model

API = "https://api.example.com/v1"
CDN = "cdn.example.net"
KEY = "sk-gen-secret-123"
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 64
JOB_API = {**presets.JOB, "submit_path": "/tasks", "result_path": "output.url", "cancel_path": "/tasks/{id}/cancel", "poll_s": 2.0, "poll_max_s": 6.0}


class Clock:
    """Time that moves only when the adapter sleeps: back-off and timeouts without waiting."""

    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    async def sleep(self, s: float) -> None:
        self.now += s


def service(api=None, kind="video", timeout_s=600.0, model="m-1") -> GenerationEndpoint:
    return GenerationEndpoint(id="vid", kind=kind, base_url=API, name="Fake Video", model=model, timeout_s=timeout_s, api=api or JOB_API)


def job_service(states=("queued", "running", "running", "succeeded"), clock=None, fail_message=None):
    """A job-style video API: POST /tasks -> id, GET /tasks/<id> -> status, the file on another host (a CDN)."""
    seen: list[tuple[float, httpx.Request]] = []
    polls = iter(states)

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((clock() if clock else 0.0, request))
        if request.method == "POST" and request.url.path == "/v1/tasks":
            assert json.loads(request.content)["prompt"]
            return httpx.Response(200, json={"id": "job-1"})
        if request.url.path == "/v1/tasks/job-1/cancel":
            return httpx.Response(200, json={})
        if request.url.path == "/v1/tasks/job-1":
            state = next(polls, states[-1])
            body = {"status": state}
            if state == "succeeded":
                body["output"] = {"url": f"https://{CDN}/files/v.mp4"}
            if state == "failed":
                body["error"] = {"message": fail_message or "content policy"}
            return httpx.Response(200, json=body)
        if request.url.host == CDN:
            return httpx.Response(200, content=MP4, headers={"content-type": "video/mp4"})
        return httpx.Response(404, json={"error": {"message": "no route"}})

    return seen, httpx.MockTransport(handler)


def run(coro):
    return asyncio.run(coro)


# --- templates ---------------------------------------------------------------------------------------------------------------

def test_a_value_the_call_does_not_have_drops_its_field():
    vals = adapter.values({}, Request(prompt="a fox", model="m", duration=5.0, aspect_ratio="16:9"))
    assert vals["size"] == "1280x720" and vals["size_star"] == "1280*720" and vals["duration"] == 5
    body = adapter.fill({"model": "{model}", "input": {"prompt": "{prompt}", "img_url": "{image}"}, "seconds": "{duration:str}",
                         "content": [{"type": "text", "text": "{prompt}[[ --ratio {aspect_ratio}]][[ --voice {voice}]]"},
                                     {"type": "image_url", "image_url": {"url": "{image}"}}]}, vals)
    assert body == {"model": "m", "input": {"prompt": "a fox"}, "seconds": "5",
                    "content": [{"type": "text", "text": "a fox --ratio 16:9"}]}  # no picture: its item is gone, not left empty
    exact = adapter.values({"values": {"voice": "calm"}}, Request(prompt="x", aspect_ratio="1920x1080"))
    assert exact["aspect_ratio"] == "16:9" and exact["width"] == 1920 and exact["voice"] == "calm"
    assert adapter.get({"a": [{"b": 1}]}, "x.y|a.0.b") == 1 and adapter.get({}, "a.b") is None


def test_presets_name_no_models_and_fill_only_the_service():
    text = json.dumps([p.api for p in presets.PRESETS])
    for p in presets.PRESETS:
        assert "{model}" in json.dumps(p.api) or not p.api.get("body")  # the model is the user's choice, never written here
        assert p.kind in presets.KINDS
    assert "sora-" not in text and "wan2" not in text and "seedance" not in text.lower() and "veo-" not in text


# --- the job: submit, poll, download -----------------------------------------------------------------------------------------

def test_a_video_job_is_submitted_polled_with_back_off_and_downloaded(tmp_path):
    clock = Clock()
    seen, transport = job_service(clock=clock)
    res = run(adapter.generate(service(), KEY, Request(prompt="a red fox in snow", duration=5, aspect_ratio="16:9"), tmp_path / "out" / "fox",
                               transport=transport, sleep=clock.sleep, clock=clock))
    assert res.path == tmp_path / "out" / "fox.mp4" and res.path.read_bytes() == MP4 and res.job_id == "job-1" and res.mime == "video/mp4"
    submit = json.loads(seen[0][1].content)
    assert submit == {"model": "m-1", "prompt": "a red fox in snow", "duration": 5, "aspect_ratio": "16:9"}
    polls = [t for t, r in seen if r.url.path == "/v1/tasks/job-1"]
    gaps = [round(b - a, 2) for a, b in zip(polls, polls[1:])]
    assert polls[0] >= 2.0 and gaps == [3.0, 4.5, 6.0]  # x1.5 each time, up to poll_max_s
    api_calls = [r for _, r in seen if r.url.host == "api.example.com"]
    assert all(r.headers["authorization"] == f"Bearer {KEY}" for r in api_calls)
    cdn = next(r for _, r in seen if r.url.host == CDN)
    assert "authorization" not in cdn.headers  # the key never goes to the download host
    assert not list((tmp_path / "out").glob("*.part"))


def test_a_picture_in_base64_and_speech_as_the_answer_itself(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 40

    def images(request):
        body = json.loads(request.content)
        assert request.url.path == "/v1/images/generations" and body["size"] == "1024x1024" and "image" not in body
        return httpx.Response(200, json={"data": [{"b64_json": base64.b64encode(png).decode()}]})

    gen = service(presets.OPENAI_IMAGES, kind="image")
    res = run(adapter.generate(gen, KEY, Request(prompt="a logo", aspect_ratio="1:1"), tmp_path / "logo", transport=httpx.MockTransport(images)))
    assert res.path.name == "logo.png" and res.path.read_bytes() == png and res.job_id is None

    def speech(request):
        assert json.loads(request.content) == {"model": "m-1", "input": "Hello there", "voice": "calm", "response_format": "mp3"}
        return httpx.Response(200, content=b"ID3mp3data", headers={"content-type": "audio/mpeg"})

    gen = service({**presets.OPENAI_SPEECH, "values": {"voice": "calm"}}, kind="audio")
    res = run(adapter.generate(gen, KEY, Request(prompt="Hello there"), tmp_path / "hello", transport=httpx.MockTransport(speech)))
    assert res.path.name == "hello.mp3" and res.path.read_bytes() == b"ID3mp3data"


def test_a_file_id_is_turned_into_an_address_and_a_job_file_is_fetched_with_the_key(tmp_path):
    clock = Clock()
    seen = []

    def minimax(request):
        seen.append(request)
        if request.url.path == "/v1/video_generation":
            return httpx.Response(200, json={"task_id": "t9"})
        if request.url.path == "/v1/query/video_generation":
            assert request.url.params["task_id"] == "t9"
            return httpx.Response(200, json={"status": "Success", "file_id": "f42"})
        if request.url.path == "/v1/files/retrieve":
            assert request.url.params["file_id"] == "f42"
            return httpx.Response(200, json={"file": {"download_url": f"https://{CDN}/f42.mp4"}})
        return httpx.Response(200, content=MP4, headers={"content-type": "video/mp4"})

    gen = service(presets.BY_ID["minimax-video"].api)
    res = run(adapter.generate(gen, KEY, Request(prompt="waves"), tmp_path / "w", transport=httpx.MockTransport(minimax), sleep=clock.sleep, clock=clock))
    assert res.path.read_bytes() == MP4 and "authorization" not in seen[-1].headers

    seen.clear()

    def openai_videos(request):
        seen.append(request)
        if request.method == "POST":
            return httpx.Response(200, json={"id": "video_1", "status": "queued"})
        if request.url.path == "/v1/videos/video_1":
            return httpx.Response(200, json={"id": "video_1", "status": "completed"})
        if request.url.path == "/v1/videos/video_1/content":  # the service's own host: with the key, then a redirect elsewhere
            assert request.headers["authorization"] == f"Bearer {KEY}"
            return httpx.Response(302, headers={"location": f"https://{CDN}/signed/v.mp4"})
        assert request.url.host == CDN and "authorization" not in request.headers  # the redirect does not carry the key
        return httpx.Response(200, content=MP4, headers={"content-type": "video/mp4"})

    gen = service(presets.BY_ID["openai-video"].api)
    res = run(adapter.generate(gen, KEY, Request(prompt="a city", duration=8), tmp_path / "c", transport=httpx.MockTransport(openai_videos),
                               sleep=clock.sleep, clock=clock))
    assert res.path.name == "c.mp4" and json.loads(seen[0].content)["seconds"] == "8"


# --- what goes wrong ----------------------------------------------------------------------------------------------------------

def test_a_failed_job_says_why_and_never_shows_the_key(tmp_path):
    clock = Clock()
    _, transport = job_service(states=("running", "failed"), clock=clock, fail_message=f"bad request for key {KEY}")
    with pytest.raises(GenerationError) as e:
        run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "x", transport=transport, sleep=clock.sleep, clock=clock))
    assert "bad request" in str(e.value) and KEY not in str(e.value) and "***" in str(e.value)

    def refuses(request):
        return httpx.Response(401, json={"error": {"message": "invalid api key"}})

    with pytest.raises(GenerationError, match="HTTP 401: invalid api key"):
        run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "y", transport=httpx.MockTransport(refuses)))


def test_a_submit_is_never_sent_twice_unless_the_service_was_busy(tmp_path):
    """A 500 on submit may mean the job was taken (and is paid for): no second submit. A 429 means it was not: tried again."""
    clock = Clock()
    sent = []

    def broken(request):
        sent.append(request)
        return httpx.Response(500, json={"error": {"message": "oops"}})

    with pytest.raises(GenerationError, match="HTTP 500"):
        run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "x", transport=httpx.MockTransport(broken), sleep=clock.sleep, clock=clock))
    assert len(sent) == 1
    answers = iter([httpx.Response(429, json={}), httpx.Response(200, json={"id": "job-1"})])
    seen, inner = job_service(states=("succeeded",), clock=clock)

    def busy_once(request):
        if request.method == "POST" and request.url.path == "/v1/tasks":
            got = next(answers)
            if got.status_code == 429:
                return got
        return inner.handler(request)

    res = run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "z", transport=httpx.MockTransport(busy_once),
                               sleep=clock.sleep, clock=clock))
    assert res.path.exists()


def test_no_result_in_time_ends_the_wait_and_asks_the_service_to_cancel(tmp_path):
    clock = Clock()
    seen, transport = job_service(states=("running",), clock=clock)
    with pytest.raises(GenerationTimeout) as e:
        run(adapter.generate(service(timeout_s=30), KEY, Request(prompt="x"), tmp_path / "x", transport=transport, sleep=clock.sleep, clock=clock))
    assert e.value.job_id == "job-1" and 30 <= clock.now <= 31
    assert seen[-1][1].url.path == "/v1/tasks/job-1/cancel" and seen[-1][1].method == "POST"


def test_stopping_the_task_stops_the_wait_at_once(tmp_path):
    clock = Clock()
    seen, transport = job_service(states=("running",), clock=clock)
    stop_after = 7.0
    with pytest.raises(GenerationCancelled) as e:
        run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "x", transport=transport, sleep=clock.sleep, clock=clock,
                             cancelled=lambda: clock.now >= stop_after))
    assert e.value.job_id == "job-1" and clock.now < stop_after + 0.3  # within one quarter-second step, not the next poll
    assert seen[-1][1].url.path.endswith("/cancel")
    with pytest.raises(GenerationCancelled) as e:  # stopped before anything was sent: nothing is sent
        run(adapter.generate(service(), KEY, Request(prompt="x"), tmp_path / "y", transport=httpx.MockTransport(lambda r: pytest.fail("sent")),
                             cancelled=lambda: True))
    assert e.value.job_id is None


def test_a_picture_for_a_service_with_no_place_for_one_is_refused_before_sending(tmp_path):
    pic = tmp_path / "start.png"
    pic.write_bytes(b"\x89PNG" + b"1" * 10)
    with pytest.raises(GenerationError, match="no place for an input picture"):
        run(adapter.generate(service(presets.OPENAI_IMAGES, kind="image"), KEY, Request(prompt="x", image=pic), tmp_path / "x",
                             transport=httpx.MockTransport(lambda r: pytest.fail("sent"))))
    got = {}

    def takes_image(request):
        got.update(json.loads(request.content))
        return httpx.Response(200, json={"data": [{"url": "data:image/png;base64," + base64.b64encode(b"PNGDATA").decode()}]})

    gen = service({**presets.OPENAI_IMAGES, "body": {"model": "{model}", "prompt": "{prompt}", "image": "{image}"}}, kind="image")
    res = run(adapter.generate(gen, KEY, Request(prompt="x", image=pic), tmp_path / "edit", transport=httpx.MockTransport(takes_image)))
    assert got["image"].startswith("data:image/png;base64,") and res.path.read_bytes() == b"PNGDATA"


def test_the_settings_test_lists_models_and_never_submits():
    seen = []

    def models(request):
        seen.append(request)
        return httpx.Response(200, json={"data": [{"id": "b-model"}, {"id": "a-model"}]})

    out = run(adapter.probe(API, presets.OPENAI_IMAGES, KEY, transport=httpx.MockTransport(models)))
    assert out["reachable"] and out["models"] == ["a-model", "b-model"] and [r.method for r in seen] == ["GET"]
    out = run(adapter.probe(API, {"models_path": "/models"}, "bad", transport=httpx.MockTransport(lambda r: httpx.Response(401, text="no"))))
    assert out["reachable"] and out["error"].startswith("HTTP 401")


# --- configuration ----------------------------------------------------------------------------------------------------------

def test_generation_services_are_configured_apart_from_chat_endpoints(make_config):
    cfg = make_config(generation=[{"id": "vid", "kind": "video", "base_url": API + "/", "api_key_keyring": True, "model": "m-1", "api": JOB_API},
                                  {"id": "pic", "kind": "image", "base_url": API, "api": presets.OPENAI_IMAGES}])
    vid, pic = cfg.generation
    assert vid.base_url == API and vid.timeout_s == config_mod.GENERATION_TIMEOUT["video"] and vid.keyring_account == "generation/vid"
    assert pic.timeout_s == 300 and "vid" not in cfg.endpoints  # not a chat endpoint
    with pytest.raises(config_mod.ConfigError):
        make_config(generation=[{"id": "x", "kind": "music", "base_url": API}])
    with pytest.raises(config_mod.ConfigError):
        make_config(generation=[{"id": "x", "kind": "video", "base_url": API, "api": {"auth": "basic"}}])
    with pytest.raises(config_mod.ConfigError, match="duplicate"):
        make_config(generation=[{"id": "x", "kind": "video", "base_url": API}, {"id": "x", "kind": "image", "base_url": API}])
    toml = config_mod.dump_toml({"generation": [{"id": "vid", "kind": "video", "base_url": API, "api": presets.BY_ID["ark-video"].api}]})
    import tomllib

    assert tomllib.loads(toml)["generation"][0]["api"] == presets.BY_ID["ark-video"].api  # written and read back as it was


def test_the_tools_are_offered_only_for_kinds_the_user_set_up(make_config):
    plain = make_config()
    assert not any(usable(n, plain, "general") for n in ("generate_video", "generate_image", "generate_audio"))
    cfg = make_config(generation=[{"id": "vid", "kind": "video", "base_url": API, "model": "m-1", "api": JOB_API}])
    assert usable("generate_video", cfg, "general") and usable("generate_video", cfg, "worker", team=True)
    assert not usable("generate_image", cfg, "general") and not usable("generate_audio", cfg, "worker", team=True)
    d = Daemon(cfg)
    assert "generate_video" in d.agents["doctor"].tools and "generate_image" not in d.agents["doctor"].tools
    guide = tools_guide([], cfg)
    assert "generate_video" in guide and "Fake" not in guide and "vid" in guide and "credit" in guide
    assert tools_guide([], plain) == ""


# --- an agent makes a file in the project -------------------------------------------------------------------------------------

def _video_task(make_config, model, approval):
    cfg = make_config({model: [{"tool_calls": [{"name": "generate_video", "arguments": {
        "prompt": "a red fox running through snow", "duration": 5, "aspect_ratio": "16:9", "name": "fox"}}]}, {"text": "made it"}]},
        generation=[{"id": "vid", "kind": "video", "name": "Fake Video", "base_url": API, "model": "m-1",
                     "api": {**JOB_API, "poll_s": 0.1, "poll_max_s": 0.2}}])
    return cfg


async def _run(cfg, transport, approval, decide=None):
    d = Daemon(cfg, poll_s=0.05)
    d.s.generation_transport = transport
    await d.start()
    try:
        sub = d.submit_task("doctor", "make a video", "make a short video of a fox", approval=approval)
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
        results = [e for e in d.s.journal.read(task_id=sub["task_id"]) if e["type"] == "tool_result"]
        return d, results, asked
    finally:
        await d.halt()


async def test_an_agent_makes_a_video_into_the_project_after_the_user_approves(make_config, project):
    seen, transport = job_service(states=("running", "succeeded"))
    cfg = _video_task(make_config, unique_model(), "auto")
    d, results, asked = await _run(cfg, transport, "auto", decide=True)
    assert asked and asked[0]["kind"] == "generate" and asked[0]["user_reason"] == "生成要用掉你在这个服务上的额度"
    assert asked[0]["args"]["duration"] == 5 and asked[0]["args"]["service"] == "Fake Video" and "fox" in asked[0]["args"]["prompt"]
    from codedoctor.desktop.computer_view import describe_cn

    card = describe_cn(asked[0])
    assert card.splitlines()[:3] == ["用 Fake Video 生成一段视频", "模型：m-1", "时长：5 秒"] and "画面比例：16:9" in card
    assert "价" not in card and "$" not in card  # no prices anywhere
    assert results[0]["data"]["ok"], results
    made = project / "generated" / "fox.mp4"
    assert made.read_bytes() == MP4
    text = str(d.s.journal.original(results[0])["payload"])
    assert "generated/fox.mp4" in text and "CodeCut" in text


async def test_a_refused_generation_sends_nothing(make_config, project):
    seen, transport = job_service()
    d, results, asked = await _run(_video_task(make_config, unique_model(), "auto"), transport, "auto", decide=False)
    assert asked and not results[0]["data"]["ok"] and seen == []
    assert not (project / "generated").exists() or not list((project / "generated").iterdir())


async def test_full_access_generates_without_asking(make_config, project):
    seen, transport = job_service(states=("succeeded",))
    d, results, asked = await _run(_video_task(make_config, unique_model(), "full"), transport, "full")
    assert results[0]["data"]["ok"] and not d.s.computer.actions(statuses=("pending_user",))
    assert [a for a in d.s.computer.actions() if a["kind"] == "generate"] == []
    assert (project / "generated" / "fox.mp4").exists() and seen


async def test_the_tool_refuses_before_asking_when_it_cannot_work(make_config, project):
    """No model chosen, an unknown service, data that may not leave the computer, a missing picture: said at once, nobody is
    asked and nothing is sent."""
    from codedoctor.agents.tools import TOOLS, ToolContext, execute_async

    cfg = make_config(generation=[{"id": "vid", "kind": "video", "name": "Fake Video", "base_url": API, "api": JOB_API},
                                  {"id": "vid2", "kind": "video", "base_url": API, "model": "m-2", "api": JOB_API}])
    d = Daemon(cfg)
    d.s.generation_transport = httpx.MockTransport(lambda r: pytest.fail("sent"))

    def ctx(data_class="internal"):
        return ToolContext(services=d.s, agent_id="doctor", role="general", task_id="task_x", model={}, call_entry_id="jrn_x",
                           thread_id="thr_x", known_agents=set(), data_class=data_class)

    tool = TOOLS["generate_video"]
    out = await execute_async(tool, ctx(), {"prompt": "a fox"})
    assert not out.ok and "not chosen a model" in out.content
    out = await execute_async(tool, ctx(), {"prompt": "a fox", "service": "nope"})
    assert not out.ok and "vid2" in out.content
    out = await execute_async(tool, ctx("local_only"), {"prompt": "a fox", "service": "vid2"})
    assert not out.ok and "local only" in out.content
    out = await execute_async(tool, ctx(), {"prompt": "a fox", "service": "vid2", "image": "missing.png"})
    assert not out.ok and "not a file" in out.content
    assert not d.s.computer.actions(statuses=("pending_user",))


# --- MiniMax speech: the voice in voice_setting, the audio as hex, refusals inside an HTTP 200 ------------------------

def test_minimax_speech_sends_the_voice_in_voice_setting_and_writes_the_hex_audio(tmp_path):
    seen = []
    mp3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(64))

    def minimax(request):
        seen.append(json.loads(request.content))
        assert request.url.path.endswith("/t2a_v2") and request.headers["authorization"] == f"Bearer {KEY}"
        return httpx.Response(200, json={"data": {"audio": mp3.hex(), "status": 2}, "extra_info": {"audio_format": "mp3"},
                                         "base_resp": {"status_code": 0, "status_msg": "success"}})

    gen = service(presets.BY_ID["minimax-speech"].api, kind="audio", model="speech-x")
    res = run(adapter.generate(gen, KEY, Request(prompt="你好，欢迎使用 Lumen"), tmp_path / "hello", transport=httpx.MockTransport(minimax)))
    assert res.path.name == "hello.mp3" and res.path.read_bytes() == mp3 and res.mime == "audio/mpeg"
    body = seen[0]
    assert body["model"] == "speech-x" and body["text"] == "你好，欢迎使用 Lumen" and body["stream"] is False
    assert body["voice_setting"]["voice_id"] == "male-qn-qingse"  # the preset's voice when the agent names none
    run(adapter.generate(gen, KEY, Request(prompt="hi", voice="English_expressive_narrator"), tmp_path / "hi", transport=httpx.MockTransport(minimax)))
    assert seen[1]["voice_setting"]["voice_id"] == "English_expressive_narrator"


def test_a_refusal_inside_an_http_200_is_an_error_with_the_services_words(tmp_path):
    def refused(request):
        return httpx.Response(200, json={"data": None, "base_resp": {"status_code": 1004, "status_msg": "authorization failed"}})

    gen = service(presets.BY_ID["minimax-speech"].api, kind="audio")
    with pytest.raises(GenerationError) as e:
        run(adapter.generate(gen, KEY, Request(prompt="hi"), tmp_path / "x", transport=httpx.MockTransport(refused)))
    assert "1004" in str(e.value) and "authorization failed" in str(e.value) and KEY not in str(e.value)
    assert not list(tmp_path.glob("x*"))

    def video_refused(request):  # the video preset checks the same code now
        return httpx.Response(200, json={"task_id": "", "base_resp": {"status_code": 2013, "status_msg": "invalid params"}})

    with pytest.raises(GenerationError) as e:
        run(adapter.generate(service(presets.BY_ID["minimax-video"].api), KEY, Request(prompt="w"), tmp_path / "v",
                             transport=httpx.MockTransport(video_refused)))
    assert "2013" in str(e.value) and "invalid params" in str(e.value)


def test_hex_that_is_not_hex_is_reported(tmp_path):
    def broken(request):
        return httpx.Response(200, json={"data": {"audio": "zz-not-hex"}, "base_resp": {"status_code": 0}})

    with pytest.raises(GenerationError, match="not hex"):
        run(adapter.generate(service(presets.BY_ID["minimax-speech"].api, kind="audio"), KEY, Request(prompt="hi"), tmp_path / "x",
                             transport=httpx.MockTransport(broken)))


# --- services on this computer: no approval (nothing is spent), local-only data may go to them ------------------------

def test_a_service_on_this_computer_is_local():
    from codedoctor import generation

    for url, local in (("http://127.0.0.1:7860", True), ("http://localhost:8880/v1", True), ("http://[::1]:8080/v1", True),
                       ("https://api.minimax.io/v1", False), ("http://192.168.1.5:7860", False), ("http://localhost.evil.com/v1", False)):
        assert generation.is_local(GenerationEndpoint(id="g", kind="image", base_url=url)) is local, url


def test_stable_diffusion_webui_draws_from_base64(tmp_path):
    png = b"\x89PNG\r\n\x1a\n" + bytes(32)
    sent = []

    def webui(request):
        sent.append(json.loads(request.content))
        assert request.url.path == "/sdapi/v1/txt2img" and "authorization" not in request.headers
        return httpx.Response(200, json={"images": [base64.b64encode(png).decode()], "parameters": {}})

    gen = GenerationEndpoint(id="sd", kind="image", base_url="http://127.0.0.1:7860", model="sd15", api=presets.BY_ID["sdwebui-image"].api)
    res = run(adapter.generate(gen, None, Request(prompt="a lighthouse at dawn", aspect_ratio="16:9"), tmp_path / "lh",
                               transport=httpx.MockTransport(webui)))
    assert res.path.suffix == ".png" and res.path.read_bytes() == png
    assert sent[0]["prompt"] == "a lighthouse at dawn" and sent[0]["steps"] == 25
    assert sent[0]["override_settings"] == {"sd_model_checkpoint": "sd15"} and sent[0]["width"] > sent[0]["height"]
    assert adapter._names([{"title": "sd15.safetensors [6ce0]", "model_name": "sd15"}]) == ["sd15"]  # the WebUI's model list
