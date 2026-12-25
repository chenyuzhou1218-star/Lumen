"""Smoke test of Lumen.app (tools/make_mac.py), run with ITS OWN Python on a Mac, before a release:

    Lumen.app/Contents/MacOS/Lumen -E -s tools/mac_smoke.py [--out FOLDER] [--tools codepage,codecut | --tools all]

Its libraries load, the programs a terminal finds are found from Finder's bare start too, the real window draws in its own
colour with its menu, the terminal answers, tools open over the window and draw, each does its work once as the AI calls it,
a key is kept and given back, and nothing was written into the app. Everything happens in a data folder and a home folder of its own; no AI is asked, nothing is sent
anywhere, and the program the user is in keeps the keyboard. One line per check; pictures and report.json go to --out. The
exit code is 0 only when all passed.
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
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

faulthandler.enable()
TOOLS = ("code3d", "codecut", "codesound", "codepage", "codegame", "codedeck", "codedata", "codecad", "codefilm", "codetools", "codepdf")
ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--out", type=Path, default=Path(tempfile.gettempdir()) / "lumen-smoke")
ap.add_argument("--tools", default="codepage,codecut", help="the tools to open beside the chat, or: all")
ap.add_argument("--lang", default="en")
ap.add_argument("--idle", action="store_true", help="only look at the windows: no tool does its work")
a = ap.parse_args()
out = a.out.resolve()
out.mkdir(parents=True, exist_ok=True)
home = Path(tempfile.mkdtemp(prefix="lumen-smoke-"))
os.environ["CODEDOCTOR_HOME"] = str(home)
users_home, os.environ["HOME"] = os.environ.get("HOME", ""), str(home / "me")
os.environ["LUMEN_PROJECTS"] = str(home / "me" / "Documents")  # where the tools put their examples
(home / "me" / "Documents").mkdir(parents=True)
os.environ["LUMEN_NO_PHONE"] = os.environ["LUMEN_NO_SCHEDULER"] = "1"
os.environ["QT_MAC_DISABLE_FOREGROUND_APPLICATION_TRANSFORM"] = "1"
(home / "ui.json").write_text(json.dumps({"language": a.lang, "welcome": False}), encoding="utf-8")
project = home / "project"
project.mkdir()
(project / "README.md").write_text("# smoke\n", encoding="utf-8")
started, report, bad = time.time(), {}, []


def check(name: str, ok, note="") -> bool:
    report[name] = {"ok": bool(ok), "note": str(note), "at": round(time.time() - started, 1)}
    print(f"{'ok  ' if ok else 'BAD '} {name:30} {time.time() - started:6.1f} s  {note}", flush=True)
    if not ok:
        bad.append(name)
    (out / "report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return bool(ok)


app_folder = Path(sys.executable).resolve().parents[2]
resources = app_folder / "Contents" / "Resources"
print("macOS", platform.mac_ver()[0], platform.machine(), "| Python", platform.python_version(), "|", app_folder, flush=True)
outside = [p for p in sys.path if p and not Path(p).resolve().is_relative_to(app_folder) and Path(p).resolve() != Path(__file__).resolve().parent]
check("search path", not outside, outside or "all inside the app")
if str(resources / "daemon") not in sys.path:
    sys.path.insert(0, str(resources / "daemon"))
missing = []
for name in ("PySide6.QtWebEngineWidgets", "PySide6.QtPdfWidgets", "PySide6.QtMultimediaWidgets", "PySide6.QtSvg", "keyring", "PIL.Image", "pypdf", "tree_sitter_javascript",
             "tree_sitter_typescript", "pytest", "fastapi", "codedoctor.desktop.app"):
    try:
        importlib.import_module(name)
    except Exception as e:
        missing.append(f"{name}: {e}")
check("libraries", not missing, missing or "all load")

from codedoctor import video  # noqa: E402
from codedoctor.desktop import macdesk, macwords  # noqa: E402
from codedoctor.mac import native  # noqa: E402

lib = native.lib()
check("the Mac's own part", lib is not None and Path(native.PATH).resolve().is_relative_to(app_folder), native.PATH)
os.environ["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"  # as Finder starts a program
macdesk.usual_places(ask_shell=False)
check("programs as in a terminal", "/usr/local/bin" in os.environ["PATH"].split(":"), os.environ["PATH"][:110])
quiet = Path(video.python())
r = subprocess.run([str(quiet), "-c", "import sys, PySide6, PIL; print(sys.version.split()[0], sys.flags.dont_write_bytecode)"], capture_output=True, text=True)
check("the tools' own program", quiet.name == "Lumen Tool" and r.stdout.startswith("3.12"), (r.stdout + r.stderr[-300:]).strip())
# in the user's keychain for a moment, so with the user's home folder: with another one the Mac would ask to make a new keychain
KEEP = """
import os, sys; sys.path[:0] = [sys.argv[1]]
from types import SimpleNamespace
from codedoctor import secrets
which = SimpleNamespace(id=f"lumen-smoke-test-{os.getpid()}", api_key_env=None, api_key_keyring=True)
try:
    secrets.set_key(which.id, "k-1"); print(secrets.get_key(which))
finally:
    secrets.delete_key(which.id)
print(secrets.get_key(which))
"""
try:
    r = subprocess.run([sys.executable, "-E", "-s", "-c", KEEP, str(resources / "daemon")], capture_output=True, text=True, timeout=20, env={**os.environ, "HOME": users_home})
    got = r.stdout.split()
except subprocess.TimeoutExpired:
    got = "the keychain did not answer"
check("a key kept and given back", got == ["k-1", "None"], got or r.stderr[-300:])


# What the AI does with each tool, done once with this app's own programs while the windows are looked at. {here} is an empty folder.
WORK = {
    "codesound": ("init song", "render song --quality check", "midi song"),
    "codedeck": ("init deck", "build deck"),
    "codedata": ("init sales", "auto sales"),
    "codegame": ("init game", "build game", "play game", "pack game"),
    "codepage": ("init page", "build page --pictures"),
    "codelab": ("watch train.csv", "report train.csv -o report"),
    "codepdf": ("run images --args-file photo.json --out pdf", "run lock --args-file lock.json --out pdf"),
    "codecut": ("demo cut", "render cut/project.json -o cut.mp4"),
    "codefilm": ("init film", "check film", "voice voice --text 你好。Hello. --sentences", "build short"),
    "codecad": ("init part", "build part"),
    "code3d": ("init scene", "render scene --quality check"),
    "codetools": ("list",),  # and then every action on its own sample, see plugins()
}


def work(tool: str, folder: Path) -> tuple[bool, str]:
    from codedoctor import makers, model3d, video

    began, answer = time.time(), {}
    for line in WORK[tool]:
        args = line.split(" ")
        try:
            answer = model3d.run(args, folder, 120) if tool == "code3d" else video.run(args, folder, 120) if tool == "codecut" else makers.run(tool, args, folder, 120)
        except Exception as e:  # noqa: BLE001 (named below)
            answer = {"error": repr(e)}
        error = str(answer.get("error") or "")
        if not answer.get("ok") and "Blender" in error and not Path("/Applications/Blender.app").exists():
            return True, "left out: no Blender on this Mac"
        if not answer.get("ok"):
            return False, f"{line}: {error[-300:]}"
    return plugins([p["id"] for p in answer["plugins"]], folder) if tool == "codetools" else (True, f"{len(WORK[tool])} commands, {time.time() - began:.0f} s")


def plugins(ids: list, folder: Path) -> tuple[bool, str]:
    """Every action of every small plugin, on the sample it brings."""
    from codedoctor import makers

    with ThreadPoolExecutor(4) as four:
        done = [x for part in four.map(lambda i: makers.run("codetools", ["check", i], folder, 120), ids) for x in part.get("results") or [{"plugin": "?", "action": part.get("error"), "ok": False}]]
    wrong = [x for x in done if not x["ok"]]
    films = [x for x in wrong if "ffmpeg" in str(x.get("said")).lower()]
    names = ", ".join(f"{x['plugin']}.{x['action']}: {x.get('said', '')}" for x in wrong if x not in films)
    return not names, names or f"{len(ids)} plugins, {len(done)} actions" + (f", {len(films)} without FFmpeg" if films else "")


bench = home / "work"
bench.mkdir()
(bench / "train.csv").write_text("step,loss\n" + "".join(f"{i},{2 / (1 + i / 50):.4f}\n" for i in range(300)), encoding="utf-8")
(bench / "sales").mkdir()
(bench / "sales" / "sales.csv").write_text("日期,地区,金额\n" + "".join(f"2026-{i % 12 + 1:02d}-03,{'东西'[i % 2]}区,{100 + i * 7 % 90}\n" for i in range(60)), encoding="utf-8")
from PIL import Image  # noqa: E402

Image.new("RGB", (600, 400), "teal").save(bench / "photo.jpg")
(bench / "short").mkdir()  # a film of one photo, with the Mac's voice, music and a subtitle
(bench / "short" / "film.json").write_text(json.dumps({"title": "短片", "style": "古风", "music": {"style": "古风", "seed": 3}, "voice": {"on": True, "name": "", "rate": 0},
                                                       "shots": [{"picture": "../photo.jpg", "seconds": 2, "move": "推近", "say": "你好，这是朗读。"}], "end": ""}, ensure_ascii=False), encoding="utf-8")
(bench / "photo.json").write_text(json.dumps({"files": [str(bench / "photo.jpg")]}), encoding="utf-8")
(bench / "lock.json").write_text(json.dumps({"file": str(bench / "pdf" / "photo.pdf"), "password": "abc123"}), encoding="utf-8")
chosen = TOOLS if a.tools == "all" else [t for t in a.tools.split(",") if t]
hands = ThreadPoolExecutor(5)
at_work = {t: hands.submit(work, t, bench) for t in sorted(WORK, key="codetools".__ne__) if not a.idle and (a.tools == "all" or t in chosen)}  # the longest first

from codedoctor import config as config_mod  # noqa: E402
from codedoctor.backend import Backend  # noqa: E402
from codedoctor.desktop import app as app_mod, first_run, i18n, projects  # noqa: E402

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
        time.sleep(0.02)
    return bool(until and until())


def page(code: str):
    box: dict = {}
    win.web.view.page().runJavaScript(code, 0, lambda v: box.setdefault("v", v))
    pump(20, lambda: "v" in box)
    return box.get("v")


drawn = pump(60, lambda: bool(page("!!document.querySelector('.side .nav')")))
check("the window draws", drawn, f"{qapp.platformName()}, {win.width()}x{win.height()}, title {win.windowTitle()!r}")
pump(1)
win.grab().save(str(out / "window.png"))
titles = [m.title() for m in win.mac_menu.menus.values()] if win.mac_menu else []
check("the menu bar", titles == [macwords.word(k, a.lang) for k in ("file", "edit", "view", "window", "help")], " ".join(titles))
if drawn:
    win.navigate("terminal")
    pump(20, lambda: bool(page("!!document.querySelector('.xterm-screen')")))
    win.web.bridge.term_input("echo lumen-$((40+2))\r")
    check("the terminal answers", pump(20, lambda: "lumen-42" in win.dock.term_state().get("log", "")), page("(document.querySelector('.term-head span') || {}).textContent"))
    win.navigate("terminal")
    for name in chosen:
        win.home.composer.mentions = [name]
        win._tool_pick = name
        win.follow_tool()
        ready = pump(40, lambda: win.tool_view.info.get("state") in ("ready", "failed"))
        tool, colours, where = win.tool_view.mac.tools.get(win.tool_view.current) if win.tool_view.mac else None, 0, ""
        if win.tool_view.info.get("state") == "ready" and tool is not None:
            pump(8, lambda: bool(tool.rect))

            def look() -> bool:
                global colours
                box: dict = {}
                threading.Thread(target=lambda: box.setdefault("p", tool.picture()), daemon=True).start()
                if not pump(10, lambda: "p" in box) or box["p"] is None:
                    return False
                box["p"].convert("RGB").save(out / f"{name}.png")
                colours = len(box["p"].convert("RGB").resize((200, 200)).getcolors(40000) or [])
                return colours > 40
            if pump(20, look):
                pump(0.8)  # its parts have found their places by then: the picture that is kept
                look()
            where = tool.rect
        check(f"{name} beside the chat", ready and colours > 40, win.tool_view.info.get("why") or f"{colours} colours at {where}")
for name, job in at_work.items():
    pump(100, job.done)
    check(f"{name} at work", *(job.result() if job.done() else (False, "not finished in 100 s")))
closed = win.close() or pump(20, lambda: not win.isVisible())
check("the window closes", closed or not win.isVisible())
new = [str(p.relative_to(app_folder)) for p in app_folder.rglob("*") if not p.is_symlink() and p.stat().st_mtime > started]
r = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", str(app_folder)], capture_output=True, text=True)
check("nothing written into the app", not new and r.returncode == 0, new[:5] or r.stderr.strip()[-200:] or "its signature is whole")
print("ALL PASSED" if not bad else "SOMETHING FAILED: " + ", ".join(bad), flush=True)
from codedoctor import engines  # noqa: E402

engines._stop_all()
app_mod.end_process(0 if not bad else 1)
