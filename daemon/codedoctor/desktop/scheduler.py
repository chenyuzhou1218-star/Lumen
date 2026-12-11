"""定时任务 while Lumen is open (codedoctor/schedule.py says what and when): every 20 seconds the due tasks are taken and
sent to the team the way the user's own message goes - the same options from their pick (codedoctor/choice.py), the same
Daemon.submit_task - as a new chat whose answer is the report. A task of another project runs in the background as
`codedoctor fix` (its own process and store; the report is in that project's chats).

When a run ends, the phone hears of it (codedoctor/notify.py) if the user turned that on."""

from __future__ import annotations

import json
import os
import re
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

        from ctypes import wintypes

        kernel = ctypes.windll.kernel32
        kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
        kernel.OpenProcess.restype = wintypes.HANDLE
        kernel.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel.CloseHandle.argtypes = [wintypes.HANDLE]
        h = kernel.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        code = wintypes.DWORD()
        try:
            return bool(kernel.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel.CloseHandle(h)
    try:
        os.kill(int(pid), 0)
        return True
    except OSError:
        return False


class Scheduler(QObject):
    def __init__(self, win, start: bool = True):
        super().__init__(win)
        self.win = win
        self.watch: dict[str, tuple[str, dict]] = {}  # root task id -> schedule id and run
        self.procs: dict[tuple[str, str], tuple[subprocess.Popen, dict]] = {}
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
            for run in task.get("history") or ([task["last"]] if task.get("last") else []):
                sid, key = task["id"], schedule.run_key(run)
                if run.get("status") == "starting" and not _alive(run.get("owner_pid", 0)):
                    self._ended(sid, {**run, "status": "error", "text": "Lumen 在提交这次运行时退出了"}, "")
                if run.get("status") != "running":
                    continue
                if run.get("task_id") and schedule._same(task.get("config"), self.config):
                    self.watch[run["task_id"]] = (sid, run)
                elif run.get("pid") and (sid, key) not in self.procs:
                    self.__dict__.setdefault("detached", {})[(sid, key)] = run

    # --- one run -----------------------------------------------------------------------------------------------------

    def fire(self, task: dict, slot: str | None = None) -> dict:
        """Start one run now (its time came, or 立即运行): {"ok", "task_id"?, "why"?}."""
        run = ({k: task[k] for k in ("run_id", "at", "started_at", "slot")} if task.get("run_id") else
               schedule.run_info(datetime.now(), slot))
        schedule.record(task["id"], {**run, "status": "starting", "owner_pid": os.getpid()})
        try:
            if schedule._same(task.get("config"), self.config):
                return self._here(task, run)
            return self._elsewhere(task, run)
        except Exception as e:
            why = f"{type(e).__name__}: {e}"
            schedule.record(task["id"], {**run, "status": "error", "text": why[:400]})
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

    def _here(self, task: dict, run: dict) -> dict:
        win = self.win
        if not task.get("pick") or not win.valid_pick(task.get("pick")):
            raise ValueError("这个定时任务选的模型现在用不了：在设置 → 定时任务里编辑它，换成输入框里现在选的模型")
        text, opts = self._words(win.cfg, task)
        sub = win.b.run(win.d.submit_task, self._agent(win.cfg, task), (TITLE + task["name"])[:60], text, **opts)
        if not sub:
            raise RuntimeError("Lumen 没有接收这个任务")
        self.watch[sub["task_id"]] = (task["id"], run)
        schedule.record(task["id"], {**run, "status": "running", "task_id": sub["task_id"]})
        win.refresh()
        return {"ok": True, "task_id": sub["task_id"]}

    def _elsewhere(self, task: dict, run: dict) -> dict:
        from codedoctor import config as config_mod

        cfg = config_mod.load(task["config"])
        text, opts = self._words(cfg, task)
        argv = [sys.executable, "-m", "codedoctor", "fix", "--config", task["config"], "--agent", self._agent(cfg, task),
                "--options-json", json.dumps(opts, ensure_ascii=False), "--json", "--timeout", "14400", text]
        env = {**os.environ, "PYTHONPATH": os.pathsep.join([str(Path(__file__).resolve().parents[2]), os.environ.get("PYTHONPATH", "")]),
               "PYTHONIOENCODING": "utf-8"}
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        output, errors = _log_files(run["run_id"])
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("wb") as stdout, errors.open("wb") as stderr:
            proc = subprocess.Popen(argv, stdout=stdout, stderr=stderr, stdin=subprocess.DEVNULL,
                                    cwd=str(cfg.root), env=env, creationflags=flags)
        self.procs[(task["id"], run["run_id"])] = (proc, run)
        schedule.record(task["id"], {**run, "status": "running", "pid": proc.pid, "project": task.get("project")})
        return {"ok": True}

    # --- runs ending -------------------------------------------------------------------------------------------------

    def _poll(self) -> None:
        from codedoctor import interface
        from codedoctor.agents import orchestration as orch

        for tid, (sid, run) in list(self.watch.items()):
            row = orch.task_row(self.win.d.s, tid)
            if row is None:
                self.watch.pop(tid)
                continue
            if not interface.settled(self.win.d.s, tid):
                continue
            self.watch.pop(tid)
            rep = orch.report_of(self.win.d.s, tid) or {}
            status = "done" if row["outcome"] == "done" else "stopped" if row["outcome"] == "cancelled" else "failed"
            self._ended(sid, {**run, "status": status, "task_id": tid, "text": _first(rep.get("summary"))},
                        rep.get("summary") or "")
        for (sid, key), (proc, run) in list(self.procs.items()):
            code = proc.poll()
            if code is None:
                continue
            self.procs.pop((sid, key))
            if code == 3 and run.get("slot"):  # the project is open in another Lumen window
                schedule.release(sid, run["slot"])
                schedule.record(sid, {**run, "status": "handed", "text": "那个项目开在另一个 Lumen 窗口里，由它运行"})
                _discard_logs(run)
                continue
            self._process_ended(sid, run, code)
        detached = self.__dict__.get("detached", {})
        for (sid, key), run in list(detached.items()):
            if not _alive(run.get("pid", 0)):
                detached.pop((sid, key))
                self._process_ended(sid, run, None)

    def _process_ended(self, sid: str, run: dict, code: int | None) -> None:
        out, err = _read_logs(run)
        result = _report_json(out)
        outcome = result.get("outcome")
        status = ("done" if code == 0 or code is None and outcome == "done" else
                  "stopped" if outcome == "cancelled" or code is None and not result else "failed")
        answer = result.get("answer") or ""
        text = _first(answer) or _first(err.strip().splitlines()[-1] if err.strip() else "")
        self._ended(sid, {**run, "status": status, "task_id": result.get("task_id"), "text": text}, answer or err[-2000:])
        _discard_logs(run)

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


def _log_files(run_id: str) -> tuple[Path, Path]:
    folder = schedule.home() / "schedule-runs"
    return folder / f"{run_id}.out", folder / f"{run_id}.err"


def _read_logs(run: dict) -> tuple[str, str]:
    run_id = run.get("run_id", "")
    if not re.fullmatch(r"run_[0-9a-f]{16}", run_id):
        return "", ""
    out = []
    for path in _log_files(run_id):
        try:
            out.append(path.read_text(encoding="utf-8", errors="replace"))
        except OSError:
            out.append("")
    return out[0], out[1]


def _discard_logs(run: dict) -> None:
    run_id = run.get("run_id", "")
    if re.fullmatch(r"run_[0-9a-f]{16}", run_id):
        for path in _log_files(run_id):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass


def _report_json(output: str) -> dict:
    decoder = json.JSONDecoder()
    for start in reversed([match.start() for match in re.finditer(r"^\{", output, re.M)]):
        try:
            result, _ = decoder.raw_decode(output, start)
        except ValueError:
            continue
        if isinstance(result, dict) and result.get("task_id") and "answer" in result:
            return result
    return {}
