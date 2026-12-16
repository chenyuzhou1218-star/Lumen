"""通知与遥控: tell the user's phone when a long task ends, fails or needs their yes, and take a few commands back.

Channels: a Telegram bot, e-mail over SMTP, a WeCom (企业微信) group robot. What the user chose - which channels, which
events, the chat bound for remote control - is in CODEDOCTOR_HOME/notify.json. The secrets (the bot token, the SMTP
password, the robot's webhook address, which holds its key) are in Windows Credential Manager under the service
"codedoctor", accounts "notify/telegram", "notify/email" and "notify/wecom", never in that file or a log.

Remote control is Telegram only: a thread long-polls the bot (getUpdates) and hands each message from THE bound chat to
the window (desktop/phone.py). A chat is bound once, with the one-time code the settings page shows; every other chat
is ignored without an answer. Nothing here sends anything unless the user turned the channel on and gave its secret.

Every network call goes through `http` / `smtp`, which tests replace with stand-ins: tests never reach a real server.
"""

from __future__ import annotations

import json
import os
import secrets as pysecrets
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.request
from email.message import EmailMessage
from pathlib import Path

CHANNELS = ("telegram", "email", "wecom")
EVENTS = ("done", "failed", "approval", "schedule")
SERVICE = "codedoctor"
TELEGRAM_API = os.environ.get("LUMEN_TELEGRAM_API", "https://api.telegram.org")
CODE_TTL = 600  # a binding code is good for ten minutes
_lock = threading.RLock()


def home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


DEFAULTS = {
    "telegram": {"on": False, "chat_id": "", "chat_name": "", "remote": True},
    "email": {"on": False, "host": "", "port": 465, "security": "ssl", "user": "", "sender": "", "to": ""},
    "wecom": {"on": False},
    "events": {"done": True, "failed": True, "approval": True, "schedule": True},
    "min_minutes": 2,  # 做完 / 没做完 only for tasks that took at least this long (0: every task)
}


def _when_free(do):
    """Windows (a virus scanner, mostly) can hold a file that was just written for a moment: try again for about a second."""
    for wait in (0.02, 0.05, 0.1, 0.2, 0.3, 0.4):
        try:
            return do()
        except PermissionError:
            time.sleep(wait)
    return do()


def load() -> dict:
    """The saved settings over DEFAULTS. A file held for a moment is waited for, not taken for "nothing set up": that dropped
    the user's messages, and a save after it would have dropped their settings."""
    try:
        saved = json.loads(_when_free(lambda: (home() / "notify.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        saved = {}
    out = json.loads(json.dumps(DEFAULTS))
    for k, v in (saved if isinstance(saved, dict) else {}).items():
        if isinstance(out.get(k), dict) and isinstance(v, dict):
            out[k].update({kk: vv for kk, vv in v.items() if kk in out[k]})
        elif k in out:
            out[k] = v
    return out


def save(conf: dict) -> None:
    with _lock:
        p = home() / "notify.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=1), encoding="utf-8")
        _when_free(lambda: os.replace(tmp, p))


# --- secrets: Windows Credential Manager -----------------------------------------------------------------------------

def _keyring():
    try:
        import keyring

        return keyring
    except Exception:
        return None


def get_secret(channel: str) -> str | None:
    kr = _keyring()
    if kr is None:
        return None
    try:
        return kr.get_password(SERVICE, f"notify/{channel}") or None
    except Exception:
        return None


def set_secret(channel: str, value: str) -> None:
    kr = _keyring()
    if kr is None:
        raise RuntimeError("the system credential store is not available")
    kr.set_password(SERVICE, f"notify/{channel}", value)


def drop_secret(channel: str) -> None:
    kr = _keyring()
    if kr is not None and kr.get_password(SERVICE, f"notify/{channel}") is not None:
        kr.delete_password(SERVICE, f"notify/{channel}")


# --- sending ---------------------------------------------------------------------------------------------------------

class SendError(Exception):
    pass


def post_json(url: str, payload: dict, timeout: float = 20) -> dict:
    """POST JSON, answer JSON. The one place this module goes to the network over HTTP (tests replace it)."""
    req = urllib.request.Request(url, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json; charset=utf-8"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (the user's own bot / robot address)
            return json.loads(r.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as e:
        try:
            return json.loads(e.read().decode("utf-8") or "{}")
        except ValueError:
            raise SendError(f"HTTP {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise SendError(str(getattr(e, "reason", e))) from None


def _clean_error(text: str, secret: str | None) -> str:
    """An error said to the user never carries the secret (a token is part of Telegram's URL)."""
    return text.replace(secret, "•••") if secret else text


def telegram_send(token: str, chat_id: str, text: str, buttons: list[list[dict]] | None = None, http=None) -> dict:
    payload: dict = {"chat_id": chat_id, "text": text[:4000], "disable_web_page_preview": True}
    if buttons:
        payload["reply_markup"] = {"inline_keyboard": buttons}
    try:
        r = (http or post_json)(f"{TELEGRAM_API}/bot{token}/sendMessage", payload)
    except SendError as e:
        raise SendError(_clean_error(str(e), token)) from None
    if not r.get("ok"):
        raise SendError(_clean_error(str(r.get("description") or "Telegram 拒绝了这条消息"), token))
    return r


def wecom_send(url: str, text: str, http=None) -> dict:
    if not url.startswith("https://"):
        raise SendError("机器人的地址应该以 https:// 开头")
    r = (http or post_json)(url, {"msgtype": "text", "text": {"content": text[:2000]}})
    if r.get("errcode") not in (0, None):
        raise SendError(str(r.get("errmsg") or r.get("errcode")))
    return r


def email_send(conf: dict, password: str | None, subject: str, text: str, smtp=None) -> None:
    host, port = str(conf.get("host") or ""), int(conf.get("port") or 0)
    to = [a.strip() for a in str(conf.get("to") or "").replace(";", ",").split(",") if a.strip()]
    sender = str(conf.get("sender") or conf.get("user") or "")
    if not host or not port or not to or not sender:
        raise SendError("填写 SMTP 服务器、端口、发件人和收件人")
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject[:200], sender, ", ".join(to)
    msg.set_content(text)
    security = conf.get("security") or "ssl"
    try:
        if smtp is not None:
            server = smtp(host, port, security)
        elif security == "ssl":
            server = smtplib.SMTP_SSL(host, port, timeout=20, context=ssl.create_default_context())
        else:
            server = smtplib.SMTP(host, port, timeout=20)
        with server:
            if security == "starttls":
                server.starttls(context=ssl.create_default_context())
            if conf.get("user") and password:
                server.login(str(conf["user"]), password)
            server.send_message(msg)
    except (smtplib.SMTPException, OSError) as e:
        raise SendError(_clean_error(f"{type(e).__name__}: {e}", password)) from None


class Notifier:
    """Sends on every channel the user turned on, in a thread of its own: a slow network never stops the window.
    `last` holds each channel's last outcome for the settings page."""

    def __init__(self, http=None, smtp=None):
        self.http, self.smtp = http, smtp
        self.last: dict[str, dict] = {}

    def ready(self, conf: dict | None = None) -> list[str]:
        conf = conf or load()
        out = []
        if conf["telegram"]["on"] and conf["telegram"]["chat_id"] and get_secret("telegram"):
            out.append("telegram")
        if conf["email"]["on"] and conf["email"]["host"] and conf["email"]["to"]:
            out.append("email")
        if conf["wecom"]["on"] and get_secret("wecom"):
            out.append("wecom")
        return out

    def send_to(self, channel: str, subject: str, text: str, buttons=None, conf: dict | None = None) -> None:
        """One channel, now, in this thread: raises SendError saying why it did not go."""
        conf = conf or load()
        if channel == "telegram":
            token, chat = get_secret("telegram"), conf["telegram"]["chat_id"]
            if not token:
                raise SendError("还没有保存机器人的 token")
            if not chat:
                raise SendError("还没有绑定聊天：先生成绑定码，发给你的机器人")
            telegram_send(token, chat, f"{subject}\n{text}".strip(), buttons, http=self.http)
        elif channel == "email":
            email_send(conf["email"], get_secret("email"), subject, text, smtp=self.smtp)
        elif channel == "wecom":
            url = get_secret("wecom")
            if not url:
                raise SendError("还没有保存机器人的地址")
            wecom_send(url, f"{subject}\n{text}".strip(), http=self.http)
        else:
            raise SendError(f"unknown channel {channel!r}")

    def event(self, kind: str, subject: str, text: str, buttons=None, wait: bool = False) -> list[str]:
        """An event the user may want on the phone: sent where they asked for it. Returns the channels it goes to."""
        conf = load()
        if not conf["events"].get(kind, False):
            return []
        channels = self.ready(conf)

        def go():
            for ch in channels:
                try:
                    self.send_to(ch, subject, text, buttons if ch == "telegram" else None, conf)
                    self.last[ch] = {"ok": True, "at": time.time()}
                except SendError as e:
                    self.last[ch] = {"ok": False, "at": time.time(), "why": str(e)}
        if channels:
            if wait:
                go()
            else:
                threading.Thread(target=go, name="lumen-notify", daemon=True).start()
        return channels


# --- remote control: Telegram ----------------------------------------------------------------------------------------

_codes: dict[str, float] = {}


def new_code() -> str:
    """A one-time six-digit code the user sends to their bot to bind their chat."""
    code = f"{pysecrets.randbelow(10**6):06d}"
    _codes.clear()
    _codes[code] = time.time() + CODE_TTL
    return code


def _take_code(text: str) -> bool:
    words = text.replace("/start", " ").replace("/bind", " ").split()
    for w in words:
        if _codes.get(w, 0) > time.time():
            _codes.clear()
            return True
    return False


class TelegramRemote:
    """Long-polls the bot. `handle(text, reply)` gets each message of the bound chat (in this thread: the window's side
    passes it on to its own thread); `reply(text, buttons=None)` answers in that chat. Buttons under a notification
    come back as their data ("approve:act_..."). Anything from another chat is dropped."""

    def __init__(self, handle, http=None, poll_timeout: int = 25):
        self.handle, self.http, self.poll_timeout = handle, http, poll_timeout
        self.offset = 0
        self.stop_event = threading.Event()
        self.thread: threading.Thread | None = None
        self.error = ""

    def start(self) -> None:
        if self.thread and self.thread.is_alive():
            return
        self.stop_event.clear()
        self.thread = threading.Thread(target=self._run, name="lumen-telegram", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.stop_event.set()

    def _call(self, token: str, method: str, payload: dict) -> dict:
        try:
            return (self.http or post_json)(f"{TELEGRAM_API}/bot{token}/{method}", payload)
        except SendError as e:
            raise SendError(_clean_error(str(e), token)) from None

    def _run(self) -> None:
        while not self.stop_event.is_set():
            conf = load()
            token = get_secret("telegram") if conf["telegram"]["on"] and conf["telegram"]["remote"] else None
            if not token:
                self.stop_event.wait(5)
                continue
            try:
                self.poll_once(token, conf)
                self.error = ""
            except SendError as e:
                self.error = str(e)
                self.stop_event.wait(10)

    def poll_once(self, token: str, conf: dict | None = None) -> int:
        """One getUpdates; returns how many updates were read."""
        conf = conf or load()
        r = self._call(token, "getUpdates", {"offset": self.offset, "timeout": self.poll_timeout,
                                             "allowed_updates": ["message", "callback_query"]})
        if not r.get("ok"):
            raise SendError(str(r.get("description") or "getUpdates refused"))
        updates = r.get("result") or []
        for u in updates:
            self.offset = max(self.offset, int(u.get("update_id", 0)) + 1)
            self._one(token, conf, u)
        return len(updates)

    def _one(self, token: str, conf: dict, u: dict) -> None:
        bound = str(conf["telegram"].get("chat_id") or "")
        if "callback_query" in u:
            q = u["callback_query"]
            chat = str(((q.get("message") or {}).get("chat") or {}).get("id", ""))
            if not bound or chat != bound:
                return
            self._call(token, "answerCallbackQuery", {"callback_query_id": q.get("id")})
            self.handle(str(q.get("data") or ""), self._replier(token, chat))
            return
        m = u.get("message") or {}
        chat_info = m.get("chat") or {}
        chat, text = str(chat_info.get("id", "")), str(m.get("text") or "").strip()
        if not chat or not text:
            return
        if not bound:
            if chat_info.get("type") == "private" and _take_code(text):
                conf["telegram"]["chat_id"] = chat
                conf["telegram"]["chat_name"] = str(chat_info.get("username") or chat_info.get("first_name") or "")
                save(conf)
                self.handle("/bound", self._replier(token, chat))
            return  # an unbound bot answers nobody
        if chat != bound:
            return
        self.handle(text, self._replier(token, chat))

    def _replier(self, token: str, chat: str):
        def reply(text: str, buttons=None) -> None:
            try:
                telegram_send(token, chat, text, buttons, http=self.http)
            except SendError as e:
                self.error = str(e)
        return reply
