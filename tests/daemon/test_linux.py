"""Lumen on Linux (2026-12-22): the parts that can be checked on any computer. What needs a Linux desktop - the window, the
tools inside it, typing, notifications - was tried on one (tools/linux_smoke.py)."""

from __future__ import annotations

import io
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from codedoctor import secrets, update
from codedoctor.desktop import here, linuxdesk, locale

ROOT = Path(__file__).resolve().parents[2]
LANGS = ("zh", "en", "fr", "es", "de", "it", "pt")
WINDOWS_WORDS = ("Windows", "凭据", "Credential", "identification", "credenciales", "redenciais", "credenziali", "Anmeldeinf", "D:/")


@pytest.fixture
def linux(monkeypatch):
    for module in (here, secrets, linuxdesk, update):
        monkeypatch.setattr(module, "LINUX", True)
    monkeypatch.setattr(update, "START", "lumen")
    monkeypatch.setattr(update, "PYTHON", "python/bin/python3")
    monkeypatch.setattr(here, "WINDOWS", False)
    monkeypatch.setattr(here, "shell_name", lambda: "bash")


# --- what things are called ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("place", ["keyring", "file"])
@pytest.mark.parametrize("lang", LANGS)
def test_no_text_speaks_of_windows_own_things_on_linux(linux, monkeypatch, lang, place):
    monkeypatch.setattr(secrets, "place", lambda: place)
    cat = json.loads((ROOT / f"daemon/codedoctor/desktop/locale/{'en' if lang == 'zh' else lang}.json").read_text(encoding="utf-8"))
    checked = 0
    for part in ("exact", "templates"):
        for zh, out in cat[part].items():
            if "凭据管理器" in zh or "D:/games" in zh:
                got = here.words(zh if lang == "zh" else out, lang)
                assert not [w for w in WINDOWS_WORDS if w in got], got
                checked += 1
    assert checked > 15
    page = here.page(lang)  # the same for the page's own texts (web/src/i18n.js)
    assert page["shell"] == "bash" and all(a not in b for a, b in page["pairs"] if a != "PowerShell")


def test_the_names_are_untouched_on_windows():
    if sys.platform == "win32":
        assert here.words("已保存到 Windows 凭据管理器", "zh") == "已保存到 Windows 凭据管理器"
        assert here.page("zh") is None and secrets.place() == "keyring"


# --- the keys --------------------------------------------------------------------------------------------------------------

def test_a_desktop_without_a_keyring_keeps_the_keys_in_a_file_of_the_users_own(linux, monkeypatch, tmp_path):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path))
    monkeypatch.setattr(secrets, "_works", False)
    ep = SimpleNamespace(id="svc", api_key_env=None, api_key_keyring=True)
    assert secrets.place() == "file" and secrets.key_status(ep) == "missing"
    secrets.set_key("svc", "sk-一二三")
    assert secrets.get_key(ep) == "sk-一二三" and secrets.key_status(ep) == "keyring"
    if os.name != "nt":
        assert stat.S_IMODE((tmp_path / "keys.json").stat().st_mode) == 0o600
    from codedoctor import notify

    notify.set_secret("telegram", "123:abc")  # the phone's secrets go the same way
    assert notify.get_secret("telegram") == "123:abc" and secrets.get_key(ep) == "sk-一二三"
    secrets.delete_key("svc")
    notify.drop_secret("telegram")
    assert secrets.get_key(ep) is None and notify.get_secret("telegram") is None and "sk-" not in (tmp_path / "keys.json").read_text(encoding="utf-8")


def test_a_key_kept_in_the_file_is_found_once_the_desktop_has_a_keyring(linux, monkeypatch, tmp_path):
    monkeypatch.setenv("CODEDOCTOR_HOME", str(tmp_path))
    ep = SimpleNamespace(id="svc", api_key_env=None, api_key_keyring=True)
    monkeypatch.setattr(secrets, "_works", False)
    secrets.set_key("svc", "old")
    kept: dict = {}
    ring = SimpleNamespace(get_password=lambda s, a: kept.get(a), set_password=lambda s, a, k: kept.__setitem__(a, k),
                           delete_password=lambda s, a: kept.pop(a))
    monkeypatch.setattr(secrets, "_works", True)
    monkeypatch.setitem(sys.modules, "keyring", ring)
    assert secrets.get_key(ep) == "old"
    secrets.set_key("svc", "new")  # into the keyring, and the older copy in the file goes
    assert secrets.get_key(ep) == "new" and kept == {"svc": "new"} and "old" not in (tmp_path / "keys.json").read_text(encoding="utf-8")
    secrets.delete_key("svc")
    assert secrets.get_key(ep) is None and not kept


# --- updating --------------------------------------------------------------------------------------------------------------

def program(folder: Path, version: str) -> Path:
    for name, text in {"lumen": "#!/bin/sh\n", "daemon/codedoctor/__init__.py": f'__version__ = "{version}"\n', "python/bin/python3": "#!/bin/sh\n"}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def packed(path: Path, folder: Path, *more: tarfile.TarInfo) -> Path:
    with tarfile.open(path, "w:gz") as t:
        t.add(folder, "Lumen")
        for info in more:
            t.addfile(info, io.BytesIO(b"x" * info.size))
    return path


def test_the_linux_update_is_a_tar_unpacked_beside_the_folder(linux, tmp_path):
    app = program(tmp_path / "apps" / "Lumen", "0.3.0")
    (app / "mine.txt").write_text("the user's", encoding="utf-8")
    out = update.stage(packed(tmp_path / "n.tar.gz", program(tmp_path / "new" / "Lumen", "0.4.0")), app)
    assert out["version"] == "0.4.0" and out["carried"] == ["mine.txt"] and update.staged(app)["version"] == "0.4.0"
    script = update.switch_script(app, 4242).read_text(encoding="utf-8")
    assert "kill -0 4242" in script and script.index("Lumen.previous") < script.index("Lumen.new")
    evil = tarfile.TarInfo("../evil")
    evil.size = 1
    with pytest.raises(update.UpdateError):
        update.stage(packed(tmp_path / "bad.tar.gz", program(tmp_path / "b" / "Lumen", "9"), evil), app)
    assert not (tmp_path / "evil").exists() and not (tmp_path / "apps" / "evil").exists()
    link = tarfile.TarInfo("Lumen/out")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc"
    with pytest.raises(update.UpdateError):
        update.stage(packed(tmp_path / "link.tar.gz", program(tmp_path / "c" / "Lumen", "9"), link), app)


@pytest.mark.skipif(sys.platform != "linux", reason="the switch is a shell script")
def test_the_linux_switch_puts_everything_back_when_a_folder_cannot_be_moved(tmp_path):
    app = program(tmp_path / "apps" / "Lu men", "0.3.0")
    program(tmp_path / "apps" / "Lu men.new", "0.4.0")
    script = update.switch_script(app, 2 ** 22 + 1)
    text = script.read_text(encoding="utf-8").replace("setsid ./lumen", "true")
    script.write_text(text, encoding="utf-8")
    subprocess.run(["/bin/sh", str(script)], timeout=20)
    assert update._version_of(app) == "0.4.0" and update.previous(app)["version"] == "0.3.0"
    script = update.switch_script(program(tmp_path / "x" / "Lumen", "1"), 2 ** 22 + 1) if (tmp_path / "x" / "Lumen.new").exists() else None
    assert script is None


# --- the desktop -----------------------------------------------------------------------------------------------------------

def test_programs_are_found_where_a_terminal_finds_them(monkeypatch, tmp_path):
    for p in (".local/bin", ".nvm/versions/node/v18.1.0/bin", ".nvm/versions/node/v22.3.0/bin", ".nvm/versions/node/v9.0.0/bin"):
        (tmp_path / p).mkdir(parents=True)
    monkeypatch.setenv("PATH", os.pathsep.join(["/usr/bin", "/bin"]))
    monkeypatch.delenv("NVM_DIR", raising=False)
    new = linuxdesk.usual_places(tmp_path)
    assert str(tmp_path / ".local" / "bin") in new and str(tmp_path / ".nvm/versions/node/v22.3.0/bin") in new
    assert not [p for p in new if "v18" in p or "v9" in p]
    assert os.environ["PATH"].split(os.pathsep)[:2] == ["/usr/bin", "/bin"]  # the system's own first
    assert linuxdesk.usual_places(tmp_path) == []
    (tmp_path / ".nvm" / "alias").mkdir()
    (tmp_path / ".nvm" / "alias" / "default").write_text("18\n", encoding="utf-8")
    monkeypatch.setenv("PATH", "/usr/bin")
    assert str(tmp_path / ".nvm/versions/node/v18.1.0/bin") in linuxdesk.usual_places(tmp_path)


def test_fcitx_is_spoken_to_the_ibus_way(monkeypatch):
    for k in ("QT_IM_MODULES", "QT_IM_MODULE", "GTK_IM_MODULE", "XMODIFIERS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(linuxdesk, "_running", lambda *names: False)
    assert linuxdesk.input_method() == {}
    monkeypatch.setenv("XMODIFIERS", "@im=fcitx")
    assert linuxdesk.input_method()["QT_IM_MODULE"] == "ibus"


def test_the_rule_names_only_the_two_programs_in_lumens_folder():
    from pathlib import PurePosixPath

    text = linuxdesk.rule_text("lumen", PurePosixPath("/home/a/My [Lumen]/python"))
    assert 'profile lumen "/home/a/My \\[Lumen\\]/python/{bin/python3*,lib/python3*/site-packages/PySide6/Qt/libexec/QtWebEngineProcess}" flags=(unconfined)' in text
    assert re.findall(r"^  (\S.*)$", text, re.M) == ["userns,"]  # one permission, nothing else


def test_the_menu_entry_is_written_once_and_never_takes_anothers_place(linux, monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setattr(update, "by_package", lambda app=None: False)
    none = tmp_path / "no-system-entries"

    def folder(name):
        app = program(tmp_path / name, "1")
        (app / "tools" / "linux").mkdir(parents=True)
        (app / "tools" / "linux" / "lumen.desktop").write_text((ROOT / "tools/linux/lumen.desktop").read_text(encoding="utf-8"), encoding="utf-8")
        return app
    app = folder("我的 Lumen")
    assert linuxdesk.claim_menu(app, none)
    entry = tmp_path / "data" / "applications" / "lumen.desktop"
    text = entry.read_text(encoding="utf-8")
    assert f"Exec={linuxdesk._in_entry(str(app / 'lumen'))}\n" in text and "@" not in text and "StartupWMClass=Lumen" in text
    assert (tmp_path / "data/icons/hicolor/256x256/apps/lumen.png").stat().st_size > 1000
    assert not linuxdesk.claim_menu(app, none)  # there already
    if os.name != "nt":  # another Lumen that is still there keeps its place; one that is gone does not
        other = folder("second")
        assert not linuxdesk.claim_menu(other, none) and entry.read_text(encoding="utf-8") == text
        (app / "lumen").unlink()
        assert linuxdesk.claim_menu(other, none) and str(other) in entry.read_text(encoding="utf-8")
    none.mkdir()
    (none / "lumen.desktop").write_text("", encoding="utf-8")
    entry.unlink()
    assert not linuxdesk.claim_menu(app, none)  # a package's entry is there


def test_a_path_in_a_menu_entry():
    assert linuxdesk._in_entry("/home/a/My Lumen/lumen") == '"/home/a/My Lumen/lumen"'
    assert linuxdesk._in_entry("/a/100%/$x") == '"/a/100%%/\\\\$x"'


@pytest.mark.skipif(sys.platform != "linux", reason="Linux' process groups")
def test_what_lumen_started_ends_with_it(tmp_path):
    """A Lumen killed from outside: its tools and what they started go; what it did not adopt stays."""
    code = ("import subprocess, sys, time\nsys.path.insert(0, %r)\nfrom codedoctor.desktop import job\n"
            "a = subprocess.Popen(['/bin/sh', '-c', 'sleep 77 & sleep 78'], start_new_session=True)\n"
            "b = subprocess.Popen(['sleep', '79'])\nprint(job.adopt(a), job.adopt(b), a.pid, b.pid, flush=True)\ntime.sleep(60)\n") % str(ROOT / "daemon")
    lumen = subprocess.Popen([sys.executable, "-c", code], stdout=subprocess.PIPE, text=True)
    said = lumen.stdout.readline().split()
    assert said[:2] == ["True", "False"]
    lumen.kill()
    lumen.wait()
    import time

    time.sleep(3)
    alive = subprocess.run(["ps", "-eo", "pid,pgid,args"], capture_output=True, text=True).stdout
    try:
        assert not re.search(rf"^\s*\d+\s+{said[2]}\s", alive, re.M) and re.search(rf"^\s*{said[3]}\s", alive, re.M)
    finally:
        os.kill(int(said[3]), 9)


def test_when_a_command_needs_the_administrator():
    from codedoctor.agents import tools

    if sys.platform == "linux":
        assert tools._needs_admin("E: Could not open lock file /var/lib/dpkg/lock-frontend - open (13: Permission denied)\nare you root?")
        assert tools._needs_admin("cp: cannot create regular file '/etc/x': Permission denied")
        assert not tools._needs_admin("/bin/sh: 1: ./build.sh: Permission denied")  # a project's file without its x bit


# --- the packages -----------------------------------------------------------------------------------------------------------

def tool(name: str):
    import importlib.util

    spec = importlib.util.spec_from_file_location(name, ROOT / "tools" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def test_the_lock_names_every_file_with_its_hash():
    lock = json.loads((ROOT / "tools" / "linux_lock.json").read_text(encoding="utf-8"))
    assert set(lock) == {"x86_64", "aarch64"}
    for arch, part in lock.items():
        files = [part["python"], *part["wheels"], *part["debs"]]
        assert all(re.fullmatch(r"[0-9a-f]{64}", f["sha256"]) and f["size"] > 0 and f["url"].startswith("https://") for f in files)
        names = {w["name"].lower() for w in part["wheels"]}
        assert {"secretstorage", "jeepney", "python-xlib", "keyring", "pyside6-essentials"} <= names  # Linux' own needs, not Windows'
        assert not names & {"pywin32-ctypes", "colorama"}


def test_the_builder_unpacks_wheels_the_way_pip_does(tmp_path):
    mk = tool("make_linux")
    w = tmp_path / "x-1-py3-none-any.whl"
    with zipfile.ZipFile(w, "w") as z:
        z.writestr("x/__init__.py", "")
        z.writestr("x-1.data/purelib/x/more.py", "1")
        z.writestr("x-1.data/scripts/x", "#!python")
        z.writestr("PySide6/Qt/libexec/rcc", "no")
        z.writestr("PySide6/designer", "no")
        info = zipfile.ZipInfo("PySide6/Qt/libexec/QtWebEngineProcess")
        info.external_attr = 0o755 << 16
        z.writestr(info, "yes")
    got = {i.path.removeprefix(mk.SITE + "/"): oct(i.mode) for i in mk.wheel_files(w)}
    assert got == {"x/__init__.py": "0o644", "x/more.py": "0o644", "PySide6/Qt/libexec/QtWebEngineProcess": "0o755"}


def test_the_light_package_leaves_the_big_things_out(tmp_path):
    """--light: Lumen without the web window and the big tools; of Qt, what the window uses and the libraries these need."""
    mk = tool("make_linux")
    for rel in ("daemon/codedoctor/light.py", "daemon/codedoctor/desktop/app.py", "daemon/codedoctor/desktop/web_dist/index.html",
                "tools/codepage/page.py", "tools/webkit/webshell.py", "tools/linux/lumen", "web/src/App.jsx", "tests/x.py", "README.md"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x", encoding="utf-8")
    assert {rel for rel, _ in mk.lumen_files(tmp_path, light=True)} == {
        "LIGHT", "daemon/codedoctor/light.py", "daemon/codedoctor/desktop/app.py", "tools/linux/lumen", "README.md"}
    assert "LIGHT" not in {rel for rel, _ in mk.lumen_files(tmp_path)}
    needs = {b"window": ["libQt6Widgets.so.6"], b"widgets": ["libQt6Gui.so.6", "libxcb-icccm.so.4"], b"gui": [], b"quick": [], b"xcb": [], b"other": []}
    mk.elf = lambda data: {"needed": needs[data], "glibc": None, "soname": None}
    at = f"{mk.SITE}/PySide6"
    files = [mk.Item(f"{at}/{p}", data, 0o644) for p, data in (("QtWidgets.abi3.so", b"window"), ("QtQuick.abi3.so", b"quick"),
             ("Qt/lib/libQt6Widgets.so.6", b"widgets"), ("Qt/lib/libQt6Gui.so.6", b"gui"), ("Qt/lib/libQt6Quick.so.6", b"quick"))]
    kept, small = mk.light_qt(files, [("libxcb-icccm.so.4", b"xcb"), ("libtiff.so.5", b"other")])
    assert [i.path.removeprefix(at + "/") for i in kept] == ["QtWidgets.abi3.so", "Qt/lib/libQt6Widgets.so.6", "Qt/lib/libQt6Gui.so.6"]
    assert small == [("libxcb-icccm.so.4", b"xcb")]


@pytest.mark.skipif(sys.version_info[:2] != (3, 12), reason="built with Python 3.12, as in the package")
def test_the_first_start_finds_its_files_compiled(tmp_path):
    """Python takes the compiled file of the package as its own: the same source, size and date."""
    mk = tool("make_linux")
    src = mk.Item("daemon/pkg/hello.py", b"WORD = 'hi'\n")
    got = {i.path: i.data for i in mk.with_compiled([src, mk.Item("daemon/pkg/broken.py", b"def ("), mk.Item("tools/x.py", b"1")], 1700000000)}
    assert set(got) == {"daemon/pkg/hello.py", "daemon/pkg/__pycache__/hello.cpython-312.pyc", "daemon/pkg/broken.py", "tools/x.py"}
    for rel, data in got.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_bytes(data)
    f = tmp_path / "daemon/pkg/hello.py"
    os.utime(f, (1700000000, 1700000000))
    before = got["daemon/pkg/__pycache__/hello.cpython-312.pyc"]
    code = "import sys; sys.path.insert(0, sys.argv[1]); import hello; print(hello.WORD)"
    said = subprocess.run([sys.executable, "-v", "-c", code, str(f.parent)], capture_output=True, text=True)
    assert said.stdout.strip() == "hi" and "hello.cpython-312.pyc matches" in said.stderr
    assert (tmp_path / "daemon/pkg/__pycache__/hello.cpython-312.pyc").read_bytes() == before


def test_the_deb_is_a_deb(tmp_path):
    mk = tool("make_linux")
    mk.ar(tmp_path / "t.deb", [("debian-binary", b"2.0\n"), ("control.tar.gz", b"abc")], 1700000000)
    raw = (tmp_path / "t.deb").read_bytes()
    assert raw.startswith(b"!<arch>\ndebian-binary   1700000000  0     0     100644  4         `\n2.0\n") and raw.endswith(b"abc\n")
    text = mk.control("1.2", "aarch64", 10, ["libx"], (2, 31)).decode("utf-8")
    assert "Architecture: arm64\n" in text and "Depends: libc6 (>= 2.31), libx\n" in text and text.count("\nDescription:") == 1
    assert all(line.startswith(" ") for line in text.split("Description:")[1].splitlines()[1:])


def test_the_launchers_and_scripts_are_there():
    for name in ("lumen", "postinst", "prerm", "postrm"):
        assert (ROOT / "tools" / "linux" / name).read_text(encoding="utf-8").splitlines()[0] == "#!/bin/sh"
    entry = (ROOT / "tools/linux/lumen.desktop").read_text(encoding="utf-8")
    assert "Exec=@EXEC@" in entry and "Icon=@ICON@" in entry


def test_the_words_of_the_linux_window_are_in_every_language():
    for lang in LANGS[1:]:
        cat = json.loads((ROOT / f"daemon/codedoctor/desktop/locale/{lang}.json").read_text(encoding="utf-8"))["exact"]
        for zh in ("还差一步，Lumen 才能打开", "加上规则", "这次不隔离，直接打开", "退出", "这个 Lumen 是用安装包装的：下载新的安装包装上就更新了。"):
            assert cat.get(zh), (lang, zh)
    assert locale.catalog("fr")["exact"]["退出"] == "Quitter"


def test_a_package_says_where_the_source_of_its_ffmpeg_is():
    """2026-12-25: the note beside FFmpeg named 7.0.2 while 9.0.2 was packed. The builders stop at that now."""
    from tools import make_linux, make_mac

    assert make_mac.licensed is make_linux.licensed
    make_linux.licensed("imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v9.0.2")
    make_linux.licensed("imageio_ffmpeg/binaries/ffmpeg-macos-aarch64-v9.0")
    with pytest.raises(SystemExit, match="1.2.3"):
        make_linux.licensed("imageio_ffmpeg/binaries/ffmpeg-linux-x86_64-v1.2.3")


def test_the_tools_are_in_the_package(tmp_path, monkeypatch):
    """The tools have repositories of their own beside this one. 2026-12-25: packages were built without a single one of them."""
    from codedoctor.video import TOOLSETS

    mk = tool("make_linux")
    everything = {f"tools/{t}/{f}" for t in TOOLSETS for f in ("editor.py", "embed.py")} | {f"tools/codecut/tools/{f}" for f in (
        "ffmpeg", "NOTICE.md", "COPYING.GPLv3.txt", "IMAGEIO_FFMPEG_LICENSE.txt")} | {"daemon/codedoctor/desktop/app.py", "daemon/codedoctor/desktop/web_dist/index.html"}
    assert len(TOOLSETS) == 12
    mk.whole(everything)
    for one in ("tools/codefilm/editor.py", "tools/codecut/tools/NOTICE.md"):
        with pytest.raises(SystemExit, match=re.escape(one)):
            mk.whole(everything - {one})

    def repository(folder, files):
        for rel, text in files.items():
            (folder / rel).parent.mkdir(parents=True, exist_ok=True)
            (folder / rel).write_text(text, encoding="utf-8")
        for args in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"]):
            subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True)
    repository(tmp_path / "tools" / "codecut", {"editor.py": "1", "start.cmd": "no", "tools/NOTICE.md": "2"})
    (tmp_path / ".gitignore").write_text("tools/code*/\n", encoding="utf-8")
    repository(tmp_path, {"daemon/x.py": "3"})
    monkeypatch.setattr(mk, "REPO", tmp_path)
    assert {rel for rel, _ in mk.lumen_files(None)} == {".gitignore", "daemon/x.py", "tools/codecut/editor.py", "tools/codecut/tools/NOTICE.md"}


# --- what the first real start of the packages showed (2026-12-25) ------------------------------------------------------------

def test_no_package_has_playwright_without_a_browser_and_the_light_folder_has_its_own_name():
    make = tool("make_linux")
    assert {"playwright", "pyee", "greenlet"} <= make.NOT_WHEEL <= make.LIGHT_NOT_WHEEL
    source = (ROOT / "tools" / "make_linux.py").read_text(encoding="utf-8")
    assert '"Lumen-light" if a.light else "Lumen"' in source
    assert "espeak-ng" in re.search(r'"Recommends", "([^"]+)"', source)[1]  # CodeFilm reads aloud with it
    assert make.NOT_LUMEN.search("tools/codecut/CodeCut.lnk") and not make.NOT_LUMEN.search("tools/codecut/codecut.py")  # a shortcut names one computer and its user


WATCHED = """
import json, sys
real, sys.platform = sys.platform, sys.argv[1]
sys.path.insert(0, sys.argv[2])
import i18n
sys.platform = real
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget
app, put = QApplication([]), []
app.installEventFilter = lambda w: put.append(1)
win = QWidget(); QVBoxLayout(win); first = QLabel("保存"); win.layout().addWidget(first)
i18n.apply(win); win.show(); app.processEvents()
late = QLabel("打开"); win.layout().addWidget(late); app.processEvents()
print(json.dumps({"whole": len(put), "first": first.text(), "late": late.text()}))
"""


@pytest.mark.skipif(not (ROOT / "tools" / "codepage" / "i18n.py").exists(), reason="the tools are repositories of their own")
def test_the_tools_put_no_filter_of_pythons_on_the_whole_program_on_linux(tmp_path):
    """With one, a tool with a page in it ended as soon as the mouse was over the page, in every language but 中文."""
    files = sorted((ROOT / "tools").glob("code*/i18n.py"))
    assert len({f.read_bytes().replace(b"\r\n", b"\n") for f in files}) == 1  # the same file in every tool
    (tmp_path / "i18n.py").write_bytes(files[0].read_bytes())
    (tmp_path / "en.json").write_text(json.dumps({"保存": "Save", "打开": "Open"}, ensure_ascii=False), encoding="utf-8")
    env = {**os.environ, "LUMEN_LANG": "en", "QT_QPA_PLATFORM": "offscreen"}
    for system, whole in (("linux", 0), ("darwin", 0)):
        r = subprocess.run([sys.executable, "-X", "utf8", "-c", WATCHED, system, str(tmp_path)], capture_output=True, text=True, encoding="utf-8", env=env, timeout=60)
        assert r.returncode == 0, r.stderr[-800:]
        assert json.loads(r.stdout.strip().splitlines()[-1]) == {"whole": whole, "first": "Save", "late": "Open"}, system


def test_pages_may_draw_in_three_dimensions_on_linux():
    """Qt's engine gives a page no WebGL beside a window drawn by the processor, unless it is asked for like this."""
    app = (ROOT / "daemon" / "codedoctor" / "desktop" / "app.py").read_text(encoding="utf-8")
    assert re.search(r"plain_pages\(\)\n(?:\s*#.*\n)+\s*flags \+= \" --ignore-gpu-blocklist --use-gl=angle\"", app)
    player = ROOT / "tools" / "codegame" / "player.py"
    assert not player.exists() or "'--use-gl=angle ' if sys.platform.startswith('linux')" in player.read_text(encoding="utf-8")


PARTS = """(() => { const o = {}; for (const s of ['.side', '.rail', '.main', '.tool-pane']) { const e = document.querySelector(s), r = e && e.getBoundingClientRect();
  if (r && r.width) o[s] = [Math.round(r.left), Math.round(r.right)]; } o.window = innerWidth; return o; })()"""


@pytest.mark.skipif(not (ROOT / "tools" / "codepage" / "pageshot.py").exists(), reason="the tools are repositories of their own")
@pytest.mark.parametrize("what", ["tool=ready", "tool=ready&dock=terminal"])
def test_a_tool_beside_the_chat_is_never_cut_off(what, monkeypatch):
    """A screen of 1280 x 800 gives a window 994 wide: sidebar, chat and tool wanted 1048, and the tool's x was outside."""
    monkeypatch.syspath_prepend(str(ROOT / "tools" / "codepage"))
    from pageshot import Page

    page_file = ROOT / "daemon" / "codedoctor" / "desktop" / "web_dist" / "index.html"
    with Page(1000, 660) as p:
        p.goto(f"{page_file.as_uri()}?{what}", wait=1.0)
        for width in (600, 780, 800, 880, 994, 1040, 1060, 1366):
            p.size(width, 660)
            p.wait(0.15)
            parts = p.evaluate(PARTS)
            assert parts[".tool-pane"][1] <= parts["window"] + 1, (width, parts)
            assert parts[".tool-pane"][1] - parts[".tool-pane"][0] >= 200 and parts[".main"][1] - parts[".main"][0] >= 100, (width, parts)
