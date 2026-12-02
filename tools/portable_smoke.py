"""Smoke test of the portable Lumen (tools/make_portable.py), run with ITS OWN python.exe from the unpacked zip, before a
release: its search path stays inside the folder, the window draws, one chat on Claude Code's Haiku answers, CodeCut's
window opens and stays up.

    set CODEDOCTOR_HOME=<an empty folder>       (a setup.json with Claude Code in it, copied from a real one)
    set QT_QPA_PLATFORM=offscreen
    set SMOKE_PROJECT=<a new folder>            set SMOKE_OUT=<a file for the results (JSON); a .png of the window beside it>
    <unpacked>\\Lumen\\python\\python.exe tools\\portable_smoke.py

Run it with only Windows' own folders and Claude Code on PATH, so nothing installed on the computer can stand in.
Prints one line per check; the exit code is 0 only when every check passed.
"""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(sys.executable).resolve().parents[1]  # ...\Lumen
HERE = Path(__file__).resolve().parent
outside = [p for p in sys.path if p and not Path(p).resolve().is_relative_to(ROOT) and not Path(p).resolve().is_relative_to(HERE)]
print("python:", sys.executable, flush=True)
print("sys.path outside Lumen:", outside, flush=True)

project = Path(os.environ["SMOKE_PROJECT"])
project.mkdir(parents=True, exist_ok=True)
(project / "README.md").write_text("# smoke\n", encoding="utf-8")

from codedoctor import config as config_mod, makers  # noqa: E402
from codedoctor.backend import Backend  # noqa: E402
from codedoctor.desktop import app as app_mod, i18n, projects  # noqa: E402

qapp = app_mod.make_app()
i18n.set_language("en")
cfg = config_mod.load(str(projects.for_folder(project)))
win = app_mod.MainWindow(cfg, Backend(cfg))
win.resize(1600, 1000)
win.show()
b = win.web.bridge


def pump(seconds, until=None):
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        if until and until():
            return True
        time.sleep(0.05)
    return bool(until and until())


def page(code):
    box = {}
    win.web.view.page().runJavaScript(code, 0, lambda v: box.setdefault("v", v))
    pump(5, lambda: "v" in box)
    return box.get("v")


result = {"outside_path": outside}
result["window"] = pump(60, lambda: bool(page("!!document.querySelector('.side .nav')")))
win.grab().save(os.environ["SMOKE_OUT"] + ".png")
print("window drawn:", result["window"], flush=True)

b.set_model("home", json.dumps({"engine": "claude_code", "id": "claude-haiku-5-5", "model": "Claude Code · claude-haiku-5-5"}))
b.send("home", "Reply with exactly these two words and nothing else: portable ok")
tid = win.web.last.get("task_id")


def chat():
    return json.loads(b.chat(tid)) if tid else {}


result["chat_finished"] = pump(240, lambda: bool(chat().get("turns")) and not chat().get("running"))
result["chat_says_portable_ok"] = "portable ok" in json.dumps(chat().get("turns", []), ensure_ascii=False).lower()
print("chat finished:", result["chat_finished"], "| reply has 'portable ok':", result["chat_says_portable_ok"], flush=True)

opened = makers.open_app("codecut")
proc = next(iter(makers._opened.values()), None) if opened else None
pump(12)
result["codecut_alive_after_12s"] = bool(proc is not None and proc.poll() is None)
print("CodeCut opened:", opened, "alive after 12 s:", result["codecut_alive_after_12s"], flush=True)
if proc is not None and proc.poll() is None:
    proc.kill()

Path(os.environ["SMOKE_OUT"]).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
ok = not outside and all(result[k] for k in ("window", "chat_finished", "chat_says_portable_ok", "codecut_alive_after_12s"))
# Lumen's own way out (desktop/app.main): the window closes first, which takes the page, the browser, the tool windows and
# the backend down in order, and then app.end_process ends the process. Every run used to end with an access violation
# (-1073741819) after ALL PASSED: Chromium crashed while Windows unloaded it, with or without the window still up.
win.close()
result["closed"] = pump(20, lambda: not win.isVisible())
qapp.quit()
pump(1)
from codedoctor import engines  # noqa: E402

engines._stop_all()
print("window closed:", result["closed"], flush=True)
ok = ok and result["closed"]
Path(os.environ["SMOKE_OUT"]).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
print("ALL PASSED" if ok else "SOMETHING FAILED", flush=True)
app_mod.end_process(0 if ok else 1)  # as Lumen ends: no library unloading for Chromium to crash in
