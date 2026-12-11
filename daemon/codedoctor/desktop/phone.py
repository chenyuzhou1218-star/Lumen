"""The window's side of 通知与遥控 (codedoctor/notify.py): what goes to the phone, and what the phone may do.

To the phone: a task the user sent that ended (做完了 / 没做完) after taking at least the minutes they chose, an action
waiting for their yes (with 同意 / 拒绝 buttons on Telegram), and the scheduled tasks' reports (desktop/scheduler.py).

From the phone - the one Telegram chat bound in the settings, nobody else: a new task (any text), 进度, 同意 / 拒绝,
停止, 帮助. A new task goes like a message typed in the window: the model, tier and approval last chosen in its box."""

from __future__ import annotations

import os
from datetime import datetime

from PySide6.QtCore import QObject, Signal

from codedoctor import choice, notify
from codedoctor.desktop import locale

t = locale.t
HELP = ("你可以发：\n"
        "· 任何一句话：交给 Lumen 当新任务（用你在窗口里最后选的模型和批准方式）\n"
        "· 进度：正在做的任务\n"
        "· 同意 / 拒绝：等你批准的操作（有几个时加编号，例如“同意 2”）\n"
        "· 停止：停下最近开始的任务\n"
        "· 帮助：这段说明")


def _minutes(row: dict) -> float:
    try:
        a = datetime.fromisoformat(str(row["created_at"]).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(row["updated_at"]).replace("Z", "+00:00"))
        return (b - a).total_seconds() / 60
    except (KeyError, ValueError, TypeError):
        return 0.0


class Phone(QObject):
    said = Signal(str, object)  # a message from the bound chat, and how to answer it: handled on the window's thread

    def __init__(self, win, notifier: notify.Notifier | None = None, listen: bool | None = None):
        super().__init__(win)
        self.win = win
        self.notifier = notifier or notify.Notifier()
        self.running: set[str] | None = None
        self.asked: set[str] = set()
        self.said.connect(self.handle)
        self.remote = notify.TelegramRemote(lambda text, reply: self.said.emit(text, reply), http=self.notifier.http)
        if listen if listen is not None else os.environ.get("LUMEN_NO_PHONE") != "1":
            self.remote.start()

    def stop(self) -> None:
        self.remote.stop()

    # --- to the phone ------------------------------------------------------------------------------------------------

    def _subject(self) -> str:
        return f"Lumen · {self.win.cfg.name}"

    def watch(self, rows: list[dict]) -> None:
        """Every refresh: tasks of the user's that ended, and actions newly waiting for their yes."""
        roots = [r for r in rows if not r.get("parent_task_id")]
        current = {(r["id"], r.get("updated_at")) for r in roots if r["state"] == "finished"}
        seen = self.__dict__.get("_completions")
        if self.running is not None and seen is not None:
            new = current - seen
        else:
            new = set()
        self.__dict__.setdefault("_completions", set()).update(current)
        self.running = {r["id"] for r in roots if r["state"] != "finished"}
        if new:
            conf = notify.load()
            for r in roots:
                if (r["id"], r.get("updated_at")) not in new or r["state"] != "finished" or str(r.get("title", "")).startswith("⏰"):
                    continue  # a scheduled run is told by the scheduler, with its report
                if _minutes(r) < float(conf.get("min_minutes") or 0):
                    continue
                self._ended(r)
        gate = getattr(self.win.d.s, "computer", None)
        if gate is None:
            return
        for rec in reversed(gate.actions(statuses=("pending_user",))):
            if rec["id"] in self.asked:
                continue
            self.asked.add(rec["id"])
            self._approval(rec)

    def _ended(self, row: dict) -> None:
        from codedoctor.agents import orchestration as orch

        rep = orch.report_of(self.win.d.s, row["id"]) or {}
        summary = str(rep.get("summary") or "").strip()
        ok = row.get("outcome") == "done"
        head = (t("✅ 做完了：{0}") if ok else t("⚠ 没做完：{0}")).replace("{0}", row["title"][:80])
        self.notifier.event("done" if ok else "failed", self._subject(), head + ("\n\n" + summary[:900] if summary else ""))

    def _approval(self, rec: dict) -> None:
        from codedoctor.agents import team
        from codedoctor.desktop.computer_view import describe_cn

        m = team.member(rec["agent"])
        who = m.name if m else rec["agent"]
        text = t("🔔 需要你同意：{0}").replace("{0}", f"{who} · {t(describe_cn(rec))[:300]}")
        if rec.get("user_reason"):
            text += "\n" + t(rec["user_reason"])[:300]
        buttons = [[{"text": t("同意"), "callback_data": f"approve:{rec['id']}"},
                    {"text": t("拒绝"), "callback_data": f"deny:{rec['id']}"}]]
        self.notifier.event("approval", self._subject(), text, buttons)

    def tell(self, kind: str, run: dict) -> None:
        """desktop/scheduler.py: a scheduled run ended, or was missed."""
        if kind != "schedule":
            return
        from codedoctor.desktop.web_schedule import STATUS, when_text

        name = run.get("name", "")
        if run.get("status") == "missed":
            text = t("⏰ 定时任务“{0}”错过了 {1}：那时 Lumen 没有开着。").replace("{0}", name).replace("{1}", when_text(run.get("at")))
        else:
            text = t("⏰ 定时任务“{0}”：{1}").replace("{0}", name).replace("{1}", t(STATUS.get(run.get("status"), "")))
            report = str(run.get("report") or run.get("text") or "").strip()
            if report:
                text += "\n\n" + report[:1500]
        self.notifier.event("schedule", self._subject(), text)

    # --- from the phone ----------------------------------------------------------------------------------------------

    def _pending(self) -> list[dict]:
        gate = getattr(self.win.d.s, "computer", None)
        return list(reversed(gate.actions(statuses=("pending_user",)))) if gate is not None else []

    def handle(self, text: str, reply) -> None:
        try:
            reply(self._answer(text.strip()))
        except Exception as e:  # the phone hears why, the window keeps going
            reply(t("没有做成：") + f"{type(e).__name__}: {e}"[:300])

    def _answer(self, text: str) -> str:
        low = text.lower()
        if text == "/bound":
            return t("已绑定。以后只有这个聊天能遥控 Lumen。") + "\n\n" + t(HELP)
        if low in ("/help", "/start", "help", "帮助", "?", "？"):
            return t(HELP)
        if low in ("/status", "status", "进度", "状态"):
            return self._status()
        if low in ("/stop", "stop", "停止", "停", "停下"):
            return self._stop()
        for words, yes in ((("approve:", "/approve", "同意", "批准", "yes"), True), (("deny:", "/deny", "拒绝", "不同意", "no"), False)):
            for w in words:
                if low == w or low.startswith(w + " ") or (w.endswith(":") and low.startswith(w)):
                    return self._decide(text[len(w):].strip(), yes)
        if low.startswith("/new "):
            text = text[5:].strip()
        elif text.startswith(("新任务：", "新任务:", "新任务 ")):
            text = text[4:].strip()
        return self._new(text)

    def _status(self) -> str:
        from codedoctor import interface

        rows = [r for r in self.win.d.recent_tasks(100) if not r.get("parent_task_id") and r["state"] != "finished"]
        lines = []
        for r in rows[:5]:
            events, _ = interface.progress(self.win.d.s, r["id"])
            last = events[-1]["text"] if events else t("刚开始")
            lines.append(f"· {r['title'][:60]}\n  {last[:160]}")
        pend = self._pending()
        head = t("正在做 {0} 个任务").replace("{0}", str(len(rows))) if rows else t("现在没有正在做的任务")
        out = head + ("\n" + "\n".join(lines) if lines else "")
        if pend:
            out += "\n\n" + t("{0} 个操作等你同意：").replace("{0}", str(len(pend))) + "\n" + "\n".join(
                f"{i}. {rec['agent']} · {rec.get('kind', '')}" for i, rec in enumerate(pend, 1))
        return out

    def _stop(self) -> str:
        from codedoctor import interface

        rows = [r for r in self.win.d.recent_tasks(100) if not r.get("parent_task_id") and r["state"] != "finished"]
        if not rows:
            return t("现在没有正在做的任务")
        self.win.b.run(interface.cancel, self.win.d, rows[0]["id"])
        return t("已停止：{0}").replace("{0}", rows[0]["title"][:80])

    def _decide(self, which: str, yes: bool) -> str:
        pend = self._pending()
        if which.startswith("act_") or (which and not which.isdigit()):
            target = next((r for r in pend if r["id"] == which), None)
        elif which.isdigit():
            n = int(which)
            target = pend[n - 1] if 1 <= n <= len(pend) else None
        elif len(pend) == 1:
            target = pend[0]
        else:
            return t("有 {0} 个操作等你同意，请加编号，例如“同意 1”。发“进度”看列表。").replace("{0}", str(len(pend))) if pend else t("没有等你同意的操作")
        if target is None:
            return t("这个操作已经不在等你了（已决定、超时或停止）")
        try:
            self.win.d.s.computer.user_decides(target["id"], yes, "decided on the phone (Telegram)")
        except PermissionError:
            return t("这个操作已经不在等你了（已决定、超时或停止）")
        web = getattr(self.win, "web", None)
        if web is not None:
            web.push_asks()
        return t("已同意") if yes else t("已拒绝")

    def _new(self, text: str) -> str:
        if not text:
            return t(HELP)
        win = self.win
        pick, level = win.remembered_pick()
        if not pick:
            return t("先在 Lumen 窗口里选一个模型，再从手机发任务。")
        opts = choice.options(pick, level, win.home.composer.approval)
        words = text + (choice.mix_context(win.cfg, level) if opts.get("mix") else "")
        sub = win.b.run(win.d.submit_task, win.modes[0][2], ("📱 " + text.splitlines()[0])[:60], words, **opts)
        win.refresh()
        return t("已交给 Lumen：{0}").replace("{0}", text[:80]) + "\n" + t("做完后告诉你；发“进度”看它在做什么。") + f"\n({sub['task_id']})"
