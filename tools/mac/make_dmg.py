"""Lumen-mac-arm64.dmg: a window with Lumen on the left, Applications on the right, and the drawn background (dmg/).

Finder draws the two icons and their names itself, at the places written in the volume's .DS_Store. That file is made here
byte by byte: asking Finder to arrange the window would open windows on the screen of whoever builds this, and what Finder
and the system write by themselves holds the paths of the builder's own disk.

dmg/background.html is the drawing; dmg/background@2x.png is a picture of it (a browser, 720 x 460 at twice the size).
"""

from __future__ import annotations

import plistlib
import shutil
import struct
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
VOLUME = "Lumen"
WIDTH, HEIGHT, TITLE_BAR = 720, 460, 28
ICON, TEXT = 128, 13
PLACES = {"Lumen.app": (190, 232), "Applications": (530, 232)}
HIDDEN = (".background", ".VolumeIcon.icns", ".DS_Store", ".fseventsd", ".Trashes")  # for who has hidden files shown: out of sight
MAC_EPOCH = 2082844800  # seconds from 1904 to 1970


def run(*args) -> str:
    done = subprocess.run([str(a) for a in args], capture_output=True, text=True)
    if done.returncode:
        raise SystemExit(f"{' '.join(map(str, args))[:300]}\n{done.stdout[-2000:]}{done.stderr[-2000:]}")
    return done.stdout


# --- .DS_Store ------------------------------------------------------------------------------------------------------------

def alias(root: Path, rel: str) -> bytes:
    """An alias record (version 2) to a file on the volume, with nothing in it but the volume's name and the path on it."""
    file, volume = (root / rel).stat(), root.stat()
    folder = (root / rel).parent
    made = lambda st: int(st.st_birthtime) + MAC_EPOCH  # noqa: E731
    name, parent = Path(rel).name.encode(), folder.name.encode()
    body = struct.pack(">h28pI2shI64pII4s4shhI2s10s", 0, VOLUME.encode(), made(volume), b"H+", 5, folder.stat().st_ino, name, file.st_ino, made(file),
                       b"\0" * 4, b"\0" * 4, -1, -1, 0, b"\0\0", b"\0" * 10)

    def tag(kind: int, value: bytes) -> bytes:
        return struct.pack(">hh", kind, len(value)) + value + (b"\0" if len(value) % 2 else b"")

    wide = lambda s: struct.pack(">H", len(s)) + s.encode("utf-16-be")  # noqa: E731
    body += tag(0, parent) + tag(1, struct.pack(">I", folder.stat().st_ino)) + tag(2, f"{VOLUME}:{rel.replace('/', ':')}".encode())
    body += tag(14, wide(Path(rel).name)) + tag(15, wide(VOLUME))
    body += tag(16, struct.pack(">Q", made(volume) << 16)) + tag(17, struct.pack(">Q", made(file) << 16))
    body += tag(18, f"/{rel}".encode()) + tag(19, f"/Volumes/{VOLUME}".encode()) + struct.pack(">hh", -1, 0)
    return struct.pack(">4shh", b"\0" * 4, len(body) + 8, 2) + body


def ds_store(records: list[tuple[str, bytes, bytes, bytes]]) -> bytes:
    """(file name, code, type, value) -> the file: a tree of one leaf, in the space its "buddy allocator" keeps."""
    leaf = b""
    for name, code, kind, value in sorted(records, key=lambda r: (r[0].lower(), r[1])):
        leaf += struct.pack(">I", len(name)) + name.encode("utf-16-be") + code + kind + (struct.pack(">I", len(value)) + value if kind == b"blob" else value)
    leaf = struct.pack(">II", 0, len(records)) + leaf
    if len(leaf) > 4096:
        raise SystemExit("the window's file is too long for one page")
    tree = struct.pack(">IIIII", 2, 0, len(records), 1, 4096)
    # where the three blocks are: this list at 2048 (2^11 long), the tree's head at 32 (2^5), its leaf at 4096 (2^12)
    blocks = [2048 | 11, 32 | 5, 4096 | 12]
    head = struct.pack(">II", len(blocks), 0) + struct.pack(">256I", *blocks, *[0] * (256 - len(blocks))) + struct.pack(">IB4sI", 1, 4, b"DSDB", 1)
    for power in range(32):  # what is free: one piece of each size from 2^6 on, except the two sizes in use
        head += struct.pack(">II", 1, 1 << power) if 6 <= power <= 30 and power not in (11, 12) else struct.pack(">I", 0)
    space = bytearray(8192)
    space[0:32] = struct.pack(">4sIII", b"Bud1", 2048, 2048, 2048) + bytes.fromhex("0000100c000000870000200b00000000")
    space[32:32 + len(tree)] = tree
    space[2048:2048 + len(head)] = head
    space[4096:4096 + len(leaf)] = leaf
    return b"\0\0\0\1" + bytes(space)


def window(root: Path) -> bytes:
    look = {"viewOptionsVersion": 1, "backgroundType": 2, "backgroundImageAlias": alias(root, ".background/background.tiff"),
            "backgroundColorRed": 1.0, "backgroundColorGreen": 1.0, "backgroundColorBlue": 1.0, "gridOffsetX": 0.0, "gridOffsetY": 0.0, "gridSpacing": 100.0,
            "arrangeBy": "none", "showIconPreview": True, "showItemInfo": False, "labelOnBottom": True, "textSize": float(TEXT), "iconSize": float(ICON),
            "scrollPositionX": 0.0, "scrollPositionY": 0.0}
    frame = {"WindowBounds": f"{{{{240, 180}}, {{{WIDTH}, {HEIGHT + TITLE_BAR}}}}}", "ShowStatusBar": False, "ShowToolbar": False, "ShowTabView": False,
             "ShowPathbar": False, "ShowSidebar": False, "ContainerShowSidebar": False, "PreviewPaneVisibility": False, "SidebarWidth": 0}
    plist = lambda d: plistlib.dumps(d, fmt=plistlib.FMT_BINARY)  # noqa: E731
    at = lambda x, y: struct.pack(">IIII", x, y, 0xFFFFFFFF, 0xFFFF0000)  # noqa: E731
    return ds_store([(".", b"bwsp", b"blob", plist(frame)), (".", b"icvl", b"type", b"icnv"), (".", b"icvp", b"blob", plist(look)),
                     (".", b"vSrn", b"long", struct.pack(">I", 1)), *((name, b"Iloc", b"blob", at(*place)) for name, place in PLACES.items()),
                     *((name, b"Iloc", b"blob", at(190 + 170 * i, HEIGHT + 900)) for i, name in enumerate(HIDDEN))])


# --- the image ------------------------------------------------------------------------------------------------------------

def background(to: Path) -> None:
    """The drawing for ordinary and for sharp screens, in one file."""
    to.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        big, small = Path(tmp) / "b@2x.png", Path(tmp) / "b.png"
        shutil.copyfile(HERE / "dmg" / "background@2x.png", big)
        run("sips", "-z", HEIGHT, WIDTH, big, "--out", small)
        run("sips", "-s", "dpiWidth", 144, "-s", "dpiHeight", 144, big)
        run("sips", "-s", "dpiWidth", 72, "-s", "dpiHeight", 72, small)
        run("tiffutil", "-cathidpicheck", small, big, "-out", to)


def build(app: Path, dmg: Path, fast: bool = False) -> None:
    megabytes = sum(f.lstat().st_size for f in app.rglob("*") if not f.is_symlink()) // 1_000_000
    with tempfile.TemporaryDirectory(prefix="lumen-dmg-") as tmp:
        image, root = Path(tmp) / "rw.dmg", Path(tmp) / "volume"
        root.mkdir()
        run("hdiutil", "create", "-size", f"{int(megabytes * 1.15) + 60}m", "-fs", "HFS+", "-volname", VOLUME, "-layout", "SPUD", image)
        run("hdiutil", "attach", image, "-nobrowse", "-noautoopen", "-noverify", "-mountpoint", root)
        try:
            run("ditto", app, root / app.name)
            (root / "Applications").symlink_to("/Applications")
            background(root / ".background" / "background.tiff")
            shutil.copyfile(app / "Contents" / "Resources" / "Lumen.icns", root / ".VolumeIcon.icns")
            run("xattr", "-wx", "com.apple.FinderInfo", "0000000000000000040000000000000000000000000000000000000000000000", root)  # it has an icon of its own
            (root / ".DS_Store").write_bytes(window(root))
            shutil.rmtree(root / ".fseventsd", ignore_errors=True)
            run("codesign", "--verify", "--deep", "--strict", root / app.name)
            run("sync")
        finally:
            for wait in (0, 1, 2, 4, 8):  # the system may still be looking at the new volume
                time.sleep(wait)
                if subprocess.run(["hdiutil", "detach", str(root)], capture_output=True).returncode == 0:
                    break
            else:
                run("hdiutil", "detach", "-force", root)
        dmg.unlink(missing_ok=True)
        run("hdiutil", "convert", image, "-format", "ULFO" if fast else "ULMO", "-o", dmg)
    run("hdiutil", "verify", dmg)
