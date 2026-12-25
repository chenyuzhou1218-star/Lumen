"""Build Lumen for the Mac, on a Mac with Apple's command line developer tools (xcode-select --install):

    python tools/linux_fetch.py ~/Lumen/downloads arm64          the exact files of tools/mac_lock.json, each checked
    python tools/make_mac.py --downloads ~/Lumen/downloads --out ~/Lumen/build
                             [--committed] [--only app|dmg] [--fast]

  Lumen.app            the program: signed as a whole, with everything it needs inside (Apple chips, macOS 14 and newer)
  Lumen-mac-arm64.dmg  what people download: a window in which they drag Lumen into Applications (tools/mac/dmg)

What goes in:
  Contents/MacOS/Lumen          tools/mac/launcher.c, compiled here: Lumen's Python in a program of the Mac's own kind
  Contents/Helpers              Lumen Tool.app, the same for the tools beside the chat: no icon of their own in the Dock
  Contents/Frameworks           Python itself (python-build-standalone's libpython)
  Contents/Resources            this repository's files and the tools', without tests and sources of pages
  Contents/Resources/python     Python's library; Lumen's and the tools' libraries, their wheels unpacked, for this one kind
                                of processor, without what only Qt developers need

It is signed without a certificate ("ad hoc"): the Mac lets it run, and asks once after the download (System Settings,
Privacy & Security, Open Anyway). Nothing may be written into it afterwards; the last check here is codesign's own.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import plistlib
import posixpath
import re
import shutil
import struct
import subprocess
import sys
import time
import warnings
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from tools import make_linux  # noqa: E402  (what both packages do the same way)
from tools.make_linux import Item, python_files, say  # noqa: E402

HERE = REPO / "tools" / "mac"
LOCK = REPO / "tools" / "mac_lock.json"
SITE = "python/lib/python3.12/site-packages"
ID = "ca.lumenai.lumen"
MIN_MACOS = "14.0"  # what Qt 6.12's web pages ask for
CPU_ARM64, CPU_X86_64 = 0x0100000C, 0x01000007

# not part of the program: Windows' and Linux' own, tests, and the sources of pages that are here ready built (all but their words in other languages,
# ui/kit/en.json ..., which a window reads while it runs)
NOT_LUMEN = re.compile(r"\.(cmd|ps1|exe|lnk|bat|ico)$|(^|/)(__pycache__|node_modules|tests|\.git|\.github)(/|$)|\.pyc$|(^|/)\.gitignore$|"
                       r"^(site|web|docs|bench|samples|examples|shortcuts)/|^tools/(linux|mac|webkit|protocol)(/|$)|^tools/[^/]+$|^tools/code\w+/(ui/(?!kit/\w\w\.json$)|state/)|"
                       r"^tools/codecut/tools/|^tools/codecut/demo/(?!(animation\.html|music\.mp3|video\.mp4|project\.json)$)|^tools/codedoctor")
NOT_PYTHON = re.compile(make_linux.NOT_PYTHON.pattern + r"|^python/(bin|include)/|^python/lib/(pkgconfig|libpython|libtcl|libtk)|\.a$|"
                        r"^python/lib/python3\.12/(ensurepip|pydoc_data|site-packages/pip)")
NOT_QT_MODULE = re.compile(r"^Qt(3D\w*|Charts|DataVisualization|Graphs\w*|Quick3D|Designer|Bluetooth|Nfc|Sensors|SerialBus|SerialPort|RemoteObjects|Scxml|"
                           r"StateMachine|SpatialAudio|TextToSpeech|WebView|HttpServer|Location|Help|Test|Sql|QuickTest|UiTools|CanvasPainter|TaskTree|"
                           r"LabsStyleKit|QmlFeatures|QuickControls2|NetworkAuth|Asyncio|DBus)\.")
NOT_QT = re.compile(r"^PySide6/(include|typesystems|glue|metatypes|examples|doc|scripts|QtAsyncio|support/deploy_lib|Assistant\.app|Designer\.app|Linguist\.app)/|\.pyi$|"
                    r"^PySide6/Qt/(metatypes|qml|modules|libexec)/|^PySide6/(balsam|balsamui|lrelease|lupdate|qmlformat|qmllint|qmlls|qsb|svgtoqml|rcc|uic)$|"
                    r"^PySide6/Qt/plugins/(designer|qmltooling|qmllint|qmlls|assetimporters|sceneparsers|canbus|geometryloaders|geoservices|renderers|renderplugins|"
                    r"sqldrivers|scxmldatamodel|sensors|texttospeech|webview|position|vectorimageformats|platforminputcontexts|generic)/|^shiboken6_generator|\.prl$|/Headers/|"
                    r"^PySide6/Qt/translations/(?!qtbase_|qtwebengine_locales)|\.dSYM/|v8_context_snapshot\.x86_64\.bin$")
NOT_WHEEL = {"playwright", "pyee", "greenlet"}  # with a Node of its own, 160 MB: Lumen's tools draw their pages with the engine inside Qt
LANGUAGES = {"en-US", "en-GB", "zh-CN", "zh-TW", "fr", "es", "es-419", "de", "it", "pt-BR", "pt-PT", "ja", "ko", "ru"}  # Chromium's own few texts


# --- the files -----------------------------------------------------------------------------------------------------------

def git(*args: str, cwd: Path = REPO) -> str:
    return subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout


def repositories() -> list[tuple[str, Path]]:
    """This one, and the tools', each with a history of its own (none of them has one in the public copy: all in this one)."""
    return [("", REPO), *((f"tools/{p.parent.name}/", p.parent) for p in sorted((REPO / "tools").glob("code*/.git")))]


def lumen_files(committed: bool):
    for top, folder in repositories():
        names = git("ls-files", "-z", cwd=folder).split("\0") if committed else git("ls-files", "-z", "-co", "--exclude-standard", cwd=folder).split("\0")
        if committed and (changed := git("status", "--porcelain", "-uno", cwd=folder).strip()):
            raise SystemExit(f"{folder} has changes that are not committed:\n{changed}")
        for name in sorted({n for n in names if n}):
            rel, path = top + name, folder / name
            if path.is_file() and not NOT_LUMEN.search(rel) and not (not top and rel.startswith("tools/code")):
                yield rel, path.read_bytes()


def thin(data: bytes) -> bytes:
    """One processor's part of a file that has several (its signature is its own and stays right)."""
    if data[:4] != b"\xca\xfe\xba\xbe" or len(data) < 4096:  # java's classes begin the same way
        return data
    count = struct.unpack_from(">I", data, 4)[0]
    if count > 8:
        return data
    for i in range(count):
        cpu, _sub, offset, size, _align = struct.unpack_from(">IIIII", data, 8 + 20 * i)
        if cpu == CPU_ARM64:
            return data[offset:offset + size]
    raise SystemExit("a library without a part for Apple's chips")


def mach_o(data: bytes) -> bool:
    return data[:4] == b"\xcf\xfa\xed\xfe"


def loads(data: bytes) -> list[str]:
    """What a program or library asks for by name (LC_LOAD_DYLIB and its kin)."""
    out, at = [], 32
    for _ in range(struct.unpack_from("<I", data, 16)[0]):
        cmd, size = struct.unpack_from("<II", data, at)
        if cmd in (0xC, 0x80000018, 0x8000001F, 0x80000023):
            start = at + struct.unpack_from("<I", data, at + 8)[0]
            out.append(data[start:data.index(b"\0", start)].decode())
        at += size
    return out


def wheel_files(path: Path):
    import zipfile

    with zipfile.ZipFile(path) as z:
        for m in z.infolist():
            name = m.filename
            part = re.match(r"^[^/]+\.data/(purelib|platlib|scripts|data|headers)/(.+)$", name)
            if part:
                if part.group(1) not in ("purelib", "platlib"):
                    continue
                name = part.group(2)
            if m.is_dir() or NOT_QT.search(name) or (name.startswith("PySide6/") and NOT_QT_MODULE.match(name[8:])):
                continue
            locale = re.search(r"/qtwebengine_locales/([\w-]+)\.pak$", name)
            if locale and locale.group(1) not in LANGUAGES:
                continue
            mode = (m.external_attr >> 16) & 0o777
            data = thin(z.read(m))
            yield Item(f"{SITE}/{name}", data, 0o755 if mode & 0o100 or mach_o(data) else 0o644)


def items(downloads: Path, committed: bool):
    """Every file of Contents/Resources."""
    part = json.loads(LOCK.read_text(encoding="utf-8"))["arm64"]
    for rel, data in lumen_files(committed):
        yield Item(rel, data, 0o755 if data[:2] == b"#!" else 0o644)
    yield Item("LICENSE", (REPO / "LICENSE").read_bytes())
    for item in python_files(downloads / part["python"]["file"]):
        if not NOT_PYTHON.search(item.path):
            item.data = thin(item.data)
            yield item
    yield Item(f"{SITE}/lumen.pth", b"../../../../daemon\n")
    for w in part["wheels"]:
        path = downloads / w["file"]
        if w["name"].lower() in NOT_WHEEL:
            continue
        if w["name"].lower().startswith("imageio"):  # only its ffmpeg, for CodeCut
            if path.is_file():
                import zipfile

                with zipfile.ZipFile(path) as z:
                    exe = next(n for n in z.namelist() if "/binaries/ffmpeg-" in n)
                    yield Item("tools/codecut/tools/ffmpeg", thin(z.read(exe)), 0o755)
                    for name in ("COPYING.GPLv3.txt", "NOTICE.md", "IMAGEIO_FFMPEG_LICENSE.txt"):
                        own = REPO / "tools" / "codecut" / "tools" / name
                        if own.is_file():
                            yield Item(f"tools/codecut/tools/{name}", own.read_bytes())
            else:
                say("  without ffmpeg: it was not fetched (CodeCut and films need it)")
            continue
        yield from wheel_files(path)


def without_unused_qt(found: list[Item]) -> list[Item]:
    """Qt's libraries nobody left here asks for go too: from the modules and plugins, one from the other."""
    lib = f"{SITE}/PySide6/Qt/lib/"
    owner = lambda path: path[len(lib):].split("/", 1)[0]  # noqa: E731  QtCore.framework, libavcodec.63.dylib
    parts: dict[str, list[Item]] = {}
    for i in found:
        if i.path.startswith(lib):
            parts.setdefault(owner(i.path), []).append(i)
    asked = [i.data for i in found if not i.path.startswith(lib) and mach_o(i.data)]
    used: set[str] = set()
    while asked:
        for name in loads(asked.pop()):
            hit = re.search(r"(Qt\w+\.framework)/|/(lib(?:av|sw|ffmpegmediaplugin)[\w.-]+\.dylib)$", name)
            key = hit and (hit.group(1) or hit.group(2))
            if key in parts and key not in used:
                used.add(key)
                asked += [i.data for i in parts[key] if mach_o(i.data)]
    return [i for i in found if not i.path.startswith(lib) or owner(i.path) in used]


def linked(found: list[Item]) -> list[Item]:
    """A wheel cannot hold links, so it has some files twice: a framework's folders (Resources, Helpers) at its top and in
    Versions/A, and libavcodec.63.dylib beside libavcodec.63.1.101.dylib. Here they are links again, as Qt made them. Where the
    two copies differ the one at the top counts: Qt starts QtWebEngineProcess from there, and only that one is signed as an app."""
    lib = f"{SITE}/PySide6/Qt/lib/"
    out: dict[str, Item] = {}
    links: dict[str, str] = {}
    for i in found:
        top = re.match(r"^(.*/Qt\w+\.framework)/(?!Versions/)([^/]+)/(.+)$", i.path) if i.path.startswith(lib) else None
        if top:
            i.path = f"{top.group(1)}/Versions/A/{top.group(2)}/{top.group(3)}"
            links[f"{top.group(1)}/{top.group(2)}"] = f"Versions/Current/{top.group(2)}"
            links[f"{top.group(1)}/Versions/Current"] = "A"
        elif i.path in out:
            continue
        out[i.path] = i
    same: dict[bytes, str] = {}
    for i in sorted(out.values(), key=lambda i: len(i.path)):
        if i.path.startswith(lib) and i.path.endswith(".dylib"):
            first = same.setdefault(hashlib.sha256(i.data).digest(), posixpath.basename(i.path))
            if first != posixpath.basename(i.path):
                i.link, i.data = first, b""
    return [*out.values(), *(Item(path, link=to) for path, to in links.items())]


def compiled(item: Item) -> Item | None:
    """What Python would write in __pycache__, ready and never looked at again: nothing may be written into the app."""
    if not item.path.endswith(".py") or not item.path.startswith(("daemon/", "tools/", "python/lib/python3.12/")) or item.link:
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            code = compile(item.data, item.path, "exec", dont_inherit=True)
    except (SyntaxError, ValueError):  # a file for another version of Python, or a pattern of one: never imported
        return None
    data = importlib._bootstrap_external._code_to_hash_pyc(code, importlib.util.source_hash(item.data), False)
    folder, _, name = item.path.rpartition("/")
    return Item(f"{folder}/__pycache__/{name[:-3]}.cpython-312.pyc", bytes(data))


# --- the app -------------------------------------------------------------------------------------------------------------

def run(*args, **more) -> str:
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True, **more)
    if done.returncode:
        raise SystemExit(f"{' '.join(map(str, args))[:300]}\n{done.stdout[-3000:]}{done.stderr[-3000:]}")
    return done.stdout + done.stderr


def info(version: str, name: str = "Lumen", ident: str = ID) -> dict:
    return {
        "CFBundleName": name, "CFBundleDisplayName": "Lumen", "CFBundleIdentifier": ident, "CFBundleExecutable": name, "CFBundleIconFile": "Lumen",
        "CFBundlePackageType": "APPL", "CFBundleInfoDictionaryVersion": "6.0", "CFBundleShortVersionString": version, "CFBundleVersion": version,
        "CFBundleDevelopmentRegion": "en", "CFBundleLocalizations": ["en", "zh_CN", "zh_TW", "fr", "es", "de", "it", "pt"], "CFBundleAllowMixedLocalizations": True,
        "LSMinimumSystemVersion": MIN_MACOS, "LSArchitecturePriority": ["arm64"], "LSApplicationCategoryType": "public.app-category.developer-tools",
        "NSHighResolutionCapable": True, "NSSupportsAutomaticGraphicsSwitching": True, "NSRequiresAquaSystemAppearance": True, "NSPrincipalClass": "NSApplication",
        "NSHumanReadableCopyright": "Lumen, free and open source: github.com/chenyuzhou1218-star/Lumen",
        **{key: text for key, (text, _zh) in ASKS.items()},
    }


# what the Mac's own windows say when Lumen first wants something: (English, Chinese)
ASKS = {
    "NSMicrophoneUsageDescription": ("What you say is written into the message box.", "把你说的话写进输入框。"),
    "NSSpeechRecognitionUsageDescription": ("What you say is written into the message box.", "把你说的话写进输入框。"),
    "NSAppleEventsUsageDescription": ("When you ask Lumen to work in another program.", "你让 Lumen 操作别的程序时会用到。"),
    "NSDesktopFolderUsageDescription": ("To read and write the project you open there.", "用来读写你在那里打开的项目。"),
    "NSDocumentsFolderUsageDescription": ("To read and write the project you open there.", "用来读写你在那里打开的项目。"),
    "NSDownloadsFolderUsageDescription": ("To read and write the project you open there.", "用来读写你在那里打开的项目。"),
    "NSRemovableVolumesUsageDescription": ("To read and write the project you open there.", "用来读写你在那里打开的项目。"),
    "NSNetworkVolumesUsageDescription": ("To read and write the project you open there.", "用来读写你在那里打开的项目。"),
}


def icns(path: Path) -> None:
    folder = path.with_suffix(".iconset")
    folder.mkdir(parents=True, exist_ok=True)
    for size in (16, 32, 128, 256, 512):
        for scale in (1, 2):
            run("sips", "-z", size * scale, size * scale, HERE / "icon.png", "--out", folder / f"icon_{size}x{size}{'@2x' if scale == 2 else ''}.png")
    run("iconutil", "-c", "icns", "-o", path, folder)
    shutil.rmtree(folder)


def program(out: Path, frameworks: str, headers: Path, library: Path, *more: str) -> None:
    run("clang", "-arch", "arm64", f"-mmacosx-version-min={MIN_MACOS}", "-O2", "-Wall", *more, "-I", headers / "python3.12", HERE / "launcher.c", library,
        f"-Wl,-rpath,@executable_path/{frameworks}", "-o", out)


def described(contents: Path, about: dict) -> None:
    """The papers of an app: what it is, and what the Mac's questions say in Chinese."""
    (contents / "Info.plist").write_bytes(plistlib.dumps(about))
    (contents / "PkgInfo").write_bytes(b"APPL????")
    zh = contents / "Resources" / "zh_CN.lproj"
    zh.mkdir()
    (zh / "InfoPlist.strings").write_text("".join(f'"{key}" = "{text}";\n' for key, (_en, text) in ASKS.items()), encoding="utf-8")


def written(contents: Path, found) -> tuple[int, int]:
    count = size = 0
    for item in found:
        path = contents / "Resources" / item.path
        path.parent.mkdir(parents=True, exist_ok=True)
        if item.link:
            path.symlink_to(item.link)
            continue
        path.write_bytes(item.data)
        path.chmod(item.mode)
        count, size = count + 1, size + len(item.data)
    return count, size


def make_app(a, app: Path, version: str) -> None:
    contents = app / "Contents"
    if app.exists():
        shutil.rmtree(app)
    for name in ("MacOS", "Frameworks", "Resources"):
        (contents / name).mkdir(parents=True)
    found, seen = [], set()
    for item in items(a.downloads, a.committed):
        if item.path not in seen:
            seen.add(item.path)
            found.append(item)
    before = len(found)
    found = without_unused_qt(found)
    say(f"  {before - len(found)} files of Qt's that nothing here uses stay out")
    found = linked(found)
    if importlib.util.MAGIC_NUMBER != b"\xcb\r\r\n":
        raise SystemExit(f"Run this with Python 3.12, the version inside the app (this is {sys.version.split()[0]}).")
    if not a.fast:
        found += [ready for item in list(found) if (ready := compiled(item)) is not None]
    count, size = written(contents, found)
    say(f"  {count} files, {size / 1e6:.0f} MB")

    # Python's library, under the name the start program asks for it by
    import io
    import tarfile

    part = json.loads(LOCK.read_text(encoding="utf-8"))["arm64"]
    with tarfile.open(a.downloads / part["python"]["file"]) as t:
        library = contents / "Frameworks" / "libpython3.12.dylib"
        library.write_bytes(thin(t.extractfile("python/lib/libpython3.12.dylib").read()))
        library.chmod(0o755)
        headers = a.out / ".headers"
        if not headers.exists():
            for m in t:
                if m.isfile() and m.name.startswith("python/include/"):
                    to = headers / m.name[len("python/include/"):]
                    to.parent.mkdir(parents=True, exist_ok=True)
                    to.write_bytes(t.extractfile(m).read())
    run("install_name_tool", "-id", "@rpath/libpython3.12.dylib", library)
    run("codesign", "--force", "--sign", "-", library)
    program(contents / "MacOS" / "Lumen", "../Frameworks", headers, library)
    tool = contents / "Helpers" / "Lumen Tool.app"
    for name in ("MacOS", "Resources"):
        (tool / "Contents" / name).mkdir(parents=True)
    program(tool / "Contents" / "MacOS" / "Lumen Tool", "../../../../Frameworks", headers, library, "-DLUMEN_TOOL")
    helper = HERE / "lumenmac.m"
    if helper.exists():
        out = contents / "Resources" / "daemon" / "codedoctor" / "mac" / "liblumenmac.dylib"
        out.parent.mkdir(parents=True, exist_ok=True)
        build_helper(out)
    icns(contents / "Resources" / "Lumen.icns")
    shutil.copyfile(contents / "Resources" / "Lumen.icns", tool / "Contents" / "Resources" / "Lumen.icns")
    described(contents, info(version))
    described(tool / "Contents", {**info(version, "Lumen Tool", ID + ".tool"), "LSUIElement": True})
    run("xattr", "-cr", app)
    run("codesign", "--force", "--sign", "-", "--identifier", ID + ".tool", tool)
    run("codesign", "--force", "--sign", "-", "--identifier", ID, app)
    run("codesign", "--verify", "--deep", "--strict", app)


def build_helper(out: Path) -> None:
    """The few things of the Mac that Python cannot reach by itself (tools/mac/lumenmac.m)."""
    run("clang", "-arch", "arm64", f"-mmacosx-version-min={MIN_MACOS}", "-O2", "-Wall", "-fobjc-arc", "-dynamiclib", HERE / "lumenmac.m", "-framework", "Cocoa", "-fvisibility=hidden", "-framework", "ApplicationServices",
        "-framework", "ScreenCaptureKit", "-framework", "UserNotifications", "-framework", "Speech", "-framework", "AVFoundation", "-framework", "Carbon",
        "-install_name", "@rpath/liblumenmac.dylib", "-o", out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--downloads", required=True, type=Path, help="the folder of tools/linux_fetch.py")
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--committed", action="store_true", help="for a release: only committed files, and stop when something is not")
    ap.add_argument("--only", choices=("app", "dmg", "helper"))
    ap.add_argument("--fast", action="store_true", help="for trying: nothing compiled ahead, a DMG that is barely packed")
    a = ap.parse_args()
    a.out = a.out.expanduser().resolve()
    a.downloads = a.downloads.expanduser().resolve()
    a.out.mkdir(parents=True, exist_ok=True)
    version = make_linux.version_of(None)
    app = a.out / "Lumen.app"
    started = time.time()
    if a.only == "helper":
        build_helper(a.out / "liblumenmac.dylib")
        return 0
    if a.only != "dmg":
        make_app(a, app, version)
        total = sum(f.lstat().st_size for f in app.rglob("*") if not f.is_symlink())
        say(f"Lumen.app {version}: {total / 1e6:.0f} MB, {time.time() - started:.0f} s, signed and checked")
    if a.only != "app":
        from tools.mac import make_dmg

        dmg = a.out / "Lumen-mac-arm64.dmg"
        make_dmg.build(app, dmg, fast=a.fast)
        say(f"{dmg.name}: {dmg.stat().st_size / 1e6:.0f} MB, {time.time() - started:.0f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
