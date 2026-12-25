"""Where a program of this computer is; on a Mac also: whether it is really there.

A Mac has /usr/bin/git, python3, make, clang and seventy more from the start, but they are only doors to Apple's developer
tools. Without those, opening one shows "git 命令需要使用命令行开发者工具。要现在安装该工具吗？" in the middle of the user's work -
and Lumen looks git up for every folder it opens (found 2026-12-24, on the first Mac). A door without the tools behind it
does not count as the program here.
"""

from __future__ import annotations

import os
import shutil
import sys

MAC = sys.platform == "darwin"


def developer_tools() -> bool:
    """Apple's developer tools are on this Mac (the places xcode-select looks at, in its order; it is never run itself)."""
    spots = (os.environ.get("DEVELOPER_DIR", ""), "/var/db/xcode_select_link", "/Applications/Xcode.app/Contents/Developer",
             "/Library/Developer/CommandLineTools")
    return any(s and os.path.isdir(os.path.join(s, "usr", "bin")) for s in spots)


def door(path: str | None) -> bool:
    """One of those doors, with nothing behind it. They are all one and the same file under many names."""
    if not MAC or not path:
        return False
    try:
        return os.path.samefile(path, "/usr/bin/git") and not developer_tools()
    except OSError:
        return False


def which(name: str) -> str | None:
    """shutil.which, past a door."""
    hit = shutil.which(name)
    if door(hit):
        rest = [p for p in os.environ.get("PATH", "").split(os.pathsep) if p and os.path.realpath(p) != "/usr/bin"]
        hit = shutil.which(name, path=os.pathsep.join(rest))
    return hit


def git() -> str:
    """What to start git by. FileNotFoundError on a Mac that has none, as starting it says on the other systems."""
    if not MAC:
        return "git"
    hit = which("git")
    if hit is None:
        raise FileNotFoundError("git")
    return hit


def python() -> str:
    """A Python for the user's project where `python` itself is not there: the computer's own, else the one Lumen brings."""
    return which("python") or (which("python3") if os.name != "nt" else None) or sys.executable
