"""The Lumen team as an MCP server (codedoctor/mcp_server.py), driven by a minimal MCP client over stdio exactly as Claude
Code or Codex would: initialize, list the tools, start a task, wait, read the result, undo. The model is scripted (a JSON
file the server's own process reads): no real model is called. With the project open in the Lumen window, the task goes
to the window (codedoctor/inbox.py) and runs there as a message typed in its box."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


class Client:
    """The smallest MCP client: newline-delimited JSON-RPC over the server's stdin and stdout."""

    def __init__(self, env: dict):
        self.p = subprocess.Popen([sys.executable, "-m", "codedoctor.mcp_server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE, env=env, cwd=str(ROOT))
        self.n = 0

    def request(self, method: str, params: dict | None = None) -> dict:
        self.n += 1
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "id": self.n, "method": method, "params": params or {}}) + "\n").encode())
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        assert line, self.p.stderr.read().decode("utf-8", "replace")[-3000:]
        msg = json.loads(line)
        assert msg["id"] == self.n
        return msg

    def notify(self, method: str) -> None:
        self.p.stdin.write((json.dumps({"jsonrpc": "2.0", "method": method}) + "\n").encode())
        self.p.stdin.flush()

    def tool(self, name: str, **args) -> dict:
        res = self.request("tools/call", {"name": name, "arguments": args})["result"]
        assert not res.get("isError"), res["content"][0]["text"]
        return json.loads(res["content"][0]["text"])

    def close(self):
        self.p.stdin.close()
        try:
            self.p.wait(30)
        except subprocess.TimeoutExpired:
            self.p.kill()


def project(tmp_path: Path, home: Path, turns: list[dict], name: str = "site") -> tuple[Path, Path]:
    from codedoctor import config as config_mod

    root = tmp_path / name
    root.mkdir()
    (root / "a.txt").write_text("one\ntwo\nthree\n", encoding="utf-8")
    script = tmp_path / f"{name}-model.json"
    script.write_text(json.dumps({"demo": turns}), encoding="utf-8")
    raw = {"cd_schema": "cd.config.project/0", "project": {"name": name, "root": str(root), "data_dir": str(tmp_path / f"{name}-data")},
           "endpoints": [{"id": "fake", "kind": "scripted", "base_url": f"scripted:{script}", "local": True}],
           "agents": [{"id": "doctor", "role": "general", "endpoint": "fake", "model": "demo"}],
           "permissions": {"write_files": True}}
    cfg = tmp_path / f"{name}.toml"
    config_mod.save_raw(raw, cfg)
    home.mkdir(exist_ok=True)
    items = json.loads((home / "projects.json").read_text(encoding="utf-8")) if (home / "projects.json").exists() else []
    items.insert(0, {"name": name, "config": str(cfg.resolve()), "root": str(root)})
    (home / "projects.json").write_text(json.dumps(items), encoding="utf-8")
    return root, cfg


def env_for(home: Path) -> dict:
    return {**os.environ, "CODEDOCTOR_HOME": str(home), "PYTHONPATH": str(ROOT / "daemon"), "PYTHONIOENCODING": "utf-8",
            "LUMEN_NO_DIGEST": "1", "PYTHONDONTWRITEBYTECODE": "1"}


EDIT = [{"tool_calls": [{"name": "edit_file", "arguments": {"path": "a.txt", "old": "two", "new": "TWO"}}]},
        {"text": "改好了：a.txt 第二行改成了大写。"}, {"text": "ok"}, {"text": "ok"}]


def test_a_client_starts_a_task_waits_reads_the_result_and_undoes_it(tmp_path):
    home = tmp_path / "home"
    root, _ = project(tmp_path, home, EDIT)
    c = Client(env_for(home))
    try:
        init = c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "lumen" and init["result"]["capabilities"] == {"tools": {}}
        c.notify("notifications/initialized")
        names = {t["name"] for t in c.request("tools/list")["result"]["tools"]}
        assert names == {"lumen_projects", "lumen_start_task", "lumen_task_status", "lumen_wait", "lumen_task_result",
                         "lumen_cancel_task", "lumen_undo_task"}
        assert c.tool("lumen_projects")["projects"][0] == {"name": "site", "label": "site", "folder": str(root), "state": "not open"}
        started = c.tool("lumen_start_task", instructions="把 a.txt 第二行改成大写", project="site", model="fake/demo")
        tid = started["task_id"]
        done = c.tool("lumen_wait", task_id=tid, seconds=90)
        assert done["finished"] and done["outcome"] == "done", done
        r = c.tool("lumen_task_result", task_id=tid, diff=True)
        assert "改好了" in r["answer"] and [x["path"] for x in r["changes"]] == ["a.txt"] and "+TWO" in r["diffs"]["a.txt"]
        assert (root / "a.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n"
        undone = c.tool("lumen_undo_task", task_id=tid)
        assert undone["restored"] == ["a.txt"] and (root / "a.txt").read_text(encoding="utf-8") == "one\ntwo\nthree\n"
        bad = c.request("tools/call", {"name": "lumen_start_task", "arguments": {"instructions": "x", "model": "nope/m"}})["result"]
        assert bad["isError"] and "service/model" in bad["content"][0]["text"]
        assert c.request("nothing/here")["error"]["code"] == -32601
    finally:
        c.close()


def test_a_project_open_in_the_window_gets_the_task_through_the_window(qapp, tmp_path, monkeypatch):  # noqa: F811
    """The window holds the project's service: the server hands the task to it; it runs as a message of the box."""
    from test_web_shell import pump

    from codedoctor import config as config_mod
    from codedoctor import interface
    from codedoctor.backend import Backend
    from codedoctor.desktop import app as app_mod

    home = Path(os.environ["CODEDOCTOR_HOME"])
    root, cfg_path = project(tmp_path, home, EDIT, name="winproj")
    cfg = config_mod.load(cfg_path)
    win = app_mod.MainWindow(cfg, Backend(cfg, poll_s=0.05))
    win.show()
    try:
        win.home.composer._set_model({"endpoint": "fake", "model": "demo"}, "")
        win.remember_pick(win.home.composer)
        c = Client(env_for(home))
        got: dict = {}

        def talk():
            try:
                c.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}})
                got["projects"] = c.tool("lumen_projects")
                got["start"] = c.tool("lumen_start_task", instructions="把 a.txt 第二行改成大写", project="winproj")
            except BaseException as e:  # noqa: BLE001 - shown by the assertion below
                got["error"] = e
        th = threading.Thread(target=talk)
        th.start()
        assert pump(qapp, 60, until=lambda: not th.is_alive())
        assert "error" not in got, got.get("error")
        assert next(p for p in got["projects"]["projects"] if p["name"] == "winproj")["state"] == "open in the Lumen window"
        tid = got["start"]["task_id"]
        assert "window" in got["start"]["where"] and win.d.task(tid)["title"].startswith("把 a.txt")
        assert pump(qapp, 30, until=lambda: interface.settled(win.d.s, tid))
        assert (root / "a.txt").read_text(encoding="utf-8") == "one\nTWO\nthree\n"
        r = c.tool("lumen_task_result", task_id=tid, project="winproj")  # read from the store the window writes
        assert r["finished"] and [x["path"] for x in r["changes"]] == ["a.txt"]
        c.close()
    finally:
        win.timer.stop()
        win.closeEvent = lambda e: e.accept()
        win.b.close()
        win.close()


from test_web_shell import qapp  # noqa: E402,F401
