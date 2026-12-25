"""Lumen on a Mac (2026-12-24): the parts that can be checked without a screen, most of them on any computer. What needs the
Mac's desktop - the window, the menu bar, the tools beside the chat, the keychain - is tried with the finished app
(tools/mac_smoke.py)."""

from __future__ import annotations

import base64
import importlib.util
import io
import json
import os
import plistlib
import re
import struct
import subprocess
import sys
import threading
import time
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from codedoctor import programs, update
from codedoctor.computer import macos
from codedoctor.desktop import here, macdesk, macwords
from codedoctor.mac import native

ROOT = Path(__file__).resolve().parents[2]
LANGS = ("zh", "en", "fr", "es", "de", "it", "pt")
OTHERS = ("凭据", "Credential", "identification Windows", "credenciales", "redenciais", "credenziali", "Anmeldeinf", "Ctrl", "Strg", "D:/games")
on_a_mac = pytest.mark.skipif(sys.platform != "darwin", reason="a Mac's own")


@pytest.fixture
def mac(monkeypatch):
    for module, name, value in ((here, "MAC", True), (here, "WINDOWS", False), (here, "LINUX", False), (here, "GAME", "/Applications/MyGame.app"),
                                (here, "shell_name", lambda: "zsh")):
        monkeypatch.setattr(module, name, value)


def catalog(lang: str) -> dict:
    return json.loads((ROOT / f"daemon/codedoctor/desktop/locale/{'en' if lang == 'zh' else lang}.json").read_text(encoding="utf-8"))


# --- what things are called ----------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("lang", LANGS)
def test_no_text_speaks_of_windows_own_things_or_keys_on_a_mac(mac, lang):
    checked = 0
    for part in catalog(lang).values():
        for zh, out in part.items():
            if re.search(r"凭据管理器|D:/games|Ctrl|\bF1\b", zh):
                got = here.words(zh if lang == "zh" else out, lang)
                assert not [w for w in OTHERS if w in got], got
                checked += 1
    assert checked > 20
    page = here.page(lang)  # the same for the page's own texts (web/src/i18n.js)
    assert page["shell"] == "zsh" and page["alone"]["Ctrl K"] == "⌘K" and page["alone"]["F1"] == "⌘?"


def test_a_shortcut_is_written_the_macs_way(mac):
    for text, wanted in {"Ctrl+B": "⌘B", "Ctrl+Shift+B": "⇧⌘B", "Strg+Umschalt+N": "⇧⌘N", "Ctrl+Mayús+N": "⇧⌘N", "Ctrl+Alt+End": "⌃⌥Esc",
                         "Strg+Alt+Ende": "⌃⌥Esc", "F1": "⌘?", "F1 打开": "⌘? 打开", "F10": "F10", "F12": "F12"}.items():
        assert here.keys(text) == wanted
    assert here.STOP_KEYS == macos.MacDesktop.STOP_HOTKEY


@pytest.mark.parametrize("system", ["mac", "linux"])
@pytest.mark.parametrize("lang", [*LANGS, "zh-TW"])
def test_the_feature_book_is_about_this_computer(monkeypatch, system, lang):
    pytest.importorskip("PySide6")
    from codedoctor import secrets
    from codedoctor.desktop import manual

    windows = manual.BOOK.joinpath(f"{'zh' if lang == 'zh-TW' else lang}.md").read_text(encoding="utf-8")
    for name, value in (("MAC", system == "mac"), ("LINUX", system == "linux"), ("WINDOWS", False), ("shell_name", lambda: "zsh")):
        monkeypatch.setattr(here, name, value)
    monkeypatch.setattr(secrets, "place", lambda: "keyring")
    book = manual.text_of(lang)
    bad = ("Windows", "PowerShell", "setup.ps1", "Lumen.cmd", "Program Files", "Python 3.12", "taskbar", "tâches clignote", "barra de tarefas", "barra de tareas",
           "Taskleiste", "barra delle applicazioni", "任务栏", "工作列", "凭据管理器", *(("Ctrl", "Strg") if system == "mac" else ()))
    assert not [line for line in book.split("\n") if any(w in line for w in bad)]
    assert ("Lumen-mac-arm64.dmg" in book and "⌃⌥Esc" in book and "⇧⌘B" in book) if system == "mac" else ".tar.gz" in book
    assert len(book.split("\n")) - len(windows.split("\n")) == (2 if system == "mac" else 0)  # its two permissions are a paragraph of their own


def test_the_menu_bar_has_its_words_in_every_language():
    pytest.importorskip("PySide6")
    for key, words in macwords.WORDS.items():
        assert len(words) == len(LANGS) and all(w and w == w.strip() for w in words), key
        for i, lang in enumerate(LANGS):
            assert macwords.word(key, lang) == words[i]
    assert macwords.word("window", "zh-TW") == "視窗" and macwords.word("quit", "xx") == "Quit Lumen"
    assert set(macwords.QT.values()) <= set(macwords.WORDS)


# --- programs ------------------------------------------------------------------------------------------------------------------

def test_a_lumen_from_finder_finds_what_a_terminal_finds(monkeypatch, tmp_path):
    from codedoctor.desktop import linuxdesk

    brew, usual = tmp_path / "homebrew", tmp_path / "usual"
    brew.mkdir()
    usual.mkdir()
    asked = []
    monkeypatch.setattr(macdesk, "_paths_files", lambda: [str(brew), str(usual), str(tmp_path / "gone")])
    monkeypatch.setattr(macdesk, "_ask_shell", lambda: asked.append(1))
    monkeypatch.setattr(linuxdesk, "usual_places", lambda: [])
    monkeypatch.setenv("PATH", str(tmp_path))
    macdesk.usual_places()
    got = os.environ["PATH"].split(os.pathsep)
    assert [p for p in got if p.startswith(str(tmp_path))] == [str(brew), str(usual), str(tmp_path)]
    time.sleep(0.1)
    assert asked == [1]
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/local/bin", str(tmp_path)]))  # from a terminal: as it is
    macdesk.usual_places()
    assert os.environ["PATH"] == os.pathsep.join(["/usr/local/bin", str(tmp_path)]) and asked == [1]


@pytest.mark.skipif(os.name == "nt", reason="a shell of Unix")
def test_the_users_own_shell_says_what_it_adds(monkeypatch, tmp_path):
    from codedoctor.desktop import posixpty

    shell = tmp_path / "sh"
    shell.write_text('#!/bin/sh\necho "welcome back"\nPATH="/one:/two"\neval "$4"\n', encoding="utf-8")
    shell.chmod(0o755)
    monkeypatch.setattr(posixpty, "shell", lambda: str(shell))
    monkeypatch.setenv("PATH", "/usr/bin:/two")
    macdesk._ask_shell()
    assert os.environ["PATH"] == "/one:/two:/usr/bin"
    shell.write_text("#!/bin/sh\nsleep 30\n", encoding="utf-8")
    monkeypatch.setenv("PATH", "/usr/bin")
    started = time.monotonic()
    macdesk._ask_shell(0.5)  # a shell that asks something at its start is not waited for
    assert time.monotonic() - started < 5 and os.environ["PATH"] == "/usr/bin"


@pytest.mark.skipif(os.name == "nt", reason="a shell of Unix")
def test_the_shell_knows_its_width_from_the_start(monkeypatch, tmp_path):
    """zsh fills its first line to the end of the window: with a guessed width a mark is left above the prompt."""
    from codedoctor.desktop import posixpty

    shell = tmp_path / "sh"
    shell.write_text("#!/bin/sh\nstty size\n", encoding="utf-8")
    shell.chmod(0o755)
    monkeypatch.setattr(posixpty, "shell", lambda: str(shell))
    said, gone = [], threading.Event()
    posixpty.Pty("", str(tmp_path), 63, 21, on_output=said.append, on_exit=gone.set)
    assert gone.wait(10) and "".join(said).split() == ["21", "63"]


def test_a_terminal_starts_when_the_page_has_measured_it(monkeypatch):
    from types import SimpleNamespace

    from codedoctor.desktop import web_dock

    started, later = [], []
    monkeypatch.setattr(web_dock.Console, "start", lambda self: started.append(self.args))
    monkeypatch.setattr(web_dock.QTimer, "singleShot", lambda ms, call: later.append(call))
    web = SimpleNamespace(bridge=SimpleNamespace(term=SimpleNamespace(emit=lambda text: None)), push_side=lambda **k: None)

    def opened():
        started.clear(), later.clear()
        dock = web_dock.WebDock(web, None, "/x")
        dock.show_tab("terminal")
        assert not started and len(later) == 1
        return dock

    dock = opened()
    dock.resize(63, 21)
    assert not started
    assert dock.term_state()["alive"] and started == [("/x", 63, 21)]
    dock.resize(70, 21), dock.show_tab("terminal"), dock.term_state(), later[0]()
    assert len(started) == 1 and len(later) == 1  # one shell
    dock = opened()  # the size only after the question
    dock.term_state()
    assert not started
    dock.resize(63, 21)
    assert started == [("/x", 63, 21)]
    dock = opened()  # a page that says nothing
    later[0]()
    assert started == [("/x", 100, 30)]
    dock = opened()  # closed before
    dock.shutdown()
    later[0]()
    assert not started


@pytest.mark.skipif(os.name == "nt", reason="links")
def test_a_door_to_apples_tools_is_not_a_program(monkeypatch, tmp_path):
    """/usr/bin/git without the developer tools only opens a window that offers to install them."""
    own = tmp_path / "own"
    own.mkdir()
    (own / "git").write_text("#!/bin/sh\n", encoding="utf-8")
    (own / "git").chmod(0o755)
    monkeypatch.setattr(programs, "MAC", True)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", str(own)]))
    monkeypatch.setattr(programs, "developer_tools", lambda: True)
    assert not programs.door("/usr/bin/git") and programs.git() == programs.which("git")
    if not os.path.exists("/usr/bin/git"):
        return
    monkeypatch.setattr(programs, "developer_tools", lambda: False)
    assert programs.door("/usr/bin/git") and programs.which("git") == str(own / "git") == programs.git()
    monkeypatch.setenv("PATH", "/usr/bin")
    assert programs.which("git") is None
    with pytest.raises(FileNotFoundError):
        programs.git()


def test_nothing_in_lumen_starts_git_past_the_door():
    """`git` by its bare name would open Apple's window on a Mac without the tools."""
    bad = []
    for f in sorted((ROOT / "daemon" / "codedoctor").rglob("*.py")):
        text = f.read_text(encoding="utf-8")
        bad += [f"{f.name}:{text[:m.start()].count(chr(10)) + 1}" for m in re.finditer(r"""(run|Popen|exec|check_output)\(\s*\[\s*["']git["']""", text)]
    assert not bad


# --- seeing and acting in other programs ----------------------------------------------------------------------------------------

class Lib:
    """liblumenmac's functions, written down instead of done."""

    def __init__(self, see=1, act=1, windows=(), front=7):
        self.see, self.act, self.rows, self.front, self.did = see, act, list(windows), front, []

    def lumen_may_see(self, ask):
        self.did.append(("see?", ask))
        return self.see

    def lumen_may_act(self, ask):
        self.did.append(("act?", ask))
        return self.act

    def lumen_windows(self):
        return self.rows

    def lumen_put_away(self):
        return []

    def lumen_front_pid(self):
        return self.front

    def lumen_pointer(self, at):
        at[0], at[1] = 5.0, 5.0

    def lumen_keyboard(self, codes):  # a French keyboard: a where the American one has q
        for i in range(128):
            codes[i] = -1
        codes[ord("a")] = 0x0C

    def lumen_quit_app(self, pid, force):
        return 0

    def __getattr__(self, name):
        return lambda *a: self.did.append((name.removeprefix("lumen_"), *a)) or 1


def row(n, title, app, pid=7, layer=0, w=300.4, h=200.6):
    return {"id": n, "title": title, "app": app, "pid": pid, "layer": layer, "x": 10.2, "y": 20.7, "w": w, "h": h}


@pytest.fixture
def desk(monkeypatch):
    monkeypatch.setattr(native, "rows", lambda got: got)
    monkeypatch.setattr(macos, "TOOLS", {})

    def make(**kw):
        return macos.MacDesktop(Lib(**kw))
    return make


def test_windows_are_named_by_what_they_show_and_their_program(desk):
    d = desk(windows=[row(1, "报告.txt", "文本编辑"), row(2, "Safari", "Safari", 8), row(3, "", "邮件", 9), row(4, "Item-0", "控制中心", 10, layer=25), row(5, "", "x", 11, w=4)])
    assert [(w.handle, w.title) for w in d.windows()] == [(1, "报告.txt - 文本编辑"), (2, "Safari"), (3, "邮件")]
    assert d.windows()[0].rect == (10, 21, 310, 222) and d.foreground() == 1
    macos.TOOLS[2] = SimpleNamespace(pid=8)  # Lumen's own tool on the right: not another program's window
    assert [w.handle for w in d.windows()] == [1, 3]


def test_the_user_is_asked_once_and_the_ai_is_told_what_is_missing(desk):
    d = desk(see=0, act=0)
    limits = d.limits
    assert "Screen & System Audio Recording" in limits and "Accessibility" in limits
    assert d.lib.did == [("see?", 0), ("act?", 0)]  # reading the list asks nobody
    assert d.refused("launch") == "" and "Accessibility" in d.refused("click") and "Accessibility" in d.refused("type")
    assert [x for x in d.lib.did[2:]] == [("act?", 1), ("act?", 0)]  # the Mac's own window comes the first time only
    with pytest.raises(PermissionError, match="Screen Recording|Screen & System"):
        d.capture((0, 0, 10, 10))
    with pytest.raises(PermissionError, match="Accessibility"):
        d.type_text("x")
    assert desk().limits == ""


def test_keys_go_down_in_order_and_always_come_up(desk):
    d = desk()
    d.press(["a", "cmd"])  # what is held comes first; a by where the user's own keyboard has it
    assert [x for x in d.lib.did if x[0] == "key"] == [("key", 0x37, 1, 0), ("key", 0x0C, 1, 0), ("key", 0x0C, 0, 0), ("key", 0x37, 0, 0)]
    d = desk(windows=[row(1, "a", "A", 42)])
    d.post_text(1, "é\n")
    d.post_click(1, 30, 40, "left", 2)
    did = d.lib.did
    assert ("letter", "é".encode(), 42) in did and ("key", 0x24, 1, 42) in did
    assert [x[5] for x in did if x[0] == "mouse" and x[1] == 1] == [1, 2] and all(x[8:] == (42, 1) for x in did if x[0] == "mouse")


def test_a_tool_beside_the_chat_is_reached_without_the_macs_leave(desk):
    did = []
    tool = SimpleNamespace(pid=8, picture=lambda: "picture", click=lambda *a: did.append(a), type_text=did.append, press=did.append)
    d = desk(see=0, act=0)
    macos.TOOLS[5] = tool
    assert d.capture_window(5) == "picture"
    d.post_click(5, 1, 2, "left", 1)
    d.post_text(5, "你好")
    d.post_keys(5, ["cmd", "z"])
    assert did == [(1, 2, "left", 1), "你好", ["cmd", "z"]] and not d.lib.did


def test_only_programs_started_here_are_closed(desk):
    d = desk()
    assert d.close(os.getpid(), True) is False and not d.running(os.getpid())


@on_a_mac
def test_an_app_is_found_by_its_name_in_the_users_language():
    assert macos.find_app("Calculator") == "/System/Applications/Calculator.app" == macos.find_app("计算器") == macos.find_app("Rechner")
    assert macos.find_app("no such app at all") is None


@on_a_mac
@pytest.mark.skipif(not native.PATH.is_file(), reason="not built here (tools/make_mac.py --only helper)")
def test_the_macs_own_part_has_every_function_python_calls():
    assert native.lib() is not None


# --- the tools beside the chat --------------------------------------------------------------------------------------------------

@pytest.mark.skipif(os.name == "nt", reason="a pipe that does not wait")
def test_a_tool_answers_on_the_same_pipe():
    from codedoctor.desktop import macglue

    code = ("import json, sys\nfor raw in sys.stdin:\n    if raw.startswith('P '):\n        print('PLACE', raw.strip(), flush=True)\n        continue\n"
            "    ask = json.loads(raw)\n    if ask['do'] == 'quiet':\n        continue\n"
            "    out = {'error': 'no such thing'} if ask['do'] == 'bad' else {'got': len(ask.get('text', ''))}\n"
            "    print('LUMEN_DONE=' + json.dumps({'id': ask['id'], **out}), flush=True)\n")
    proc = subprocess.Popen([sys.executable, "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    tool, placed = macglue.Tool(proc, 5, None), []

    def read():
        for raw in proc.stdout:
            line = raw.decode().strip()
            tool.answered(line.removeprefix(macglue.ANSWER)) if line.startswith(macglue.ANSWER) else placed.append(line)
    threading.Thread(target=read, daemon=True).start()
    try:
        for _ in range(3):
            tool.place("P 1 2 3 4 9 1 1\n")  # said once: nothing changed
        assert tool.ask(do="type", text="x" * 300_000)["got"] == 300_000  # longer than the pipe holds at once
        with pytest.raises(RuntimeError, match="no such thing"):
            tool.ask(do="bad")
        with pytest.raises(TimeoutError):
            tool.ask(0.3, do="quiet")
        assert not tool._waiting and placed == ["PLACE P 1 2 3 4 9 1 1"]
        with pytest.raises(LookupError):
            tool.click(5, 5, "left", 1)  # put away
    finally:
        proc.kill()
        proc.wait()


def test_every_tool_has_the_same_shared_files():
    files = sorted((ROOT / "tools").glob("code*/embed.py"))
    if files:  # the tools have a history of their own: not in every checkout
        assert len({f.read_bytes() for f in files}) == 1 and "LUMEN_NATIVE" in files[0].read_text(encoding="utf-8")
        for name in ("i18n.py", "look.py"):
            assert len({f.read_bytes() for f in (ROOT / "tools").glob(f"code*/{name}")}) == 1, name


def of_a_tool(name: str, at: Path):
    """A shared file of the tools, as if it lay at this place."""
    source = next((ROOT / "tools").glob(f"code*/{name}.py"), None)
    if source is None:
        pytest.skip("the tools are not in this checkout")
    at.mkdir(parents=True)
    (at / f"{name}.py").write_bytes(source.read_bytes())
    spec = importlib.util.spec_from_file_location(f"tool_{name}", at / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_a_tool_starts_the_lumen_it_came_with(monkeypatch, tmp_path):
    """“交给 AI” in a tool runs codedoctor. No package has it as a command of its own, only its Python."""
    monkeypatch.delenv("CODEDOCTOR_SCRIPTS", raising=False)
    app = tmp_path / "Lumen.app"
    embed = of_a_tool("embed", app / "Contents" / "Resources" / "tools" / "codedeck")
    assert embed.lumen() == [str(app / "Contents" / "MacOS" / "Lumen"), "-P", "-m", "codedoctor"]  # the program the keychain knows
    assert embed.lumen(desktop=True) == ["/usr/bin/open", str(app)]
    embed = of_a_tool("embed", tmp_path / "Lumen" / "tools" / "codedeck")
    python = tmp_path / "Lumen" / "python" / ("python.exe" if os.name == "nt" else "bin/python3")
    python.parent.mkdir(parents=True)
    python.touch()
    assert embed.lumen() == [str(python), "-P", "-m", "codedoctor"]


@on_a_mac
def test_a_tools_window_names_the_keys_of_a_mac(monkeypatch, tmp_path):
    i18n = of_a_tool("i18n", tmp_path / "codedeck")
    monkeypatch.setenv("LUMEN_LANG", "zh")
    assert i18n._words(tmp_path)("保存 · Ctrl+S") == "保存 · ⌘S" and "⌘" in i18n.web_script(tmp_path)
    monkeypatch.setenv("LUMEN_LANG", "de")
    (tmp_path / "en.json").write_text(json.dumps({"重做 Ctrl+Shift+Z": "Redo Ctrl+Shift+Z"}), encoding="utf-8")
    (tmp_path / "de.json").write_text(json.dumps({"重做 Ctrl+Shift+Z": "Wiederholen Strg+Umschalt+Z"}), encoding="utf-8")
    assert i18n._words(tmp_path)("重做 Ctrl+Shift+Z") == "Wiederholen ⇧⌘Z"


# --- speech ---------------------------------------------------------------------------------------------------------------------

def test_what_was_said_is_written_down_by_the_mac(monkeypatch, tmp_path):
    from codedoctor.desktop import voice

    texts = catalog("en")["exact"]
    assert voice.NOT_ALLOWED in texts and voice.NO_LANGUAGE in texts  # both reach the screen


# --- updating -------------------------------------------------------------------------------------------------------------------

def test_the_app_is_replaced_by_the_user_as_a_whole(monkeypatch, tmp_path):
    """Nothing may be written into a signed app: the page says where the new one is."""
    for name, value in (("MAC", True), ("LINUX", False), ("START", "../MacOS/Lumen"), ("PYTHON", "../MacOS/Lumen")):
        monkeypatch.setattr(update, name, value)
    app = tmp_path / "Lumen.app" / "Contents" / "Resources"
    app.mkdir(parents=True)
    assert not update.by_package(app)
    (app.parent / "MacOS").mkdir()
    (app.parent / "MacOS" / "Lumen").write_bytes(b"")
    assert update.portable(app) and update.by_package(app)


# --- the package ----------------------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def mk():
    sys.path.insert(0, str(ROOT))
    try:
        spec = importlib.util.spec_from_file_location("make_mac", ROOT / "tools" / "make_mac.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(ROOT))


def test_the_lock_names_every_file_with_its_hash():
    lock = json.loads((ROOT / "tools" / "mac_lock.json").read_text(encoding="utf-8"))
    assert set(lock) == {"arm64"}
    files = [lock["arm64"]["python"], *lock["arm64"]["wheels"]]
    assert all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["size"] > 0 and f["url"].startswith("https://") for f in files)
    names = {w["name"].lower() for w in lock["arm64"]["wheels"]}
    assert {"keyring", "pyside6-essentials", "pyside6-webengine"} <= names
    assert not names & {"pywin32-ctypes", "colorama", "secretstorage", "jeepney", "python-xlib"}  # Windows' and Linux'


def library(cpu: int, asks: list[str]) -> bytes:
    """A library of nothing but its head, and the names it asks for."""
    commands = b""
    for name in asks:
        raw = name.encode() + b"\0"
        raw += b"\0" * (-len(raw) % 8)
        commands += struct.pack("<IIIIII", 0xC, 24 + len(raw), 24, 0, 0, 0) + raw
    return b"\xcf\xfa\xed\xfe" + struct.pack("<IIIIIII", cpu, 0, 6, len(asks), len(commands), 0, 0) + commands


def test_only_the_part_for_apples_chips_goes_in(mk):
    intel, apple = library(mk.CPU_X86_64, []).ljust(5000, b"i"), library(mk.CPU_ARM64, ["@rpath/QtCore.framework/Versions/A/QtCore"]).ljust(5000, b"a")
    both = b"\xca\xfe\xba\xbe" + struct.pack(">I", 2) + struct.pack(">IIIII", mk.CPU_X86_64, 0, 4096, 5000, 12) + struct.pack(">IIIII", mk.CPU_ARM64, 0, 12288, 5000, 12)
    both = both.ljust(4096, b"\0") + intel.ljust(8192, b"\0") + apple
    assert mk.thin(both) == apple and mk.thin(apple) == apple and mk.mach_o(apple)
    assert mk.loads(apple) == ["@rpath/QtCore.framework/Versions/A/QtCore"]
    only_intel = b"\xca\xfe\xba\xbe" + struct.pack(">I", 1) + struct.pack(">IIIII", mk.CPU_X86_64, 0, 4096, 5000, 12)
    with pytest.raises(SystemExit):
        mk.thin(only_intel.ljust(4096, b"\0") + intel)


def test_wheels_are_unpacked_without_what_only_developers_need(mk, tmp_path):
    w = tmp_path / "x-1-py3-none-any.whl"
    with zipfile.ZipFile(w, "w") as z:
        for name in ("x/__init__.py", "x-1.data/purelib/x/more.py", "x-1.data/scripts/x", "PySide6/Designer.app/Contents/Info.plist", "PySide6/QtSql.abi3.so", "PySide6/QtCore.pyi",
                     "PySide6/Qt/lib/QtCore.framework/Versions/A/Headers/q.h", "PySide6/Qt/translations/qtwebengine_locales/fr.pak",
                     "PySide6/Qt/translations/qtwebengine_locales/sw.pak"):
            z.writestr(name, "x")
        z.writestr("PySide6/QtCore.abi3.so", library(mk.CPU_ARM64, []))
    got = {i.path.removeprefix(mk.SITE + "/"): oct(i.mode) for i in mk.wheel_files(w)}
    assert got == {"x/__init__.py": "0o644", "x/more.py": "0o644", "PySide6/QtCore.abi3.so": "0o755", "PySide6/Qt/translations/qtwebengine_locales/fr.pak": "0o644"}


def test_qts_folders_are_links_again_and_unused_libraries_stay_out(mk):
    lib = f"{mk.SITE}/PySide6/Qt/lib"
    core, gui = library(mk.CPU_ARM64, []), library(mk.CPU_ARM64, ["@rpath/QtCore.framework/Versions/A/QtCore"])
    av = library(mk.CPU_ARM64, ["/usr/lib/libSystem.B.dylib"])
    found = [mk.Item(f"{mk.SITE}/PySide6/QtGui.abi3.so", library(mk.CPU_ARM64, ["@rpath/QtGui.framework/Versions/A/QtGui", "@loader_path/libavcodec.63.dylib"])),
             mk.Item(f"{lib}/QtGui.framework/Versions/A/QtGui", gui), mk.Item(f"{lib}/QtGui.framework/Resources/Info.plist", b"top"),
             mk.Item(f"{lib}/QtGui.framework/Versions/A/Resources/Info.plist", b"below"), mk.Item(f"{lib}/QtCore.framework/Versions/A/QtCore", core),
             mk.Item(f"{lib}/QtSql.framework/Versions/A/QtSql", gui), mk.Item(f"{lib}/libavcodec.63.dylib", av), mk.Item(f"{lib}/libavcodec.63.1.101.dylib", av)]
    kept = mk.without_unused_qt(found)
    assert not [i for i in kept if "QtSql" in i.path] and [i for i in kept if "QtCore.framework" in i.path]
    out = {i.path.removeprefix(lib + "/"): i for i in mk.linked(kept)}
    assert out["QtGui.framework/Resources"].link == "Versions/Current/Resources" and out["QtGui.framework/Versions/Current"].link == "A"
    assert out["QtGui.framework/Versions/A/Resources/Info.plist"].data == b"top" and "QtGui.framework/Resources/Info.plist" not in out


def test_python_never_writes_into_the_app(mk, tmp_path):
    """Its compiled files are there and are taken without a look at the source's date (which unpacking a DMG may change)."""
    if importlib.util.MAGIC_NUMBER != b"\xcb\r\r\n":
        pytest.skip("built with Python 3.12, as in the app")
    src = mk.Item("daemon/pkg/hello.py", b"WORD = 'hi'\n")
    ready = mk.compiled(src)
    assert ready.path == "daemon/pkg/__pycache__/hello.cpython-312.pyc"
    assert mk.compiled(mk.Item("daemon/pkg/broken.py", b"def (")) is None and mk.compiled(mk.Item("x.py", b"1")) is None
    for i in (src, ready):
        (tmp_path / i.path).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / i.path).write_bytes(i.data)
    os.utime(tmp_path / src.path, (1, 1))
    code = "import sys; sys.path.insert(0, sys.argv[1]); import hello; print(hello.WORD, hello.__cached__)"
    said = subprocess.run([sys.executable, "-c", code, str((tmp_path / src.path).parent)], capture_output=True, text=True).stdout.split()
    assert said[0] == "hi" and (tmp_path / ready.path).read_bytes() == ready.data


def test_what_the_app_says_about_itself(mk):
    about = plistlib.loads(plistlib.dumps(mk.info("1.2.3")))
    assert about["CFBundleShortVersionString"] == "1.2.3" and about["CFBundleIdentifier"] == "ca.lumenai.lumen" and about["CFBundleExecutable"] == "Lumen"
    asks = [k for k in about if k.endswith("UsageDescription")]
    assert {"NSMicrophoneUsageDescription", "NSSpeechRecognitionUsageDescription"} <= set(asks) and all(en and zh for en, zh in mk.ASKS.values())
    assert set(mk.ASKS) == set(asks)


def test_what_does_not_belong_into_the_app(mk):
    for rel in ("Lumen.cmd", "setup.ps1", "tests/daemon/test_mac.py", "web/src/App.jsx", "tools/linux/lumen", "tools/mac/launcher.c", "tools/make_mac.py", "tools/codecut/tools/x",
                "tools/codedeck/ui/DeckStudio.jsx", "tools/codedeck/ui/kit/AIPanel.jsx", "tools/codecut/demo/result.mp4"):
        assert mk.NOT_LUMEN.search(rel), rel
    for rel in ("daemon/codedoctor/desktop/app.py", "daemon/codedoctor/desktop/web_dist/index.html", "tools/codepage/page.py", "README.md",
                "tools/codedeck/ui/kit/en.json", "tools/codecut/demo/project.json", "tools/codecut/demo/video.mp4"):  # read while it runs: a window's words, its example
        assert not mk.NOT_LUMEN.search(rel), rel


# --- the page -------------------------------------------------------------------------------------------------------------------

def test_the_page_that_is_shown_knows_a_mac_like_its_source():
    """web_dist is built from web/src; the Mac's part has to be in both (it was put in by hand on the first Mac, without node)."""
    source = "".join((ROOT / "web" / "src" / f).read_text(encoding="utf-8") for f in ("i18n.js", "Sidebar.jsx", "Pages.jsx", "App.jsx"))
    built = "".join(f.read_text(encoding="utf-8") for f in (ROOT / "daemon/codedoctor/desktop/web_dist/assets").glob("index-*.js"))
    for mark in ("metaKey", "computer_leave"):
        assert mark in source and mark in built, mark


def test_a_picture_from_a_tool(tmp_path):
    from PIL import Image

    from codedoctor.desktop import macglue

    raw = io.BytesIO()
    Image.new("RGB", (3, 2), (1, 2, 3)).save(raw, "PNG")
    tool = SimpleNamespace(ask=lambda **what: {"png": base64.b64encode(raw.getvalue()).decode()})
    got = macglue.Tool.picture(tool)
    assert got.size == (3, 2) and got.getpixel((0, 0)) == (1, 2, 3)
