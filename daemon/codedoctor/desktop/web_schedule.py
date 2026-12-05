"""设置 → 定时任务 (web/src/Settings.jsx, codedoctor/schedule.py): the list, and what its buttons do. A task is made with
the model or 综合模式 tier and the approval chosen in the message box right now - the same as a message sent now would get."""

from __future__ import annotations

from datetime import datetime

from codedoctor import choice, schedule
from codedoctor.desktop import locale

t = locale.t
WEEKDAYS = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
STATUS = {"running": "正在运行", "done": "做完了", "failed": "没做完", "stopped": "停下了", "missed": "错过了",
          "error": "没能开始", "handed": "交给另一个窗口"}
APPROVAL = {"ask": "请求批准", "auto": "帮我审查", "full": "完全放开"}


def describe(when: dict) -> str:
    kind = when.get("kind")
    if kind == "daily":
        return t("每天 {0}").replace("{0}", when["time"])
    if kind == "weekly":
        days = when.get("days") or []
        names = t("工作日") if days == [0, 1, 2, 3, 4] else "、".join(t(WEEKDAYS[d]) for d in days)
        return t("每周 {0} {1}").replace("{0}", names).replace("{1}", when["time"])
    if kind == "hours":
        return t("每隔 {0} 小时").replace("{0}", str(when["hours"]))
    if kind == "once":
        return t("只一次：{0}").replace("{0}", when_text(when.get("at")))
    return ""


def when_text(at: str | None) -> str:
    d = schedule.parse_time(at)
    if d is None:
        return ""
    today = datetime.now().date()
    day = t("今天") if d.date() == today else t("明天") if (d.date() - today).days == 1 else \
        t("{0}月{1}日").replace("{0}", str(d.month)).replace("{1}", str(d.day))
    return f"{day} {t(WEEKDAYS[d.weekday()])} {d:%H:%M}"


def _run(run: dict | None) -> dict | None:
    if not run:
        return None
    return {"at": when_text(run.get("at")), "status": run.get("status"), "label": t(STATUS.get(run.get("status"), "")),
            "text": t(run.get("text") or ""), "task_id": run.get("task_id") or ""}


def state(win) -> dict:
    here = str(win.cfg.source or "")
    items = []
    for task in schedule.load():
        mine = schedule._same(task.get("config"), here)
        items.append({
            "id": task["id"], "name": task["name"], "text": task["text"], "when": task["when"], "describe": describe(task["when"]),
            "project": task.get("project", ""), "here": mine, "paused": task.get("paused", False),
            "next": when_text(task.get("next_at")) if not task.get("paused") else "", "model": choice.label(task.get("pick"), task.get("level"), t),
            "approval": task.get("approval", "ask"), "catch_up": task.get("catch_up", True), "notify": task.get("notify", True),
            "last": _run(task.get("last")),
            "missed": _run(task.get("missed")) if (task.get("missed") or {}).get("at", "") > (task.get("last") or {}).get("at", "") else None,
            "history": [_run(h) for h in (task.get("history") or [])[:6]]})
    items.sort(key=lambda i: (not i["here"], i["paused"], i["name"]))
    c = win.home.composer
    return {"items": items, "can_add": bool(here), "project": win.cfg.name,
            "pick": choice.label(c.model_choice, c.level, t) if c.model_choice else "",
            "approvals": [{"value": k, "label": t(v)} for k, v in APPROVAL.items()],
            "weekdays": [{"value": i, "label": t(d)} for i, d in enumerate(WEEKDAYS)],
            "kinds": [{"value": "daily", "label": t("每天")}, {"value": "weekly", "label": t("每周")},
                      {"value": "hours", "label": t("每隔几小时")}, {"value": "once", "label": t("只一次")}]}


class Refused(ValueError):
    pass


def _pick(win) -> dict:
    c = win.home.composer
    if not c.model_choice:
        raise Refused(t("先在输入框右下角选一个模型：定时任务用它运行。"))
    return {"pick": dict(c.model_choice), "level": c.level or None, "agent": c.mode_agent()}


def act(win, action: str, data: dict) -> dict:
    """Returns a note for the page (the settings page asks for its state again)."""
    try:
        if action == "sched_add":
            if not win.cfg.source:
                raise Refused(t("这个窗口没有从配置文件启动，不能建定时任务。"))
            given = {"approval": win.home.composer.approval, **{k: v for k, v in data.items() if v is not None}}
            task = schedule.add({**given, **_pick(win)}, project=win.cfg.name, config=str(win.cfg.source))
            return {"note": t("已建好定时任务，下次运行：{0}").replace("{0}", when_text(task.get("next_at")))}
        if action == "sched_update":
            extra = _pick(win) if data.get("use_current_pick") else {}
            fields = {k: v for k, v in data.items() if k in schedule.FIELDS}
            schedule.update(str(data["id"]), {**fields, **extra})
            return {"note": t("已保存")}
        if action == "sched_pause":
            schedule.update(str(data["id"]), {"paused": bool(data.get("paused"))})
            return {"note": t("已暂停") if data.get("paused") else t("已继续")}
        if action == "sched_delete":
            schedule.remove(str(data["id"]))
            return {"note": t("已删除")}
        if action == "sched_run":
            task = schedule.get(str(data["id"]))
            if task is None:
                raise Refused(t("没有这个定时任务了。"))
            out = win.scheduler.fire(task)
            if not out.get("ok"):
                raise Refused(t("没有开始。原因：") + t(out.get("why") or ""))
            return {"note": t("已开始运行，做完后报告在聊天里")}
        if action == "sched_open":
            task = schedule.get(str(data["id"]))
            tid = str(data.get("task_id") or "")
            if task is None or not tid:
                raise Refused(t("没有这个定时任务了。"))
            if schedule._same(task.get("config"), str(win.cfg.source or "")):
                win.open_task(tid)
            else:
                win.switch_project(task["config"], tid)
            return {"note": ""}
    except Refused as e:
        return {"error": str(e)}
    except (ValueError, KeyError) as e:
        return {"error": t(str(e).strip("'\"")) if str(e) else t("没有改成")}
    return {"error": t("没有这个操作：") + action}
