"""Build Lumen for Linux, on any computer (Windows too): nothing in it is compiled here, only put together.

    python tools/linux_fetch.py D:/downloads              the exact files of tools/linux_lock.json, each checked
    python tools/make_linux.py --downloads D:/downloads --out D:/build
                                     [--arch x86_64|aarch64] [--only tar|deb] [--light] [--source FOLDER] [--fast]

For each kind of computer:
  Lumen-linux-x86_64.tar.gz   a folder that runs anywhere, like the Windows download: ./lumen. It updates itself.
  Lumen-linux-x86_64.deb      the same in /opt/lumen, with its place in the menu; for Ubuntu, Debian, Mint ... (no version in the
                              name: the page's link always finds the newest release's)
  Lumen-light-linux-x86_64.tar.gz   with --light: without Chromium and the big tools, for a small computer (codedoctor/light.py)

What goes in:
  1. the committed files of this repository and of the tools' own ones, if they have such (git archive HEAD), without Windows' own
     scripts; or --source, a folder
  2. Python (python-build-standalone: runs on any distribution, wherever its folder is)
  3. Lumen's and the tools' libraries, their wheels unpacked, without what only Qt developers need
  4. small libraries Qt wants and many desktops lack (Debian's builds; tools/linux_lock.py DEBS), beside Qt's own
  5. ffmpeg for CodeCut (imageio-ffmpeg's static build)
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import posixpath
import re
import struct
import subprocess
import sys
import tarfile
import time
import warnings
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

REPO = Path(__file__).resolve().parents[1]
HERE = REPO / "tools" / "linux"
LOCK = REPO / "tools" / "linux_lock.json"
DEB_ARCH = {"x86_64": "amd64", "aarch64": "arm64"}
FILE_ARCH = {"x86_64": "x86_64", "aarch64": "arm64"}
SITE = "python/lib/python3.12/site-packages"
MAINTAINER = "chenyuzhou1218-star <333588661+chenyuzhou1218-star@users.noreply.github.com>"

# Windows' own, and what is not part of the program
NOT_LUMEN = re.compile(r"(\.cmd|\.ps1|\.exe|\.lnk|\.bat)$|^(site|\.github|\.git)(/|$)|__pycache__|\.pyc$|(^|/)node_modules/")
# of Python: its own tests, its editor, and Tk
NOT_PYTHON = re.compile(r"^python/(share/|lib/(tcl|tk|itcl|thread|libtcl|libtk)|lib/python3\.12/(test|idlelib|turtledemo|tkinter|lib2to3)/"
                        r"|lib/python3\.12/config-|lib/python3\.12/lib-dynload/_tkinter|bin/(idle|2to3|pydoc))")
# of Qt: headers, descriptions and programs for people who write programs with it, and its QML modules (no QML here)
NOT_QT = re.compile(r"^PySide6/(include|typesystems|glue|metatypes|examples|doc|scripts|support/deploy_lib)/|\.pyi$|^PySide6/Qt/(metatypes|qml|modules)/"
                    r"|^PySide6/(assistant|designer|linguist|lupdate|lrelease|qmlls|qmlformat|qmllint|qmlimportscanner|qmlcachegen|qmltyperegistrar|"
                    r"svgtoqml|balsam|balsamui|qsb|rcc|uic|qmltestrunner)$|^PySide6/Qt/libexec/(?!QtWebEngineProcess)"
                    r"|^PySide6/Qt/plugins/(designer|qmltooling|qmllint|qmlls|assetimporters|sceneparsers|canbus|geometryloaders|renderers|renderplugins|sqldrivers)/"
                    r"|^shiboken6_generator|^PySide6/Qt/lib/libQt6(3D|Charts|DataVis|Graphs|Quick3D|Designer|Bluetooth|Nfc|Sensors|SerialBus|SerialPort|"
                    r"RemoteObjects|Scxml|StateMachine|SpatialAudio|TextToSpeech|WebView|Lottie|VirtualKeyboard|HttpServer|Location|Help|Test|Sql|"
                    r"QuickTest|QuickTimeline|QuickVectorImage|QmlCompiler|QuickParticles|Wayland\w*Compositor|UiTools|Bodymovin|LabsAnimation|LabsPlatform|"
                    r"LabsSharedImage|LabsWavefrontMesh|LabsFolderListModel|LabsSettings|LabsSynchronizer|CanvasPainter|TaskTree)"
                    r"|^PySide6/Qt(3D\w*|Charts|DataVisualization|Graphs\w*|Quick3D|Designer|Bluetooth|Nfc|Sensors|SerialBus|SerialPort|RemoteObjects|"
                    r"Scxml|StateMachine|SpatialAudio|TextToSpeech|WebView|HttpServer|Location|Help|Test|Sql|QuickTest|UiTools|CanvasPainter|TaskTree)\.")
# The light Lumen: what of its files, of Python and of the libraries stays out, and what of Qt goes in (with the libraries these need)
LIGHT_NOT_LUMEN = re.compile(r"^(tools/(code|webkit)|web/|tests/|docs/|bench/|samples/|examples/|shortcuts/|daemon/codedoctor/desktop/web_dist/)")
LIGHT_NOT_PYTHON = re.compile(r"^python/(include/|lib/python3\.12/(ensurepip|pydoc_data|site-packages/pip|__phello__)|bin/(pip|python3-config|python3\.12-config)|lib/libpython3)|\.a$")
NOT_WHEEL = {"playwright", "pyee", "greenlet"}  # in no package: 160 MB with a Node of its own and without a browser. Lumen's tools draw with the engine inside Qt
LIGHT_NOT_WHEEL = NOT_WHEEL | {"pyside6", "pyside6-addons", "pyside6-webengine", "imageio-ffmpeg", "pypdf",
                   "fastapi", "starlette", "uvicorn", "pydantic", "pydantic-core", "annotated-types", "annotated-doc", "typing-inspection"}
LIGHT_QT = re.compile(r"^PySide6/(Qt(Core|Gui|Widgets|Network|Svg|DBus)\.|[^/]+\.py$|libpyside6\.|support/|Qt/plugins/(platforms/libq(xcb|offscreen|wayland)|"
                      r"platforminputcontexts/lib(ibus|compose)|imageformats/libq(gif|ico|jpeg|svg|webp)|iconengines/|platformthemes/|wayland-(shell-integration|decoration-client)/))")
# sonames that are not in the package -> the Debian packages that have them (either name: Ubuntu renamed some)
SYSTEM = {
    "libc.so.6": "", "libm.so.6": "", "libdl.so.2": "", "libpthread.so.0": "", "librt.so.1": "", "libutil.so.1": "", "libresolv.so.2": "",
    "ld-linux-x86-64.so.2": "", "ld-linux-aarch64.so.1": "", "libgcc_s.so.1": "libgcc-s1", "libstdc++.so.6": "libstdc++6", "libcrypt.so.1": "libcrypt1",
    "libEGL.so.1": "libegl1", "libGL.so.1": "libgl1", "libGLX.so.0": "libglx0", "libOpenGL.so.0": "libopengl0", "libGLESv2.so.2": "libgles2",
    "libglib-2.0.so.0": "libglib2.0-0 | libglib2.0-0t64", "libgthread-2.0.so.0": "libglib2.0-0 | libglib2.0-0t64",
    "libgobject-2.0.so.0": "libglib2.0-0 | libglib2.0-0t64", "libgio-2.0.so.0": "libglib2.0-0 | libglib2.0-0t64",
    "libnss3.so": "libnss3", "libnssutil3.so": "libnss3", "libsmime3.so": "libnss3", "libssl3.so": "libnss3",
    "libnspr4.so": "libnspr4", "libplc4.so": "libnspr4", "libplds4.so": "libnspr4", "libdbus-1.so.3": "libdbus-1-3",
    "libfontconfig.so.1": "libfontconfig1", "libfreetype.so.6": "libfreetype6", "libz.so.1": "zlib1g", "libexpat.so.1": "libexpat1",
    "libX11.so.6": "libx11-6", "libX11-xcb.so.1": "libx11-xcb1", "libXcomposite.so.1": "libxcomposite1", "libXdamage.so.1": "libxdamage1",
    "libXext.so.6": "libxext6", "libXfixes.so.3": "libxfixes3", "libXrandr.so.2": "libxrandr2", "libXtst.so.6": "libxtst6", "libXi.so.6": "libxi6",
    "libXrender.so.1": "libxrender1", "libxkbfile.so.1": "libxkbfile1", "libxkbcommon.so.0": "libxkbcommon0",
    "libxkbcommon-x11.so.0": "libxkbcommon-x11-0", "libxcb.so.1": "libxcb1", "libxcb-dri3.so.0": "libxcb-dri3-0", "libxcb-glx.so.0": "libxcb-glx0",
    "libxcb-randr.so.0": "libxcb-randr0", "libxcb-render.so.0": "libxcb-render0", "libxcb-shape.so.0": "libxcb-shape0", "libxcb-shm.so.0": "libxcb-shm0",
    "libxcb-sync.so.1": "libxcb-sync1", "libxcb-xfixes.so.0": "libxcb-xfixes0", "libxcb-xkb.so.1": "libxcb-xkb1", "libxshmfence.so.1": "libxshmfence1",
    "libasound.so.2": "libasound2 | libasound2t64", "libpulse.so.0": "libpulse0", "libpulse-mainloop-glib.so.0": "libpulse-mainloop-glib0",
    "libgbm.so.1": "libgbm1", "libdrm.so.2": "libdrm2", "libudev.so.1": "libudev1", "libgssapi_krb5.so.2": "libgssapi-krb5-2",
    "libICE.so.6": "libice6", "libSM.so.6": "libsm6", "libatomic.so.1": "libatomic1", "libmvec.so.1": "", "libzstd.so.1": "libzstd1", "liblzma.so.5": "liblzma5",
    "libbrotlidec.so.1": "libbrotli1", "libbrotlicommon.so.1": "libbrotli1", "libbz2.so.1": "libbz2-1.0", "libopus.so.0": "libopus0",
    "libevent-2.1.so.7": "libevent-2.1-7 | libevent-2.1-7t64", "libminizip.so.1": "libminizip1 | libminizip1t64", "libxml2.so.2": "libxml2",
    "libxslt.so.1": "libxslt1.1", "libwayland-server.so.0": "libwayland-server0",
    "libwayland-client.so.0": "libwayland-client0", "libwayland-cursor.so.0": "libwayland-cursor0", "libwayland-egl.so.1": "libwayland-egl1",
}
# sonames only a plugin or a module Lumen never loads asks for: no reason to ask for a package, nor to stop
NEVER_LOADED = re.compile(r"libgtk-3|libgdk|libpango|libatk|libcairo|libharfbuzz|libgdk_pixbuf|libcups|libpcsclite|libmysqlclient|libodbc|libpq|libmimerapi|"
                          r"libfbclient|libspeechd|libva|libvdpau|libgstreamer|libgst|libbluetooth|libts|libinput|libmtdev|libevdev|"
                          r"libtinfo|libncurses|libreadline|libpipewire|libQt6|libtcl|libtk")


def say(text: str) -> None:
    print(text, flush=True)


@dataclass
class Item:
    path: str  # under the program folder, with /
    data: bytes = b""
    mode: int = 0o644
    link: str = ""  # a symbolic link to this
    only: str = ""  # "tar": not in the .deb


# --- what goes in --------------------------------------------------------------------------------------------------------

def repositories() -> list[tuple[str, Path]]:
    """This one, and the tools', each with a history of its own (none of them has one in the public copy: all in this one)."""
    return [("", REPO), *((f"tools/{p.parent.name}/", p.parent) for p in sorted((REPO / "tools").glob("code*/.git")))]


def whole(there: set[str], ffmpeg: bool = True) -> None:
    """The twelve tools are in the package, each with its window, and FFmpeg's licence lies beside it. The tools have repositories
    of their own: on 2026-12-25 packages were built from this one alone, and nothing said so."""
    known = re.search(r"^TOOLSETS = \(([^)]*)\)", (REPO / "daemon" / "codedoctor" / "video.py").read_text(encoding="utf-8"), re.M)[1]
    must = [f"tools/{t}/{f}" for t in re.findall(r'"(\w+)"', known) for f in ("editor.py", "embed.py")]
    must += ["daemon/codedoctor/desktop/app.py", "daemon/codedoctor/desktop/web_dist/index.html"]
    if ffmpeg:
        must += [f"tools/codecut/tools/{f}" for f in ("ffmpeg", "NOTICE.md", "COPYING.GPLv3.txt", "IMAGEIO_FFMPEG_LICENSE.txt")]
    if lost := [f for f in must if f not in there]:
        raise SystemExit(f"{len(lost)} files are not in the package: " + ", ".join(lost[:8]))


def lumen_files(source: Path | None, light: bool = False):
    """The committed files, or a folder's."""
    if light:
        yield "LIGHT", b"This is the light Lumen: without Chromium and the big tools (daemon/codedoctor/light.py).\n"
        yield from ((rel, data) for rel, data in lumen_files(source) if not LIGHT_NOT_LUMEN.search(rel))
        return
    if source is not None:
        for f in sorted(source.rglob("*")):
            rel = f.relative_to(source).as_posix()
            if f.is_file() and not NOT_LUMEN.search(rel):
                data = f.read_bytes()
                yield rel, data
        return
    for top, folder in repositories():
        tar = subprocess.run(["git", "-C", str(folder), "archive", "--format=tar", "HEAD"], check=True, capture_output=True).stdout
        with tarfile.open(fileobj=io.BytesIO(tar)) as t:
            for m in t:
                if m.isfile() and not NOT_LUMEN.search(top + m.name):
                    yield top + m.name, t.extractfile(m).read()


def python_files(path: Path):
    with tarfile.open(path) as t:
        for m in t:
            if m.isdir() or NOT_PYTHON.search(m.name):
                continue
            if m.issym():
                yield Item(m.name, link=m.linkname, mode=0o777)
            elif m.isfile() or m.islnk():
                yield Item(m.name, t.extractfile(m).read(), 0o755 if m.mode & 0o100 else 0o644)


def wheel_files(path: Path):
    """A wheel, unpacked the way pip does: its files in site-packages, its data folder's parts where they belong."""
    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            if m.is_dir():
                continue
            name = m.filename
            data_part = re.match(r"^[^/]+\.data/(purelib|platlib|scripts|data|headers)/(.+)$", name)
            if data_part:
                if data_part.group(1) not in ("purelib", "platlib"):
                    continue
                name = data_part.group(2)
            if NOT_QT.search(name):
                continue
            data = z.read(m)
            mode = (m.external_attr >> 16) & 0o777
            yield Item(f"{SITE}/{name}", data, 0o755 if mode & 0o100 or (data[:4] == b"\x7fELF" and ".so" not in name) else 0o644)


def deb_libraries(path: Path):
    """The shared libraries of a small Debian package, each under the one name programs ask for (its soname)."""
    raw = path.read_bytes()
    assert raw[:8] == b"!<arch>\n"
    at, data = 8, None
    while at < len(raw):
        name, size = raw[at:at + 16].decode().strip().rstrip("/"), int(raw[at + 48:at + 58])
        if name.startswith("data.tar"):
            data = raw[at + 60:at + 60 + size]
        at += 60 + size + size % 2
    with tarfile.open(fileobj=io.BytesIO(data)) as t:
        for m in t:
            if m.isfile() and re.search(r"/lib[^/]+\.so\.[\d.]+$", m.name):
                content = t.extractfile(m).read()
                yield elf(content)["soname"], content


# They also need each other, and Debian's builds only look in the system's folders: whoever loads Qt has them loaded first
PRELOAD = b"""# Lumen (tools/make_linux.py): the small libraries beside Qt's own, in the order they need each other
def _lumen_first():
    import ctypes, os
    lib = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Qt", "lib")
    for name in @NAMES@:
        try:
            ctypes.CDLL(os.path.join(lib, name))
        except OSError:  # no X11 on this computer: then nothing asks for them either
            pass


_lumen_first()
"""


def tool_starter(name: str) -> bytes:
    return (f"#!/bin/sh\n# Starts {name} on its own (it also opens inside Lumen with @{name}).\n"
            'here=$(dirname "$(readlink -f "$0")")/..\n'
            f'cd "$here/tools/{name.lower()}" && exec "$here/python/bin/python3" -s editor.py "$@"\n').encode()


def light_qt(files: list[Item], small: list[tuple[str, bytes]]) -> tuple[list[Item], list[tuple[str, bytes]]]:
    """Of Qt and the small libraries, what the light window uses and what these need, one from the other."""
    root = f"{SITE}/"
    libs = {posixpath.basename(i.path): i for i in files if i.path.startswith(f"{root}PySide6/Qt/lib/")}
    beside, used = dict(small), set()
    keep = {i.path: i for i in files if not i.path.startswith(f"{root}PySide6/") or LIGHT_QT.search(i.path[len(root):])}
    todo = [i.data for i in keep.values()]
    while todo:
        for soname in elf(todo.pop())["needed"]:
            found = libs.pop(soname, None)
            if found is not None:
                keep[found.path] = found
                todo.append(found.data)
            elif soname in beside and soname not in used:
                used.add(soname)
                todo.append(beside[soname])
    return [i for i in files if i.path in keep], [lib for lib in small if lib[0] in used]


def licensed(exe: str) -> None:
    """The note beside FFmpeg has to say where the source of this very version is (GPL v3, section 6): the note once named another
    version than the one that was packed (2026-12-25)."""
    version = re.search(r"-v(\d+(?:\.\d+)+)$", exe)[1]
    if f"ffmpeg-{version}.tar.xz" not in (REPO / "tools" / "codecut" / "tools" / "NOTICE.md").read_text(encoding="utf-8"):
        raise SystemExit(f"tools/codecut/tools/NOTICE.md does not say where the source of FFmpeg {version} is ({exe})")


def items(arch: str, downloads: Path, source: Path | None, light: bool = False):
    """Every file of the program folder."""
    part = json.loads(LOCK.read_text(encoding="utf-8"))[arch]
    small = [lib for d in part["debs"] for lib in deb_libraries(downloads / d["file"])]
    for rel, data in lumen_files(source, light):
        yield Item(rel, data, 0o755 if data[:2] == b"#!" else 0o644)
    yield Item("lumen", (HERE / "lumen").read_bytes().replace(b"\r\n", b"\n"), 0o755)
    yield Item("tools/linux/apparmor-lumen", apparmor(), 0o644)
    for cmd in [] if light else sorted((REPO / "shortcuts").glob("*.cmd")):
        yield Item(f"shortcuts/{cmd.stem}", tool_starter(cmd.stem), 0o755)
    yield from (i for i in python_files(downloads / part["python"]["file"]) if not (light and LIGHT_NOT_PYTHON.search(i.path)))
    start = (HERE / "portable_start.py").read_bytes().replace(b"\r\n", b"\n")
    yield Item(f"{SITE}/_lumen_portable.py", start)
    yield Item(f"{SITE}/_lumen_portable.pth", b"import _lumen_portable\n")
    yield Item(f"{SITE}/lumen.pth", b"../../../../daemon\n")
    for w in part["wheels"]:
        plain = w["name"].lower().replace("_", "-")
        if plain in (LIGHT_NOT_WHEEL if light else NOT_WHEEL):
            continue
        if light and plain == "pyside6-essentials":
            files, small = light_qt(list(wheel_files(downloads / w["file"])), small)
            for item in files:
                if item.path == f"{SITE}/PySide6/__init__.py":
                    item.data += b"\n\n" + PRELOAD.replace(b"@NAMES@", json.dumps([soname for soname, _ in small]).encode())
                yield item
            continue
        if w["name"].lower().startswith("imageio"):  # only its ffmpeg
            with zipfile.ZipFile(downloads / w["file"]) as z:
                exe = next(n for n in z.namelist() if re.search(r"/binaries/ffmpeg-linux", n))
                licensed(exe)
                yield Item("tools/codecut/tools/ffmpeg", z.read(exe), 0o755)
            continue
        for item in wheel_files(downloads / w["file"]):
            if item.path == f"{SITE}/PySide6/__init__.py":
                item.data += b"\n\n" + PRELOAD.replace(b"@NAMES@", json.dumps([soname for soname, _ in small]).encode())
            yield item
    for soname, content in small:
        # The two halves of the keyboard library share their insides, so they come together or not at all. Ubuntu has only the
        # first one. The .deb asks the system for the second, which then fits the system's first; the folder brings both.
        yield Item(f"{SITE}/PySide6/Qt/lib/{soname}", content, only="tar" if soname.startswith(("libxkbcommon", "libxcb-xkb")) else "")


def apparmor() -> bytes:
    """The rule for /opt/lumen, in the same words as the one Lumen writes for a folder (desktop/linuxdesk.py)."""
    sys.path.insert(0, str(REPO / "daemon"))
    from codedoctor.desktop import linuxdesk

    return linuxdesk.rule_text("lumen", PurePosixPath("/opt/lumen/python")).encode("utf-8")


# --- what it asks of the system --------------------------------------------------------------------------------------------

def elf(data: bytes) -> dict:
    """{"soname", "needed", "glibc"} of a 64-bit little-endian ELF file, read from its dynamic section."""
    if data[:6] != b"\x7fELF\x02\x01":
        return {"soname": "", "needed": [], "glibc": (0, 0)}
    phoff, phsize, phnum = struct.unpack_from("<Q", data, 32)[0], *struct.unpack_from("<HH", data, 54)
    loads, dynamic = [], None
    for i in range(phnum):
        kind, _flags, offset, vaddr, _p, filesz, _m, _a = struct.unpack_from("<IIQQQQQQ", data, phoff + i * phsize)
        if kind == 1:
            loads.append((vaddr, offset, filesz))
        elif kind == 2:
            dynamic = (offset, filesz)
    if dynamic is None:
        return {"soname": "", "needed": [], "glibc": (0, 0)}

    def where(address: int) -> int:
        return next(off + address - v for v, off, size in loads if v <= address < v + size)
    tags: list[tuple[int, int]] = []
    for at in range(dynamic[0], dynamic[0] + dynamic[1], 16):
        tag, value = struct.unpack_from("<qQ", data, at)
        if tag == 0:
            break
        tags.append((tag, value))
    strings = where(dict(tags)[5])

    def text(offset: int) -> str:
        return data[strings + offset:data.index(b"\0", strings + offset)].decode()
    size = dict(tags).get(10, 0)
    glibc = max((tuple(map(int, v.split(b"."))) for v in re.findall(rb"GLIBC_(\d+\.\d+)(?=\0|\.\d*\0)", data[strings:strings + size])), default=(0, 0))
    return {"soname": next((text(v) for t, v in tags if t == 14), ""), "needed": [text(v) for t, v in tags if t == 1], "glibc": glibc}


def needs(wanted: dict[str, set], have: set[str]) -> tuple[list[str], list[str]]:
    """(Debian packages, sonames nobody has) for the sonames asked for."""
    packages, lost = set(), []
    for soname, who in sorted(wanted.items()):
        if soname in have or "/" in soname or NEVER_LOADED.match(soname):
            continue
        if soname not in SYSTEM:
            lost.append(f"{soname} (asked for by {', '.join(sorted(who)[:3])})")
        elif SYSTEM[soname]:
            packages.add(SYSTEM[soname])
    return sorted(packages), lost


# --- the two packages --------------------------------------------------------------------------------------------------------

class Tar:
    """A tar with everything owned by root and one date, so the same inputs give the same file."""

    def __init__(self, path_or_file, top: str, when: int, fast: bool):
        self.raw = open(path_or_file, "wb") if isinstance(path_or_file, Path) else path_or_file
        self.gz = gzip.GzipFile(filename="", mode="wb", fileobj=self.raw, compresslevel=1 if fast else 9, mtime=when)
        self.tar = tarfile.open(fileobj=self.gz, mode="w", format=tarfile.GNU_FORMAT)
        self.top, self.when, self.folders = top, when, set()

    def _info(self, path: str) -> tarfile.TarInfo:
        info = tarfile.TarInfo(path)
        info.mtime, info.uname, info.gname = self.when, "root", "root"
        return info

    def folder(self, path: str) -> None:
        if path in ("", ".", "./") or path in self.folders:
            return
        self.folder(posixpath.dirname(path))
        self.folders.add(path)
        info = self._info(path)
        info.type, info.mode = tarfile.DIRTYPE, 0o755
        self.tar.addfile(info)

    def add(self, item: Item) -> None:
        path = f"{self.top}/{item.path}" if self.top else item.path
        self.folder(posixpath.dirname(path))
        info = self._info(path)
        info.mode = item.mode
        if item.link:
            info.type, info.linkname = tarfile.SYMTYPE, item.link
            self.tar.addfile(info)
        else:
            info.size = len(item.data)
            self.tar.addfile(info, io.BytesIO(item.data))

    def close(self) -> None:
        self.tar.close()
        self.gz.close()
        if not isinstance(self.raw, io.BytesIO):
            self.raw.close()


def control(version: str, arch: str, kilobytes: int, depends: list[str], glibc: tuple) -> bytes:
    lines = [("Package", "lumen"), ("Version", version), ("Section", "devel"), ("Priority", "optional"), ("Architecture", DEB_ARCH[arch]),
             ("Installed-Size", str(kilobytes)), ("Maintainer", MAINTAINER),
             ("Depends", ", ".join([f"libc6 (>= {glibc[0]}.{glibc[1]})", *depends])),
             ("Recommends", "fonts-noto-cjk, gnome-keyring | kwalletmanager | keepassxc, pkexec | policykit-1, xdg-utils, git, espeak-ng"),
             ("Suggests", "blender, nodejs"), ("Homepage", "https://github.com/chenyuzhou1218-star/Lumen"),
             ("Description", "a team of AI members that works on your projects\n"
              " Lumen is a desktop window in which a team of AI members reads, writes, tests\n"
              " and explains code, makes pages, slides, films, sound and 3D scenes, and keeps\n"
              " its work on this computer. It uses the AI services you choose: API keys, local\n"
              " models, or your own Claude Code and Codex.")]
    return "".join(f"{k}: {v}\n" for k, v in lines).encode("utf-8")


def ar(path: Path, members: list[tuple[str, bytes | Path]], when: int) -> None:
    with open(path, "wb") as f:
        f.write(b"!<arch>\n")
        for name, content in members:
            size = content.stat().st_size if isinstance(content, Path) else len(content)
            f.write(f"{name:<16}{when:<12}{0:<6}{0:<6}{100644:<8}{size:<10}`\n".encode())
            if isinstance(content, Path):
                with open(content, "rb") as src:
                    while block := src.read(1 << 20):
                        f.write(block)
            else:
                f.write(content)
            if size % 2:
                f.write(b"\n")


def icons() -> dict[int, bytes]:
    from PIL import Image

    big = Image.open(REPO / "daemon" / "codedoctor" / "desktop" / "assets" / "lumen.png").convert("RGBA")
    out = {}
    for size in (16, 24, 32, 48, 64, 128, 256):
        buf = io.BytesIO()
        big.resize((size, size), Image.LANCZOS).save(buf, "PNG", optimize=True)
        out[size] = buf.getvalue()
    return out


def version_of(source: Path | None) -> str:
    text = ((source or REPO) / "daemon" / "codedoctor" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r"__version__\s*=\s*['\"]([^'\"]+)", text).group(1)


def compiled(item: Item, when: int) -> Item | None:
    """What Python would write in __pycache__ at the first start, ready: on a TV box that start took 22 seconds, the next 8.
    It is the same on every computer, for one version of Python (3.12, as the package's own)."""
    if not item.path.endswith(".py") or not item.path.startswith(("daemon/", "python/lib/python3.12/")) or item.link:
        return None
    if importlib.util.MAGIC_NUMBER != b"\xcb\r\r\n":
        raise SystemExit(f"Run this with Python 3.12, the version inside the package (this is {sys.version.split()[0]}).")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            code = compile(item.data, item.path, "exec", dont_inherit=True)
    except (SyntaxError, ValueError):  # a file for another version of Python, or a pattern of one: never imported
        return None
    data = importlib._bootstrap_external._code_to_timestamp_pyc(code, when, len(item.data))
    folder, _, name = item.path.rpartition("/")
    return Item(f"{folder}/__pycache__/{name[:-3]}.cpython-312.pyc", bytes(data))


def with_compiled(found, when: int):
    for item in found:
        yield item
        ready = compiled(item, when)
        if ready is not None:
            yield ready


def build(arch: str, a) -> None:
    started, when = time.time(), int(a.when or time.time())
    version = version_of(a.source)
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    tgz = out / f"Lumen-{'light-' if a.light else ''}linux-{FILE_ARCH[arch]}.tar.gz"
    data = out / f".data-{arch}.tar.gz"
    top = "Lumen-light" if a.light else "Lumen"  # unpacked side by side, neither writes over the other
    tar = Tar(tgz.with_suffix(".part"), top, when, a.fast) if a.only != "deb" else None
    deb = Tar(data, "./opt/lumen", when, a.fast) if a.only != "tar" else None
    wanted: dict[str, set] = {}
    have, seen, size, glibc, sums = set(), set(), 0, (2, 17), []
    same: dict[tuple, str] = {}  # a wheel cannot hold links, so it has some libraries three times (libavcodec.so, .so.62, .so.62.1.100)
    found = items(arch, a.downloads, a.source, a.light)
    for item in found if a.fast else with_compiled(found, when):
        if item.path in seen:  # the program folder's own file wins over a library's of the same name
            continue
        seen.add(item.path)
        if deb and item.only == "tar":
            if tar:
                tar.add(item)
            continue
        if item.data[:4] == b"\x7fELF" and "/plugins/" not in item.path or item.path.endswith(("libqxcb.so", "libqoffscreen.so")):
            e = elf(item.data)
            have |= {e["soname"], posixpath.basename(item.path)}
            for soname in e["needed"]:
                wanted.setdefault(soname, set()).add(posixpath.basename(item.path))
            glibc = max(glibc, e["glibc"])
        if ".so" in item.path and len(item.data) > 65536:
            key = (posixpath.dirname(item.path), hashlib.sha256(item.data).digest())
            first = same.setdefault(key, posixpath.basename(item.path))
            if first != posixpath.basename(item.path):
                item = Item(item.path, link=first, mode=0o777)
        size += len(item.data)
        if tar:
            tar.add(item)
        if deb:
            deb.add(item)
            if not item.link:
                sums.append(f"{hashlib.md5(item.data).hexdigest()}  opt/lumen/{item.path}\n")
    if not a.light:
        whole(seen)
    depends, lost = needs(wanted, have)
    if lost:
        say(f"{arch}: nobody has these: " + "; ".join(lost))
        if not a.fast:
            raise SystemExit(1)
    entry = (HERE / "lumen.desktop").read_text(encoding="utf-8")
    if tar:
        tar.close()
        tgz.with_suffix(".part").replace(tgz)
        say(f"{arch}: {tgz.name}  {tgz.stat().st_size / 1e6:.0f} MB ({len(seen)} files, {size / 1e6:.0f} MB unpacked)")
    if deb:
        deb.top = "."
        more = [Item("usr/share/applications/lumen.desktop", entry.replace("@EXEC@", "/opt/lumen/lumen").replace("@ICON@", "lumen").encode("utf-8")),
                Item("usr/bin/lumen", link="/opt/lumen/lumen", mode=0o777),
                Item("usr/share/doc/lumen/copyright", (REPO / "LICENSE").read_bytes().replace(b"\r\n", b"\n")),
                *(Item(f"usr/share/icons/hicolor/{n}x{n}/apps/lumen.png", png) for n, png in icons().items())]
        for item in more:
            deb.add(item)
            if not item.link:
                sums.append(f"{hashlib.md5(item.data).hexdigest()}  {item.path}\n")
        deb.close()
        head = io.BytesIO()
        c = Tar(head, ".", when, False)
        c.add(Item("control", control(version, arch, size // 1024, depends, glibc)))
        c.add(Item("md5sums", "".join(sums).encode("utf-8")))
        for name in ("postinst", "prerm", "postrm"):
            c.add(Item(name, (HERE / name).read_bytes().replace(b"\r\n", b"\n"), 0o755))
        c.close()
        final = out / f"Lumen-linux-{FILE_ARCH[arch]}.deb"
        ar(final, [("debian-binary", b"2.0\n"), ("control.tar.gz", head.getvalue()), ("data.tar.gz", data)], when)
        data.unlink()
        say(f"{arch}: {final.name}  {final.stat().st_size / 1e6:.0f} MB, asks for {len(depends)} packages, glibc {glibc[0]}.{glibc[1]}")
        say("    " + ", ".join(depends))
    say(f"{arch}: {time.time() - started:.0f} s")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--downloads", required=True, type=Path, help="the folder of tools/linux_fetch.py")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--arch", choices=sorted(DEB_ARCH), action="append", help="one of them (both without it)")
    ap.add_argument("--only", choices=("tar", "deb"))
    ap.add_argument("--light", action="store_true", help="the light Lumen, a .tar.gz: without Chromium and the big tools")
    ap.add_argument("--source", type=Path, help="a folder with Lumen's files, in place of this repository's committed ones")
    ap.add_argument("--when", type=int, help="the files' date (seconds), for the same package from the same files")
    ap.add_argument("--fast", action="store_true", help="for trying: barely packed, nothing compiled ahead")
    a = ap.parse_args()
    if a.light:
        a.only = "tar"
    for arch in a.arch or sorted(DEB_ARCH, reverse=True):
        build(arch, a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
