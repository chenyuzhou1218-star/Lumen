"""The Lumen team as an MCP server (stdio), for Claude Code, Codex, OpenClaw and any other MCP client: list the projects,
start a task (with a model, a 综合模式 tier or the user's own Claude Code / Codex / Antigravity), follow its progress, get
its result (answer, changes, tests) and undo it.

    python -m codedoctor.mcp_server            (the portable Lumen: python\\python.exe -m codedoctor.mcp_server)

This is the other way round from mcp_bridge.py, which gives Lumen's tools to an engine Lumen runs.

A project open in the Lumen window: its service is the window's (one service per project), so a new task, a cancel or an
undo goes to the window (codedoctor/inbox.py) and runs exactly as a message typed there - the user sees it and approves
what it asks. A project not open: the task runs in this process, the same as `codedoctor fix`. Reading progress and
results works either way, from the project's own store (codedoctor/interface.py, the same as the terminal and the HTTP
API). stdout carries the protocol only; anything else goes to stderr.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import threading
import time
from pathlib import Path

from codedoctor import __version__

PROTOCOL = "2025-06-18"
VERSIONS = ("2025-06-18", "2025-03-26", "2024-11-05")
WAIT_MAX = 600

_P = {"type": "string", "description": "Project name from lumen_projects (default: the project of the current folder, else the most recent)"}
_T = {"type": "string", "description": "Task id from lumen_start_task"}
TOOLS = [
    {"name": "lumen_projects", "description": "The Lumen projects on this computer: name, code folder, whether the Lumen window has it open.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "lumen_start_task",
     "description": "Give a task to the Lumen team (find and fix a bug, change code, run and repair tests...). Returns at once with a "
                    "task id; follow it with lumen_task_status / lumen_wait and read lumen_task_result. With no model options the "
                    "model the user last chose in Lumen is used.",
     "inputSchema": {"type": "object", "required": ["instructions"], "properties": {
         "instructions": {"type": "string", "description": "What to do, as you would write it to a colleague"},
         "project": _P,
         "model": {"type": "string", "description": "A model of the project's services, written service/model, e.g. deepseek/deepseek-chat"},
         "engine": {"type": "string", "enum": ["claude_code", "codex", "antigravity"], "description": "Let the user's own Claude Code / Codex / Antigravity do the work"},
         "engine_model": {"type": "string", "description": "With engine: its model, e.g. opus, gpt-6.1-sol"},
         "effort": {"type": "string", "enum": ["low", "medium", "high", "xhigh", "max", "ultra", "persistent"],
                    "description": "With engine: its own level (persistent: keeps working on a long task, up to a day; only models that list it)"},
         "tier": {"type": "string", "enum": ["t1", "t2", "t3", "t4", "t5", "t6"], "description": "Mixed mode (综合模式): the work spread over the user's engines, at this tier (t1 lowest, t6 highest)"},
         "thinking": {"type": "string", "enum": ["off", "low", "medium", "high", "max"], "description": "Thinking level for Lumen's own models"},
     }}},
    {"name": "lumen_task_status", "description": "Is the task finished, and what has the team done so far (readable progress lines).",
     "inputSchema": {"type": "object", "required": ["task_id"], "properties": {"task_id": _T, "project": _P,
                     "after": {"type": "integer", "description": "Only progress after this sequence number (from the last answer)"}}}},
    {"name": "lumen_wait", "description": "Wait until the task is finished (or the seconds run out), then return its status.",
     "inputSchema": {"type": "object", "required": ["task_id"], "properties": {"task_id": _T, "project": _P,
                     "seconds": {"type": "integer", "description": f"At most this long (up to {WAIT_MAX})"}}}},
    {"name": "lumen_task_result", "description": "The task's result: the answer, the team, the files changed, the test verdict.",
     "inputSchema": {"type": "object", "required": ["task_id"], "properties": {"task_id": _T, "project": _P,
                     "diff": {"type": "boolean", "description": "Also the line diff of each changed text file"}}}},
    {"name": "lumen_cancel_task", "description": "Stop a running task (and its subtasks).",
     "inputSchema": {"type": "object", "required": ["task_id"], "properties": {"task_id": _T, "project": _P}}},
    {"name": "lumen_undo_task", "description": "Put back the files a finished task changed (only files its agents wrote and nobody changed since).",
     "inputSchema": {"type": "object", "required": ["task_id"], "properties": {"task_id": _T, "project": _P}}},
]


class Refused(Exception):
    pass


def _home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


class Lumen:
    """The projects' services this server runs itself, on one event loop in a thread of its own."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        threading.Thread(target=self.loop.run_forever, name="lumen-mcp-loop", daemon=True).start()
        self.daemons: dict[str, object] = {}

    def call(self, fn, *args, timeout: float = 60, **kw):
        async def run():
            return fn(*args, **kw)
        return asyncio.run_coroutine_threadsafe(run(), self.loop).result(timeout)

    def close(self) -> None:
        for d in self.daemons.values():
            try:
                asyncio.run_coroutine_threadsafe(d.stop(), self.loop).result(30)
            except Exception:
                pass

    # --- which project ---------------------------------------------------------------------------------------------

    def project(self, name: str | None) -> tuple[dict, object]:
        from codedoctor import config as config_mod
        from codedoctor import interface

        proj = interface.find_project(name or None)
        if proj is None:
            names = ", ".join(p["name"] for p in interface.projects()) or "none yet: create one in the Lumen window"
            raise Refused(f"no project {name!r}; projects: {names}" if name else f"no project found; projects: {names}")
        try:
            return proj, config_mod.load(proj["config"])
        except Exception as e:
            raise Refused(f"the project's configuration cannot be read: {e}") from None

    def own(self, proj: dict, cfg):
        """This process's service for the project, or None when the Lumen window has it."""
        from codedoctor.agents.daemon import Daemon
        from codedoctor.store.lock import AlreadyRunning

        key = str(Path(proj["config"]).resolve())
        if key in self.daemons:
            return self.daemons[key]
        d = Daemon(cfg, poll_s=0.3)
        try:
            asyncio.run_coroutine_threadsafe(d.start(), self.loop).result(60)
        except AlreadyRunning:
            return None
        self.daemons[key] = d
        return d

    def read(self, proj: dict, cfg, fn):
        """fn(services) on the project's store: this process's when it runs it, else a reader of its own."""
        d = self.daemons.get(str(Path(proj["config"]).resolve()))
        if d is not None:
            return self.call(fn, d.s)
        from codedoctor.services import Services

        s = Services.open(cfg)
        try:
            return fn(s)
        finally:
            s.db.close()

    # --- the tools ---------------------------------------------------------------------------------------------------

    def lumen_projects(self, args: dict) -> dict:
        from codedoctor import config as config_mod
        from codedoctor import interface
        from codedoctor.store.lock import AlreadyRunning, InstanceLock

        out = []
        for p in interface.projects():
            where = "not open"
            if str(Path(p["config"]).resolve()) in self.daemons:
                where = "run by this MCP server"
            else:
                try:
                    lock = InstanceLock(config_mod.load(p["config"]).data_dir)
                    lock.acquire()
                    lock.release()
                except AlreadyRunning:
                    where = "open in the Lumen window"
                except Exception:
                    where = "configuration cannot be read"
            out.append({"name": p["name"], "label": p.get("label") or p["name"], "folder": p.get("root", ""), "state": where})
        return {"projects": out}

    def _options(self, cfg, args: dict) -> tuple[dict, str]:
        """(options for Daemon.submit_task, context added behind the words) from the tool's arguments; none given: the
        model the user last chose in the window (ui.json), as the window's box would send it."""
        from codedoctor import choice

        if args.get("engine"):
            if args.get("thinking"):
                raise Refused("thinking is for Lumen's own models; with engine use effort")
            opts = {"engine": args["engine"]}
            if args.get("engine_model"):
                opts["engine_model"] = args["engine_model"]
            if args.get("effort"):
                opts["engine_effort"] = args["effort"]
            return opts, ""
        if args.get("tier"):
            opts = choice.options({"mix": True}, args["tier"], None)
            return opts, choice.mix_context(cfg, args["tier"])
        if args.get("model"):
            endpoint, _, model = str(args["model"]).partition("/")
            if endpoint not in cfg.endpoints or not model:
                raise Refused(f"model must be service/model; this project's services: {', '.join(cfg.endpoints)}")
            opts = {"model": {"endpoint": endpoint, "model": model}}
            if args.get("thinking"):
                opts["reasoning"] = args["thinking"]
            return opts, ""
        try:
            ui = json.loads((_home() / "ui.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            ui = {}
        pick, level = ui.get("last_pick") or None, ui.get("last_level") or None
        if pick and pick.get("endpoint") and pick["endpoint"] not in cfg.endpoints:
            pick = None
        opts = choice.options(pick, args.get("thinking") or level, None) if pick else ({"reasoning": args["thinking"]} if args.get("thinking") else {})
        opts.pop("approval", None)
        return opts, (choice.mix_context(cfg, level) if opts.get("mix") else "")

    def _agent(self, cfg) -> str:
        from codedoctor import interface

        lumen = cfg.agents.get("lumen")
        return "lumen" if lumen is not None and lumen.team else interface.entry_agent(cfg)

    def lumen_start_task(self, args: dict) -> dict:
        text = str(args.get("instructions") or "").strip()
        if not text:
            raise Refused("instructions are empty")
        proj, cfg = self.project(args.get("project"))
        opts, extra = self._options(cfg, args)
        d = self.own(proj, cfg)
        title = text.splitlines()[0][:80]
        if d is None:  # the window runs this project: the task goes through its box, its pick unless one was given here
            from codedoctor import inbox

            given = {k: args[k] for k in ("model", "engine", "engine_model", "effort", "tier", "thinking") if args.get(k)}
            r = inbox.post(proj["config"], {"op": "start", "text": text, "options": opts if given else None, "extra": extra if given else ""})
            if not r.get("ok"):
                raise Refused(r.get("error") or "the Lumen window refused the task")
            return {"task_id": r["task_id"], "project": proj["name"], "where": "the Lumen window (the user sees it there)"}
        sub = self.call(d.submit_task, self._agent(cfg), title, text + extra, **opts)
        return {"task_id": sub["task_id"], "project": proj["name"], "where": "this MCP server's own Lumen service"}

    def lumen_task_status(self, args: dict) -> dict:
        from codedoctor import interface
        from codedoctor.agents import orchestration as orch

        proj, cfg = self.project(args.get("project"))
        tid = str(args["task_id"])

        def look(s):
            row = orch.task_row(s, tid)
            if row is None:
                raise Refused(f"no task {tid} in project {proj['name']}")
            events, seq = interface.progress(s, tid, int(args.get("after") or 0))
            from codedoctor.ui_text import task_status

            return {"task_id": tid, "title": row["title"], "finished": interface.settled(s, tid), "status": task_status(row),
                    "outcome": row["outcome"], "progress": [e["text"] for e in events][-60:], "after": seq}
        return self.read(proj, cfg, look)

    def lumen_wait(self, args: dict) -> dict:
        end = time.monotonic() + min(max(int(args.get("seconds") or 120), 1), WAIT_MAX)
        while True:
            st = self.lumen_task_status({**args, "after": 0})
            if st["finished"] or time.monotonic() > end:
                st["progress"] = st["progress"][-10:]
                return st
            time.sleep(2)

    def lumen_task_result(self, args: dict) -> dict:
        from codedoctor import interface, workspace

        proj, cfg = self.project(args.get("project"))
        tid = str(args["task_id"])

        def look(s):
            r = interface.result(s, tid)
            if r is None:
                raise Refused(f"no task {tid} in project {proj['name']}")
            r["finished"] = interface.settled(s, tid)
            if args.get("diff"):
                r["diffs"] = {c["path"]: workspace.diff(s, tid, c["path"])[:20000] for c in r["changes"][:30]}
            return r
        return self.read(proj, cfg, look)

    def lumen_cancel_task(self, args: dict) -> dict:
        from codedoctor import interface

        proj, cfg = self.project(args.get("project"))
        tid = str(args["task_id"])
        d = self.daemons.get(str(Path(proj["config"]).resolve()))
        if d is not None:
            self.call(interface.cancel, d, tid)
            return {"cancelled": tid}
        from codedoctor import inbox

        r = inbox.post(proj["config"], {"op": "cancel", "task_id": tid})
        if not r.get("ok"):
            raise Refused(r.get("error") or "not cancelled")
        return {"cancelled": tid}

    def lumen_undo_task(self, args: dict) -> dict:
        from codedoctor import interface, workspace

        proj, cfg = self.project(args.get("project"))
        tid = str(args["task_id"])
        d = self.daemons.get(str(Path(proj["config"]).resolve()))
        if d is None and self.own(proj, cfg) is None:
            from codedoctor import inbox

            r = inbox.post(proj["config"], {"op": "undo", "task_id": tid})
            if not r.get("ok"):
                raise Refused(r.get("error") or "not undone")
            return r["result"]
        d = self.daemons[str(Path(proj["config"]).resolve())]

        def undo(s):
            if not interface.settled(s, tid):
                raise Refused("the task is still running: cancel it or wait, then undo")
            return workspace.revert(s, tid)
        return self.call(undo, d.s)


# --- the protocol ------------------------------------------------------------------------------------------------------

def handle(lumen: Lumen, msg: dict) -> dict | None:
    """One JSON-RPC message in, its answer out (None for a notification)."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if mid is None:
        return None  # notifications/initialized and the like
    if method == "initialize":
        asked = params.get("protocolVersion")
        return _ok(mid, {"protocolVersion": asked if asked in VERSIONS else PROTOCOL, "capabilities": {"tools": {}},
                         "serverInfo": {"name": "lumen", "title": "Lumen team", "version": __version__},
                         "instructions": "Lumen is a team of AI agents working on the user's projects. Start a task with "
                                         "lumen_start_task, wait with lumen_wait, read lumen_task_result."})
    if method == "ping":
        return _ok(mid, {})
    if method == "tools/list":
        return _ok(mid, {"tools": TOOLS})
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in {t["name"] for t in TOOLS}:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"unknown tool {name!r}"}}
        try:
            out = getattr(lumen, name)(args)
            return _ok(mid, {"content": [{"type": "text", "text": json.dumps(out, ensure_ascii=False, indent=1)}],
                             "structuredContent": out})
        except Refused as e:
            return _ok(mid, {"content": [{"type": "text", "text": str(e)}], "isError": True})
        except Exception as e:  # a tool's failure is an answer, never a dead server
            return _ok(mid, {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True})
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method!r}"}}


def _ok(mid, result: dict) -> dict:
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def main() -> int:
    out = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    sys.stdout = sys.stderr  # stray prints never reach the protocol
    lumen = Lumen()
    try:
        for raw in sys.stdin.buffer:
            line = raw.decode("utf-8", errors="replace").strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except ValueError:
                out.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}) + "\n")
                out.flush()
                continue
            batch = msg if isinstance(msg, list) else [msg]
            answers = [a for a in (handle(lumen, m) for m in batch if isinstance(m, dict)) if a is not None]
            for a in answers:
                out.write(json.dumps(a, ensure_ascii=False) + "\n")
            out.flush()
    finally:
        lumen.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
