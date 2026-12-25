"""The exact files the Mac Lumen is made of: tools/mac_lock.json, read by tools/make_mac.py.

    python tools/mac_lock.py            write the list again (asks PyPI and GitHub; downloads nothing)
    python tools/mac_lock.py --show     what is in it, with sizes

The same work as tools/linux_lock.py (each library's needs read as that computer reads them, each file with its address,
size and SHA256), for:
  arm64    Macs with Apple's own chip. Qt 6.12, the same as on Windows, which wants macOS 14 or later.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import linux_lock as base
from packaging.utils import parse_wheel_filename

LOCK = Path(__file__).resolve().parent / "mac_lock.json"
MACOS = (14, 0)  # the oldest macOS Qt's own files run on
# X11 is the Linux desktop's; everything else is the same list
COMMON = [w for w in base.COMMON if not w.startswith("python-xlib")]
base.WANTED = {"arm64": [*COMMON, *(w for w in base.WANTED["x86_64"] if w.lower().startswith(("pyside6", "shiboken6")))]}


def environment(arch: str) -> dict:
    return {**_environment(arch), "sys_platform": "darwin", "platform_system": "Darwin"}


def fits(filename: str, arch: str) -> int | None:
    """How well a wheel suits this Mac (more is better), None when it does not run there."""
    _, _, _, tags = parse_wheel_filename(filename)
    best = None
    for tag in tags:
        python = re.fullmatch(r"(cp|py)3(\d*)", tag.interpreter)
        if not python:
            continue
        minor = int(python.group(2) or 0)
        exact = tag.interpreter == f"cp3{base.PYTHON[1]}" and tag.abi in (f"cp3{base.PYTHON[1]}", "abi3", "none")
        stable = python.group(1) == "cp" and tag.abi == "abi3" and minor <= base.PYTHON[1]
        pure = python.group(1) == "py" and tag.abi == "none" and minor <= base.PYTHON[1]
        if not (exact or stable or pure):
            continue
        if tag.platform == "any":
            score = 1
        else:
            m = re.fullmatch(r"macosx_(\d+)_(\d+)_(\w+)", tag.platform)
            if not m or m.group(3) not in (arch, "universal2") or (int(m.group(1)), int(m.group(2))) > MACOS:
                continue
            score = 100 + int(m.group(1)) + (50 if m.group(3) == arch else 0)  # one computer's own file is half as big
        best = max(best or 0, score + (1000 if exact else 500 if stable else 0))
    return best


def python(arch: str) -> dict:
    release = base.fetch(f"https://api.github.com/repos/{base.PYTHON_REPO}/releases/latest")
    name = {"arm64": "aarch64"}[arch]
    want = re.compile(rf"cpython-({base.PYTHON[0]}\.{base.PYTHON[1]}\.\d+)\+\d+-{name}-apple-darwin-install_only_stripped\.tar\.gz")
    asset = next(a for a in release["assets"] if want.fullmatch(a["name"]))
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:"):
        raise SystemExit("the Python release gives no SHA256")
    return {"version": want.fullmatch(asset["name"]).group(1), "file": asset["name"], "url": asset["browser_download_url"],
            "size": asset["size"], "sha256": digest[7:]}


_environment = base.environment
base.environment, base.fits, base.python, base.LOCK = environment, fits, python, LOCK
base.debs = lambda arch: []

if __name__ == "__main__":
    sys.exit(base.main())
