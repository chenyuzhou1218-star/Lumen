"""通知与遥控 (codedoctor/notify.py, desktop/phone.py, desktop/web_notify.py): every channel sends what it should and
nothing else, secrets stay in the credential store (here a dict), remote control answers only the bound chat, and the
phone's commands do in the window what the user's own clicks would. No real server is ever reached: a local stand-in
plays Telegram, a class plays SMTP."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from codedoctor import notify

TOKEN = "123456789:AAFakeTokenForTestsOnly_xyz"


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    store: dict[str, str] = {}
    monkeypatch.setattr(notify, "get_secret", lambda ch: store.get(ch))
    monkeypatch.setattr(notify, "set_secret", lambda ch, v: store.__setitem__(ch, v))
    monkeypatch.setattr(notify, "drop_secret", lambda ch: store.pop(ch, None))
    return store


class FakeTelegram:
    """Plays the Bot API over HTTP on 127.0.0.1: records what was sent, hands out queued updates."""

    def __init__(self):
        self.sent: list[tuple[str, dict]] = []
        self.updates: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])).decode("utf-8"))
                method = self.path.rsplit("/", 1)[-1]
                fake.sent.append((self.path, body))
                if method == "getUpdates":
                    out, fake.updates = {"ok": True, "result": fake.updates}, []
                elif "bad" in self.path:
                    out = {"ok": False, "description": "Unauthorized"}
                else:
                    out = {"ok": True, "result": {}}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.server = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"

    def methods(self):
        return [p.rsplit("/", 1)[-1] for p, _ in self.sent]


@pytest.fixture
def tg(monkeypatch):
    fake = FakeTelegram()
    monkeypatch.setattr(notify, "TELEGRAM_API", fake.url)
    yield fake
    fake.server.shutdown()


def test_telegram_sends_over_http_and_never_says_the_token(tg):
    notify.telegram_send(TOKEN, "42", "你好", [[{"text": "同意", "callback_data": "approve:act_1"}]])
    path, body = tg.sent[0]
    assert path == f"/bot{TOKEN}/sendMessage" and body["chat_id"] == "42" and body["text"] == "你好"
    assert body["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "approve:act_1"
    with pytest.raises(notify.SendError) as e:
        notify.telegram_send(TOKEN + "bad", "42", "x")
    assert "Unauthorized" in str(e.value) and TOKEN not in str(e.value)


def test_email_and_wecom(monkeypatch):
    sent = []

    class SMTP:
        def __init__(self, host, port, security):
            sent.append(("open", host, port, security))

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self, context=None):
            sent.append(("starttls",))

        def login(self, user, password):
            sent.append(("login", user, password))

        def send_message(self, msg):
            sent.append(("send", msg["To"], msg["Subject"], msg.get_content().strip()))

    conf = {"host": "smtp.example.com", "port": 587, "security": "starttls", "user": "me@example.com", "sender": "", "to": "a@x.com; b@x.com"}
    notify.email_send(conf, "app-pass", "Lumen · site", "做完了", smtp=SMTP)
    assert sent == [("open", "smtp.example.com", 587, "starttls"), ("starttls",), ("login", "me@example.com", "app-pass"),
                    ("send", "a@x.com, b@x.com", "Lumen · site", "做完了")]
    with pytest.raises(notify.SendError):
        notify.email_send({**conf, "to": ""}, None, "s", "t", smtp=SMTP)
    posted = []
    notify.wecom_send("https://qyapi.weixin.qq.com/cgi-bin/webhook/send?key=k", "hi", http=lambda u, p: posted.append((u, p)) or {"errcode": 0})
    assert posted[0][1] == {"msgtype": "text", "text": {"content": "hi"}}
    with pytest.raises(notify.SendError):
        notify.wecom_send("http://example.com/hook", "hi", http=lambda u, p: {})


def test_an_event_goes_only_where_and_when_the_user_asked(home, tg):
    n = notify.Notifier()
    assert n.event("done", "s", "t", wait=True) == []  # nothing set up: nothing sent
    home["telegram"] = TOKEN
    conf = notify.load()
    conf["telegram"].update(on=True, chat_id="42")
    conf["events"]["done"] = False
    notify.save(conf)
    assert n.event("done", "s", "t", wait=True) == []
    assert n.event("failed", "Lumen · site", "⚠ 没做完：x", wait=True) == ["telegram"]
    assert tg.sent[-1][1]["text"] == "Lumen · site\n⚠ 没做完：x" and n.last["telegram"]["ok"]


def test_settings_held_for_a_moment_are_waited_for_not_taken_for_empty(home, monkeypatch):
    conf = notify.load()
    conf["telegram"].update(on=True, chat_id="42")
    notify.save(conf)
    real, held = notify.Path.read_text, [2]

    def read_text(self, *a, **kw):
        if self.name == "notify.json" and held[0]:
            held[0] -= 1
            raise PermissionError(13, "in use by another process")
        return real(self, *a, **kw)
    monkeypatch.setattr(notify.Path, "read_text", read_text)
    assert notify.load()["telegram"]["chat_id"] == "42" and held[0] == 0


def test_remote_binds_one_chat_with_the_code_and_ignores_everyone_else(home, tg):
    home["telegram"] = TOKEN
    conf = notify.load()
    conf["telegram"]["on"] = True
    notify.save(conf)
    heard = []
    remote = notify.TelegramRemote(lambda text, reply: (heard.append(text), reply("ok:" + text)), poll_timeout=0)
    code = notify.new_code()
    tg.updates = [{"update_id": 1, "message": {"chat": {"id": 7, "type": "private"}, "text": "/new 删库"}},  # not bound yet
                  {"update_id": 2, "message": {"chat": {"id": 9, "type": "group"}, "text": code}},     # a group: never
                  {"update_id": 3, "message": {"chat": {"id": 42, "type": "private", "username": "me"}, "text": f"/start {code}"}}]
    assert remote.poll_once(TOKEN) == 3
    assert heard == ["/bound"] and notify.load()["telegram"]["chat_id"] == "42" and notify.load()["telegram"]["chat_name"] == "me"
    tg.updates = [{"update_id": 4, "message": {"chat": {"id": 7, "type": "private"}, "text": "进度"}},
                  {"update_id": 5, "message": {"chat": {"id": 42, "type": "private"}, "text": "进度"}},
                  {"update_id": 6, "callback_query": {"id": "cb", "data": "approve:act_1", "message": {"chat": {"id": 42}}}},
                  {"update_id": 7, "callback_query": {"id": "cb2", "data": "approve:act_1", "message": {"chat": {"id": 7}}}}]
    remote.poll_once(TOKEN)
    assert heard == ["/bound", "进度", "approve:act_1"]
    replies = [b for p, b in tg.sent if p.endswith("sendMessage")]
    assert {r["chat_id"] for r in replies} == {"42"}  # chat 7 never got a word
    assert remote.offset == 8 and "answerCallbackQuery" in tg.methods()
    assert not notify._take_code(code)  # the code was used up


def test_settings_keep_secrets_in_the_store_and_never_show_them(home):
    from codedoctor.desktop import web_notify

    win = type("W", (), {"cfg": type("C", (), {"name": "site"})()})()
    assert "error" in web_notify.act(win, "notify_secret", {"channel": "telegram", "value": "not a token"})
    from codedoctor.desktop import here

    assert web_notify.act(win, "notify_secret", {"channel": "telegram", "value": TOKEN}) == {"note": here.words("已保存到 Windows 凭据管理器", "zh")}
    assert home["telegram"] == TOKEN
    assert "error" in web_notify.act(win, "notify_secret", {"channel": "wecom", "value": "http://x"})
    web_notify.act(win, "notify_code", {})
    st = web_notify.state(win)
    assert st["telegram"]["saved"] and len(st["telegram"]["code"]) == 6 and st["telegram"]["on"]
    assert TOKEN not in json.dumps(st)
    assert "error" in web_notify.act(win, "notify_set", {"key": "telegram.chat_id", "value": "666"})  # binding only by the code
    web_notify.act(win, "notify_set", {"key": "min_minutes", "value": 5})
    assert notify.load()["min_minutes"] == 5
    web_notify.act(win, "notify_drop", {"channel": "telegram"})
    assert "telegram" not in home


def test_the_phone_in_the_window(qapp, window, home, monkeypatch):  # noqa: F811
    """A finished task is told, an approval comes with buttons and is decided from the phone, 进度 / 停止 / a new task work."""
    from test_web_shell import pump

    from codedoctor import interface
    from codedoctor.desktop import prefs as ui_prefs

    win = window
    win.phone.remote.stop()  # the window's own listener: never towards a real server in a test
    monkeypatch.setattr(notify, "TELEGRAM_API", "http://127.0.0.1:9")
    sent = []
    win.phone.notifier.http = lambda url, payload: sent.append((url, payload)) or {"ok": True}
    home["telegram"] = TOKEN
    conf = notify.load()
    conf["telegram"].update(on=True, chat_id="42")
    conf["min_minutes"] = 0
    notify.save(conf)
    win.phone.watch(win.d.recent_tasks(50))  # what runs now is known
    ui = ui_prefs.load()
    ui["last_pick"] = {"endpoint": "fake", "model": "set-demo"}
    ui_prefs.save(ui)
    replies = []
    win.phone.handle("修一下登录页", lambda text, buttons=None: replies.append(text))
    assert replies[-1].startswith("已交给 Lumen：修一下登录页")
    tid = replies[-1].rsplit("(", 1)[1].rstrip(")")
    assert win.d.task(tid)["title"] == "📱 修一下登录页"
    win.phone.handle("进度", lambda text, buttons=None: replies.append(text))
    assert "修一下登录页" in replies[-1] or "现在没有正在做的任务" in replies[-1]
    assert pump(qapp, 20, until=lambda: interface.settled(win.d.s, tid))
    win.phone.watch(win.d.recent_tasks(50))
    assert pump(qapp, 5, until=lambda: any("做完了" in p["text"] or "没做完" in p["text"] for _, p in sent))
    assert all(p["chat_id"] == "42" for _, p in sent)

    decided = []

    class Gate:
        def actions(self, statuses=()):
            return [{"id": "act_9", "agent": "lumen", "kind": "shell", "args": {"command": "rm -rf build"}, "user_reason": "清理"}]

        def user_decides(self, action_id, approve, note=""):
            decided.append((action_id, approve, note))

    win.d.s.computer = Gate()
    win.phone.watch(win.d.recent_tasks(50))
    assert pump(qapp, 5, until=lambda: any("需要你同意" in p["text"] for _, p in sent))
    ask = next(p for _, p in sent if "需要你同意" in p["text"])
    assert ask["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == "approve:act_9"
    win.phone.handle("approve:act_9", lambda text, buttons=None: replies.append(text))
    assert decided == [("act_9", True, "decided on the phone (Telegram)")] and replies[-1] == "已同意"
    win.phone.handle("拒绝", lambda text, buttons=None: replies.append(text))
    assert decided[-1][:2] == ("act_9", False)
    win.phone.handle("停止", lambda text, buttons=None: replies.append(text))
    assert replies[-1] == "现在没有正在做的任务"


from test_web_settings import keys, window  # noqa: E402,F401
from test_web_shell import qapp  # noqa: E402,F401
