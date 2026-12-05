"""定时任务 while Lumen is open (codedoctor/schedule.py says what and when): every 20 seconds the due tasks are taken and
sent to the team the way the user's own message goes - the same options from their pick (codedoctor/choice.py), the same
Daemon.submit_task - as a new chat whose answer is the report. A task of another project runs in the background as
`codedoctor fix` (its own process and store; the report is in that project's chats).

When a run ends, the phone hears of it (codedoctor/notify.py) if the user turned that on."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QObject, QTimer

from codedoctor import choice, schedule

TICK_MS = 20_000
TITLE = "⏰ "


def _alive(pid: int) -> bool:
    if not pid:
        return False
    if os.name == "nt":
        import ctypes

        h = ctypes.windll.kernel32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = ctypes.c_ulong()
        ctypes.windll.kernel32.GetExitCodeProcess(h, ctypes.byref(code))
        ctypes.windll.kernel32.CloseHandle(h)
        return code.value == 259  # STILL_ACTIVE
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


class Scheduler(QObject):
    def __init__(self, win, start: bool = True):
        super().__init__(win)
        self.win = win
        self.watch: dict[str, tuple[str, str]] = {}      # root task id here -> (schedule id, run "at")
        self.procs: dict[tuple[str, str], subprocess.Popen] = {}  # (schedule id, run "at") -> `codedoctor fix` of another project
        self.first = True
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.tick)
        if start:
            self.timer.start(TICK_MS)
            QTimer.singleShot(3000, self.tick)

    @property
    def config(self) -> str:
        return str(self.win.cfg.source or "")

    def stop(self) -> None:
        self.timer.stop()

    # --- the clock ---------------------------------------------------------------------------------------------------

    def tick(self, now: datetime | None = None) -> None:
        try:
            if self.first:
                self._pick_up()
            run, missed = schedule.claim_due(now, starting=self.first)
            self.first = False
            for task in missed:
                schedule.record(task["id"], {"at": task["slot"], "status": "missed"})
                self._tell(task, "missed", {"at": task["slot"]})
            for task in run:
                self.fire(task, slot=task["slot"])
            self._poll()
        except Exception as e:  # the clock never stops the window
            print(f"scheduler: {type(e).__name__}: {e}", file=sys.stderr)

    def _pick_up(self) -> None:
        """Lumen opened again: runs it was watching. One in this project is watched again; a background one that ended
        with Lumen is marked stopped."""
        for task in schedule.load():
            last = task.get("last") or {}
            if last.get("status") != "running":
                continue
            if last.get("task_id") and schedule._same(task.get("config"), self.config):
                self.watch[last["task_id"]] = (task["id"], last["at"])
            elif last.get("pid") and not _alive(last["pid"]):
                schedule.record(task["id"], {**last, "status": "stopped"})

    # --- one run -----------------------------------------------------------------------------------------------------

    def fire(self, task: dict, slot: str | None = None) -> dict:
        """Start one run now (its time came, or 立即运行): {"ok", "task_id"?, "why"?}."""
        at = schedule.fmt(datetime.now())
        try:
            if schedule._same(task.get("config"), self.config):
                return self._here(task, at)
            return self._elsewhere(task, at, slot)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
            schedule.record(task["id"], {"at": at, "status": "error", "text": why[:400]})
            self._tell(task, "failed", {"text": why})
            return {"ok": False, "why": why}

    def _agent(self, cfg, task: dict) -> str:
        if task.get("agent") in cfg.agents:
            return task["agent"]
        modes = getattr(self.win, "modes", None)
        if modes and cfg is self.win.cfg:
            return modes[0][2]
        from codedoctor import interface

        return "lumen" if "lumen" in cfg.agents and cfg.agents["lumen"].team else interface.entry_agent(cfg)

    def _words(self, cfg, task: dict) -> tuple[str, dict]:
        opts = choice.options(task.get("pick"), task.get("level"), task.get("approval"))
        text = task["text"]
        if opts.get("mix"):
            text += choice.mix_context(cfg, task.get("level"))
        return text + schedule.context(task), opts

    def _here(self, task: dict, at: str) -> dict:
        win = self.win
        if not task.get("pick") or not win.valid_pick(task.get("pick")):
            raise ValueError("这个定时任务选的模型现在用不了：在设置 → 定时任务里编辑它，换成输入框里现在选的模型")
        text, opts = self._words(win.cfg, task)
        sub = win.b.run(win.d.submit_task, self._agent(win.cfg, task), (TITLE + task["name"])[:60], text, **opts)
        if not sub:
            raise RuntimeError("Lumen 没有接收这个任务")
        self.watch[sub["task_id"]] = (task["id"], at)
        schedule.record(task["id"], {"at": at, "status": "running", "task_id": sub["task_id"]})
        win.refresh()
        return {"ok": True, "task_id": sub["task_id"]}

    def _elsewhere(self, task: dict, at: str, slot: str | None) -> dict:
        from codedoctor import config as config_mod

        cfg = config_mod.load(task["config"])
        text, opts = self._words(cfg, task)
        argv = [sys.executable, "-m", "codedoctor", "fix", "--config", task["config"], "--agent", self._agent(cfg, task),
                "--options-json", json.dumps(opts, ensure_ascii=False), "--json", "--timeout", "14400", text]
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")]),
               "PYTHONIOENCODING": "utf-8"}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.Popen(argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL,
                                cwd=str(cfg.root), env=env, creationflags=flags)
        proc._slot = slot  # given back if that project turns out to be open in another Lumen
        self.procs[(task["id"], at)] = proc
        schedule.record(task["id"], {"at": at, "status": "running", "pid": proc.pid, "project": task.get("project")})
        return {"ok": True}

    # --- runs ending -------------------------------------------------------------------------------------------------

    def _poll(self) -> None:
        from codedoctor import interface
        from codedoctor.agents import orchestration as orch

        for tid, (sid, at) in list(self.watch.items()):
            row = orch.task_row(self.win.d.s, tid)
            if row is None:
                self.watch.pop(tid)
                continue
            if not interface.settled(self.win.d.s, tid):
                continue
            self.watch.pop(tid)
            rep = orch.report_of(self.win.d.s, tid) or {}
            status = "done" if row["outcome"] == "done" else "stopped" if row["outcome"] == "cancelled" else "failed"
            self._ended(sid, {"at": at, "status": status, "task_id": tid, "text": _first(rep.get("summary"))},
                        rep.get("summary") or "")
        for (sid, at), proc in list(self.procs.items()):
            code = proc.poll()
            if code is None:
                continue
            self.procs.pop((sid, at))
            out = proc.stdout.read().decode("utf-8", errors="replace") if proc.stdout else ""
            err = proc.stderr.read().decode("utf-8", errors="replace") if proc.stderr else ""
            if code == 3 and getattr(proc, "_slot", None):  # that project is open in another Lumen: it runs there
                schedule.release(sid, proc._slot)
                schedule.record(sid, {"at": at, "status": "handed", "text": "那个项目开在另一个 Lumen 窗口里，由它运行"})
                continue
            try:
                r = json.loads(out[out.index("{"):]) if "{" in out else {}
            except ValueError:
                r = {}
            status = "done" if code == 0 else "failed"
            text = _first(r.get("answer")) or _first(err.strip().splitlines()[-1] if err.strip() else "")
            self._ended(sid, {"at": at, "status": status, "task_id": r.get("task_id"), "text": text}, r.get("answer") or err[-2000:])

    def _ended(self, sid: str, run: dict, report: str) -> None:
        task = schedule.record(sid, run)
        if task:
            self._tell(task, run["status"], {**run, "report": report})

    def _tell(self, task: dict, status: str, run: dict) -> None:
        """The phone (codedoctor/notify.py), when the task says so."""
        if not task.get("notify", True):
            return
        tell = getattr(self.win, "tell_phone", None)
        if tell is not None:
            tell("schedule", {"name": task.get("name", ""), "status": status, **run})


def _first(text) -> str:
    for line in str(text or "").splitlines():
        line = line.strip(" #*>-")
        if line:
            return line[:200]
    return ""
