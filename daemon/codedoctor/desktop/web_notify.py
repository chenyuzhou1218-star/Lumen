"""设置 → 通知与遥控 (web/src/Automation.jsx, codedoctor/notify.py). A secret typed in the page comes here once and goes
straight to Windows Credential Manager; the page only ever hears whether one is saved. 发一条测试 sends one fixed line,
nothing of the project. Changes apply at once: there is nothing to 保存."""

from __future__ import annotations

import re
import time

from codedoctor import notify
from codedoctor.desktop import locale

t = locale.t
MINUTES = ((0, "每个任务"), (1, "超过 1 分钟的"), (2, "超过 2 分钟的"), (5, "超过 5 分钟的"), (15, "超过 15 分钟的"), (60, "超过 1 小时的"))
SECURITY = (("ssl", "SSL（常用端口 465）"), ("starttls", "STARTTLS（常用端口 587）"), ("none", "不加密"))
EVENTS = (("done", "做完了"), ("failed", "没做完或出错"), ("approval", "需要我同意"), ("schedule", "定时任务的报告"))
SETTABLE = {"telegram.on": bool, "telegram.remote": bool, "email.on": bool, "email.host": str, "email.port": int,
            "email.security": str, "email.user": str, "email.sender": str, "email.to": str, "wecom.on": bool,
            "events.done": bool, "events.failed": bool, "events.approval": bool, "events.schedule": bool, "min_minutes": int}
_code: dict = {}


class Refused(ValueError):
    pass


def _phone(win):
    return getattr(win, "phone", None)


def state(win) -> dict:
    conf = notify.load()
    phone = _phone(win)
    last = phone.notifier.last if phone else {}
    code = _code.get("code") if _code.get("until", 0) > time.time() else ""
    tg, em = conf["telegram"], conf["email"]
    return {
        "telegram": {"on": tg["on"], "remote": tg["remote"], "saved": bool(notify.get_secret("telegram")),
                     "bound": bool(tg["chat_id"]), "chat_name": tg.get("chat_name") or "", "code": code,
                     "error": (phone.remote.error if phone else "") if tg["on"] else "", "last": last.get("telegram")},
        "email": {**{k: em[k] for k in ("on", "host", "port", "security", "user", "sender", "to")},
                  "saved": bool(notify.get_secret("email")), "last": last.get("email")},
        "wecom": {"on": conf["wecom"]["on"], "saved": bool(notify.get_secret("wecom")), "last": last.get("wecom")},
        "events": conf["events"], "min_minutes": conf.get("min_minutes", 2),
        "minutes": [{"value": v, "label": t(x)} for v, x in MINUTES],
        "security": [{"value": v, "label": t(x)} for v, x in SECURITY],
        "event_names": [{"value": v, "label": t(x)} for v, x in EVENTS],
    }


def act(win, action: str, data: dict) -> dict:
    try:
        conf = notify.load()
        if action == "notify_set":
            key, value = str(data.get("key", "")), data.get("value")
            kind = SETTABLE.get(key)
            if kind is None:
                raise Refused(t("没有这个设置：") + key)
            try:
                value = kind(value)
            except (TypeError, ValueError):
                raise Refused(t("这个值不对：") + str(value)) from None
            if key == "email.security" and value not in dict(SECURITY):
                raise Refused(t("没有这个选项：") + value)
            head, _, rest = key.partition(".")
            if rest:
                conf[head][rest] = value
            else:
                conf[head] = value
            notify.save(conf)
            return {"note": ""}
        if action == "notify_secret":
            channel, value = str(data.get("channel", "")), str(data.get("value", "")).strip()
            if channel not in notify.CHANNELS:
                raise Refused(t("没有这个渠道：") + channel)
            if not value:
                raise Refused(t("先填写再保存"))
            if channel == "telegram" and not re.fullmatch(r"\d{5,}:[A-Za-z0-9_-]{20,}", value):
                raise Refused(t("这不像 Telegram 机器人的 token：它应该像 123456789:AA…（BotFather 给的那一串）"))
            if channel == "wecom" and not value.startswith("https://"):
                raise Refused(t("机器人的地址应该以 https:// 开头（在群机器人的设置里复制 Webhook 地址）"))
            try:
                notify.set_secret(channel, value)
            except Exception as e:
                raise Refused(t("没能存进 Windows 凭据管理器：") + type(e).__name__) from None
            if channel == "telegram" and conf["telegram"]["chat_id"]:
                conf["telegram"]["chat_id"] = conf["telegram"]["chat_name"] = ""  # another bot: bind again
                notify.save(conf)
            return {"note": t("已保存到 Windows 凭据管理器")}
        if action == "notify_drop":
            channel = str(data.get("channel", ""))
            if channel not in notify.CHANNELS:
                raise Refused(t("没有这个渠道：") + channel)
            notify.drop_secret(channel)
            return {"note": t("已删除")}
        if action == "notify_code":
            if not notify.get_secret("telegram"):
                raise Refused(t("先保存机器人的 token"))
            code = notify.new_code()
            _code.update(code=code, until=time.time() + notify.CODE_TTL)
            if not conf["telegram"]["on"]:
                conf["telegram"]["on"] = True
                notify.save(conf)
            phone = _phone(win)
            if phone:
                phone.remote.start()
            return {"note": ""}
        if action == "notify_unbind":
            conf["telegram"]["chat_id"] = conf["telegram"]["chat_name"] = ""
            notify.save(conf)
            return {"note": t("已解除绑定")}
    except Refused as e:
        return {"error": str(e)}
    return {"error": t("没有这个操作：") + action}


def probe(win, data: dict, done) -> None:
    """发一条测试: one fixed line on one channel, off the window's thread; done() runs on the window's thread."""
    import asyncio

    from codedoctor.desktop.settings_view import run_async

    channel = str(data.get("channel", ""))
    phone = _phone(win)
    notifier = phone.notifier if phone else notify.Notifier()
    text = t("这是 Lumen 的测试消息：能收到就说明设置好了。")

    async def go():
        return await asyncio.to_thread(notifier.send_to, channel, f"Lumen · {win.cfg.name}", text)

    def answered(res):
        if isinstance(res, Exception):
            why = t(str(res))
            notifier.last[channel] = {"ok": False, "at": time.time(), "why": why}
            done({"ok": False, "text": t("没有发出去：") + why})
            return
        notifier.last[channel] = {"ok": True, "at": time.time()}
        done({"ok": True, "text": t("已发出，看看手机或邮箱")})
    run_async(go(), answered)
