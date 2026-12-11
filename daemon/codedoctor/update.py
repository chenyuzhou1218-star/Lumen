"""自动更新 of the portable Lumen (tools/make_portable.py builds it: a folder with its own Python, zipped as
Lumen-windows.zip and attached to each GitHub release of chenyuzhou1218-star/Lumen).

    check()     the latest release (not drafts or pre-releases): its version, the zip's address, size and SHA256
    download()  only after the user said yes; the size is checked, and the SHA256 when the release gives one
    stage()     unpacked beside the program folder as <folder>.new; files the user added to the program folder that the
                new version does not have (downloaded voice models, a tool's state) are copied over
    switch      a small script waits for this Lumen to end, renames <folder> to <folder>.previous and <folder>.new to
                <folder>, and starts it; the shortcut keeps working. 退回: the same the other way round.

The user's data is not in the program folder: projects, chats, settings and memory are in CODEDOCTOR_HOME (by default
~/.codedoctor), which an update never touches. Lumen run from a git checkout is not updated here (git pull does that).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from codedoctor import __version__

REPO = "chenyuzhou1218-star/Lumen"
ASSET = "Lumen-windows.zip"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
SKIP = {"python", ".venv", "__pycache__", ".git", ".pytest_cache", "node_modules"}  # never carried over
CARRY_LIMIT = 4 * 1024 ** 3  # more than this of the user's own files: told, not copied


class UpdateError(Exception):
    pass


def home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


def app_dir() -> Path:
    """The program folder (the one with Lumen.cmd)."""
    return Path(__file__).resolve().parents[2]


def portable(app: Path | None = None) -> bool:
    """The download (its own python\\ inside), not a git checkout."""
    app = app or app_dir()
    return (app / "python" / "pythonw.exe").exists() and not (app / ".git").exists()


def parse_version(text: str) -> tuple:
    nums = re.findall(r"\d+", str(text or ""))
    return tuple(int(n) for n in nums[:4]) or (0,)


def settings() -> dict:
    try:
        out = json.loads((home() / "update.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out = {}
    return {"auto_check": bool(out.get("auto_check", True)), "last_check": float(out.get("last_check") or 0),
            "skipped": str(out.get("skipped") or "")}


def save_settings(**changes) -> dict:
    cur = {**settings(), **changes}
    p = home() / "update.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(cur, ensure_ascii=False), encoding="utf-8")
    return cur


# --- the network: two calls, both replaceable in tests ---------------------------------------------------------------

HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "Lumen-updater"}


def fetch_json(url: str, timeout: float = 20) -> dict:
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 (GitHub's API)
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise UpdateError(f"GitHub HTTP {e.code}") from None
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError(f"连不上 GitHub：{getattr(e, 'reason', e)}") from None


def fetch_text(url: str, timeout: float = 20) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310
            return r.read(4096).decode("utf-8", errors="replace")
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(str(getattr(e, "reason", e))) from None


def open_stream(url: str, timeout: float = 60):
    req = urllib.request.Request(url, headers={"User-Agent": HEADERS["User-Agent"]})
    try:
        return urllib.request.urlopen(req, timeout=timeout)  # noqa: S310
    except (urllib.error.URLError, OSError) as e:
        raise UpdateError(f"下载失败：{getattr(e, 'reason', e)}") from None


# --- check -----------------------------------------------------------------------------------------------------------

def check(fetch=None, text=None, current: str = __version__) -> dict:
    """{"current", "latest", "newer", "url", "size", "sha256", "notes", "page", "published"}; UpdateError when GitHub
    cannot be asked or the release has no Lumen-windows.zip."""
    fetch, text = fetch or fetch_json, text or fetch_text
    rel = fetch(API)
    if rel.get("draft") or rel.get("prerelease"):
        raise UpdateError("最新的发布还不是正式版")
    asset = next((a for a in rel.get("assets") or [] if a.get("name") == ASSET), None)
    latest = str(rel.get("tag_name") or rel.get("name") or "").lstrip("vV")
    out = {"current": current, "latest": latest, "newer": parse_version(latest) > parse_version(current),
           "notes": str(rel.get("body") or "")[:3000], "page": rel.get("html_url") or "", "published": str(rel.get("published_at") or "")[:10],
           "url": "", "size": 0, "sha256": ""}
    if asset is None:
        if out["newer"]:
            raise UpdateError(f"{latest} 的发布里没有 {ASSET}")
        return out
    out.update(url=asset.get("browser_download_url") or "", size=int(asset.get("size") or 0))
    digest = str(asset.get("digest") or "")
    if digest.startswith("sha256:"):
        out["sha256"] = digest[7:].lower()
    else:
        side = next((a for a in rel.get("assets") or [] if a.get("name") in (ASSET + ".sha256", "SHA256SUMS", "SHA256SUMS.txt")), None)
        found = None
        if side is not None:
            try:
                body = text(side.get("browser_download_url") or "")
                found = re.search(r"\b([0-9a-fA-F]{64})\b(?=[^\n]*" + re.escape(ASSET) + r"|\s*$)", body) or re.search(r"\b([0-9a-fA-F]{64})\b", body)
            except UpdateError:
                found = None
        found = found or re.search(r"SHA-?256[^0-9a-fA-F]{0,40}([0-9a-fA-F]{64})", out["notes"], re.I)
        if found:
            out["sha256"] = found.group(1).lower()
    if not out["url"].startswith("https://"):
        raise UpdateError("下载地址不是 https")
    return out


# --- download ----------------------------------------------------------------------------------------------------------

def download(info: dict, folder: Path, stream=None, progress=None, cancel=None) -> Path:
    """The zip into `folder`, checked: its size, and its SHA256 when the release gives one. A bad file is deleted."""
    folder.mkdir(parents=True, exist_ok=True)
    part = folder / f"Lumen-{info['latest']}.zip.part"
    final = part.with_suffix("")
    h, got = hashlib.sha256(), 0
    try:
        with (stream or open_stream)(info["url"]) as r, open(part, "wb") as f:
            while True:
                if cancel is not None and cancel():
                    raise UpdateError("已取消下载")
                block = r.read(1 << 16)
                if not block:
                    break
                f.write(block)
                h.update(block)
                got += len(block)
                if progress is not None:
                    progress(got, info.get("size") or 0)
        if info.get("size") and got != int(info["size"]):
            raise UpdateError(f"文件大小不对：应该是 {info['size']} 字节，下载到 {got} 字节")
        if info.get("sha256") and h.hexdigest() != info["sha256"]:
            raise UpdateError("SHA256 校验没通过：文件和发布里写的不一样，已删除")
        os.replace(part, final)
        return final
    except BaseException:
        part.unlink(missing_ok=True)
        raise


# --- stage: unpacked beside the program folder ---------------------------------------------------------------------------

def _version_of(folder: Path) -> str:
    try:
        text = (folder / "daemon" / "codedoctor" / "__init__.py").read_text(encoding="utf-8")
        m = re.search(r"__version__\s*=\s*['\"]([^'\"]+)", text)
        return m.group(1) if m else ""
    except OSError:
        return ""


def _carry(old: Path, new: Path) -> tuple[list[str], list[str]]:
    """Files the user put in the program folder that the new version lacks: copied into it. (copied, too big to copy)."""
    found, size = [], 0
    for dirpath, dirnames, filenames in os.walk(old):
        dirnames[:] = [d for d in dirnames if d not in SKIP and not (Path(dirpath) == old and d.endswith((".new", ".previous")))]
        for fn in filenames:
            if fn.endswith((".pyc", ".pyo")):
                continue
            p = Path(dirpath) / fn
            rel = p.relative_to(old)
            if not (new / rel).exists():
                try:
                    size += p.stat().st_size
                except OSError:
                    continue
                found.append(rel)
    if size > CARRY_LIMIT:
        return [], sorted({r.parts[0] for r in found})
    for rel in found:
        (new / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(old / rel, new / rel)
    return [r.as_posix() for r in found], []


def stage(zip_path: Path, app: Path | None = None) -> dict:
    """<app>.new with the new version (and the user's own files); {"folder", "version", "carried", "too_big"}."""
    app = app or app_dir()
    work = app.parent / f".{app.name}.unpack"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    try:
        with zipfile.ZipFile(zip_path) as z:
            for m in z.infolist():
                name = m.filename.replace("\\", "/")
                if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in name.split("/"):
                    raise UpdateError(f"压缩包里有不安全的路径：{name}")
            z.extractall(work)
        tops = [p for p in work.iterdir()]
        top = tops[0] if len(tops) == 1 and tops[0].is_dir() else work
        if not (top / "Lumen.cmd").exists() or not (top / "daemon" / "codedoctor" / "__init__.py").exists():
            raise UpdateError("压缩包里不是 Lumen（没有 Lumen.cmd）")
        if not (top / "python" / "pythonw.exe").is_file():
            raise UpdateError("更新压缩包缺少便携版所需的 python/pythonw.exe")
        new = app.parent / f"{app.name}.new"
        shutil.rmtree(new, ignore_errors=True)
        shutil.move(str(top), str(new))
    finally:
        shutil.rmtree(work, ignore_errors=True)
    carried, too_big = _carry(app, new)
    return {"folder": str(new), "version": _version_of(new), "carried": carried, "too_big": too_big}


def staged(app: Path | None = None) -> dict | None:
    app = app or app_dir()
    new = app.parent / f"{app.name}.new"
    return {"folder": str(new), "version": _version_of(new)} if (new / "Lumen.cmd").is_file() and portable(new) else None


def previous(app: Path | None = None) -> dict | None:
    app = app or app_dir()
    prev = app.parent / f"{app.name}.previous"
    return {"folder": str(prev), "version": _version_of(prev)} if (prev / "Lumen.cmd").exists() else None


# --- switch ------------------------------------------------------------------------------------------------------------

def _script(app: Path, pid: int, steps: list[str], name: str) -> Path:
    """A .cmd beside the program folder: waits for `pid` to end, then the steps; on any failure the folders are put back
    as they were and the old Lumen starts again. Written UTF-8 with chcp 65001 (a folder may have Chinese in its name)."""
    log = app.parent / "lumen-update.log"
    lines = ["@echo off", "chcp 65001 >nul", "setlocal", f"set PID={int(pid)}", ":wait",
             'tasklist /FI "PID eq %PID%" /NH 2>nul | find "%PID%" >nul && (ping -n 2 127.0.0.1 >nul & goto wait)',
             *steps, f'start "" /B /D "{app}" cmd /c "{app / "Lumen.cmd"}"', f'del "{app.parent / name}" >nul 2>&1 & exit /b 0']
    path = app.parent / name
    path.write_text("\r\n".join(lines).replace("%LOG%", str(log)) + "\r\n", encoding="utf-8")
    return path


def switch_script(app: Path | None = None, pid: int | None = None) -> Path:
    app = app or app_dir()
    new, prev = app.parent / f"{app.name}.new", app.parent / f"{app.name}.previous"
    if not (new / "Lumen.cmd").exists():
        raise UpdateError("还没有准备好的新版本")
    steps = [f'if exist "{prev}" rmdir /s /q "{prev}"',
             f'move "{app}" "{prev}" >nul || (echo move old failed >> "%LOG%" & goto start)',
             f'move "{new}" "{app}" >nul || (echo move new failed >> "%LOG%" & move "{prev}" "{app}" >nul & goto start)',
             ":start"]
    return _script(app, pid or os.getpid(), steps, "lumen-switch.cmd")


def rollback_script(app: Path | None = None, pid: int | None = None) -> Path:
    app = app or app_dir()
    prev, aside = app.parent / f"{app.name}.previous", app.parent / f"{app.name}.rollback"
    if not (prev / "Lumen.cmd").exists():
        raise UpdateError("没有可以退回的旧版本")
    steps = [f'if exist "{aside}" rmdir /s /q "{aside}"',
             f'move "{app}" "{aside}" >nul || (echo rollback failed >> "%LOG%" & goto start)',
             f'move "{prev}" "{app}" >nul || (echo rollback failed >> "%LOG%" & move "{aside}" "{app}" >nul & goto start)',
             f'move "{aside}" "{prev}" >nul',
             ":start"]
    return _script(app, pid or os.getpid(), steps, "lumen-rollback.cmd")


def run_detached(script: Path) -> None:
    """Start the script so it outlives this Lumen (only the tools Lumen adopts are in its job object, desktop/job.py)."""
    flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    subprocess.Popen(["cmd", "/c", str(script)], cwd=str(script.parent), creationflags=flags, close_fds=True,
                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def due(now: float | None = None) -> bool:
    """The check at start: on, portable, and not asked in the last 20 hours."""
    s = settings()
    return s["auto_check"] and portable() and (now or time.time()) - s["last_check"] > 20 * 3600
