"""Smoke test of the Linux Lumen (tools/make_linux.py), run with ITS OWN Python on a Linux desktop, before a release:

    <folder>/python/bin/python3 -E -s <folder>/tools/linux_smoke.py [--out FOLDER] [--tools codepage,codecut] [--lang fr] [--idle]

Its libraries load, web pages may be closed off, the real window draws, the terminal answers, the browser draws a page in 3D, tools open inside the window,
draw and live on when the mouse goes over them and clicks, each does its work once as the AI calls it (smoke_work.py; not with
--idle), a key is kept and given back, ffmpeg runs. Run it in a language other than 中文 too: in 中文 nothing is translated,
and what broke the tools in the other six (2026-12-25) did not show. Everything happens in a data folder of its own; no AI is asked and
nothing is sent anywhere. One line per check; pictures and report.json go to --out. The exit code is 0 only when all passed.
"""

from __future__ import annotations

import argparse
import faulthandler
import importlib
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

faulthandler.enable()
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "lumen-smoke")
TOOLS = ("code3d", "codecut", "codesound", "codepage", "codegame", "codedeck", "codedata", "codecad", "codefilm", "codetools", "codepdf")
ap.add_argument("--tools", default="all", help="the tools to open inside the window, with commas between")
ap.add_argument("--lang", default="en")
ap.add_argument("--idle", action="store_true", help="only look at the windows: no tool does its work")
a = ap.parse_args()
out = a.out.resolve()
out.mkdir(parents=True, exist_ok=True)
home = Path(tempfile.mkdtemp(prefix="lumen-smoke-"))
os.environ["CODEDOCTOR_HOME"] = str(home)
os.environ["LUMEN_PROJECTS"] = str(home / "me")  # where the tools put their examples
(home / "me").mkdir()
os.environ["LUMEN_NO_PHONE"] = os.environ["LUMEN_NO_SCHEDULER"] = "1"
(home / "ui.json").write_text(json.dumps({"language": a.lang, "welcome": False}), encoding="utf-8")
project = home / "project"
project.mkdir()
(project / "README.md").write_text("# smoke\n", encoding="utf-8")
started, report, bad = time.time(), {}, []


def check(name: str, ok, note="") -> bool:
    report[name] = {"ok": bool(ok), "note": str(note), "at": round(time.time() - started, 1)}
    print(f"{'ok  ' if ok else 'BAD '} {name:26} {time.time() - started:6.1f} s  {note}", flush=True)
    if not ok:
        bad.append(name)
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return bool(ok)


def said(path: str) -> str:
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except OSError:
        return ""


root = Path(sys.executable).resolve().parents[2]
print(platform.platform(), "| glibc", platform.libc_ver()[1], "|", os.environ.get("XDG_CURRENT_DESKTOP"), os.environ.get("XDG_SESSION_TYPE"),
      "| Python", platform.python_version(), flush=True)
outside = [p for p in sys.path if p and not Path(p).resolve().is_relative_to(root)]
check("search path", not outside, outside or root)
missing = []
for name in ("PySide6.QtWebEngineWidgets", "PySide6.QtPdfWidgets", "PySide6.QtMultimediaWidgets", "PySide6.QtSvg", "PySide6.QtDBus", "keyring", "secretstorage",
             "jeepney", "Xlib", "PIL.Image", "pypdf", "tree_sitter_javascript", "tree_sitter_typescript", "pytest", "fastapi", "cryptography"):
    try:
        importlib.import_module(name)
    except Exception as e:
        missing.append(f"{name}: {e}")
check("libraries", not missing, missing or "all load")

from codedoctor import secrets  # noqa: E402
from codedoctor.desktop import linuxdesk  # noqa: E402

rule = said("/proc/self/attr/apparmor/current") or said("/proc/self/attr/current")
check("web pages closed off", linuxdesk.pages_closed_off(), rule or "no AppArmor")
print("     keys go to:", secrets.place(), "| input method:", linuxdesk.input_method() or "none", "| window:", linuxdesk.platform() or "as Qt chooses", flush=True)
if secrets.place() == "file":
    secrets.set_key("smoke", "k-1")
    from types import SimpleNamespace

    check("a key kept and given back", secrets.get_key(SimpleNamespace(id="smoke", api_key_env=None, api_key_keyring=True)) == "k-1", oct((home / "keys.json").stat().st_mode & 0o777))
    secrets.delete_key("smoke")
ffmpeg = root / "tools" / "codecut" / "tools" / "ffmpeg"
r = subprocess.run([str(ffmpeg), "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=320x180:d=1", "-y", str(home / "t.mp4")], capture_output=True, text=True)
check("ffmpeg makes a film", r.returncode == 0 and (home / "t.mp4").stat().st_size > 1000, r.stderr[-200:])

patience = float(os.environ.get("SMOKE_PATIENCE", 1))  # a slow computer (a virtual one): everything may take this many times longer
sys.path.append(str(Path(__file__).resolve().parent))
import smoke_work  # noqa: E402

chosen = TOOLS if a.tools == "all" else [t for t in a.tools.split(",") if t]
smoke_work.prepare(home / "work")
hands = ThreadPoolExecutor(3)
at_work = {} if a.idle else {t: hands.submit(smoke_work.work, t, home / "work", 120 * patience) for t in smoke_work.WORK if a.tools == "all" or t in chosen}

from codedoctor import config as config_mod  # noqa: E402
from codedoctor.backend import Backend  # noqa: E402
from codedoctor.desktop import app as app_mod, first_run, i18n, projects, tool_view  # noqa: E402

i18n.set_language(a.lang)
qapp = app_mod.make_app()
projects.save_setup(first_run.build_setup({"chosen": ["api"], "preset": "ollama", "url": "http://localhost:11434/v1", "key": "", "model": "none", "fix": True})[0])
cfg = config_mod.load(str(projects.for_folder(project)))
win = app_mod.MainWindow(cfg, Backend(cfg))
win.prepare()
app_mod._show_main(qapp, win)


def pump(seconds: float, until=None) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        qapp.processEvents()
        if until and until():
            return True
        time.sleep(0.03)
    return bool(until and until())


def page(code: str):
    box: dict = {}
    win.web.view.page().runJavaScript(code, 0, lambda v: box.setdefault("v", v))
    pump(20, lambda: "v" in box)
    return box.get("v")


drawn = pump(60 * patience, lambda: bool(page("!!document.querySelector('.side .nav')")))
check("the window draws", drawn, f"{qapp.platformName()}, {win.width()}x{win.height()}, title {win.windowTitle()!r}")
pump(2 * patience)
win.grab().save(str(out / "window.png"))
if drawn:
    win.navigate("terminal")
    pump(20 * patience, lambda: bool(page("!!document.querySelector('.xterm-screen')")))
    win.web.bridge.term_input("echo lumen-$((40+2))\r")
    text = "[...document.querySelectorAll('.xterm-rows > div')].map(d => d.textContent).join('|')"
    check("the terminal answers", pump(20 * patience, lambda: "lumen-42" in (page(text) or "")), page("(document.querySelector('.term-head span') || {}).textContent"))
    win.navigate("terminal")
    (home / "3d.html").write_text("<title>wait</title><canvas id=c></canvas><script>document.title = c.getContext('webgl2') ? 'three' : 'flat'</script>", encoding="utf-8")
    win.navigate("browser")
    pump(1)
    win.browser.go((home / "3d.html").as_uri())

    def title() -> str:
        return win.browser.current().title() if win.browser.current() is not None else ""
    pump(15 * patience, lambda: title() in ("three", "flat"))
    check("the browser, a page in 3D", title() == "three", title())
    win.navigate("browser")
    for name in chosen:
        win.home.composer.mentions = [name]
        win._tool_pick = name
        win.follow_tool()
        ready = pump(60 * patience, lambda: win.tool_view.info.get("state") in ("ready", "failed"))
        inside, colours = False, 0
        if win.tool_view.info.get("state") == "ready" and linuxdesk.embeds():
            from codedoctor.computer.x11 import X11Desktop

            desk = X11Desktop()

            def look():
                global colours
                boxes = win.tool_view.sandbox_windows()
                img = desk.capture_window(boxes[0].handle) if boxes else None
                if img is None:
                    return False
                img.save(out / f"{name}.png")
                colours = len(img.convert("RGB").resize((200, 200)).getcolors(40000) or [])
                return colours > 40
            inside = pump(40 * patience, look)
            if inside:  # the mouse goes over it and clicks once in the middle: it is still there afterwards, and still draws
                box = win.tool_view.sandbox_windows()[0]
                left, top, right, bottom = box.rect
                for x, y in ((0.3, 0.3), (0.5, 0.5)):
                    desk.post_click(box.handle, int(left + (right - left) * x), int(top + (bottom - top) * y), "left", 1)
                    pump(0.7)
                inside = bool(win.tool_view.sandbox_windows()) and pump(10 * patience, look)
                if not inside:
                    win.tool_view.info["why"] = "gone once the mouse was on it"
        check(f"{name} inside the window", ready and (inside or not linuxdesk.embeds()), win.tool_view.info.get("why") or f"{colours} colours")
for name, job in at_work.items():
    pump(400 * patience, job.done)
    check(f"{name} at work", *(job.result() if job.done() else (False, "not finished in time")))
closed = win.close() or pump(20, lambda: not win.isVisible())
check("the window closes", closed or not win.isVisible())
print("ALL PASSED" if not bad else "SOMETHING FAILED: " + ", ".join(bad), flush=True)
from codedoctor import engines  # noqa: E402

engines._stop_all()
app_mod.end_process(0 if not bad else 1)
