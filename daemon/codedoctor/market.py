"""插件市场 (2026-12-13): plugins other people made, from a static index (the lumen-plugins repository's index.json, served
from the user's server), installed into the user's plugin folder as their own plugins are (user_plugins.py).

    index.json   {"format": 1, "permissions": {...}, "plugins": [{"id", "name", "description", "author", "version",
                  "permissions", "checks": {"passed"}, "sample", "files": {"plugin.py": {"path", "sha256", "size"}}}]}

Nothing is installed without the user: fetch() reads the list; stage() downloads one plugin and checks its sha256 against the
index (a file that does not match is refused, in words); the user sees who made it, its version, what it may do, whether it
passed the checks and, if they want, its code; install() then puts the staged file into the plugin folder and records where it
came from (.market/<id>.json beside it). A newer version is offered on the page, never installed by itself. Removing one moves
its file and its record into .removed (user_plugins.remove).
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
from urllib.parse import urljoin, urlparse
import urllib.request

from codedoctor import user_plugins

DEFAULT_URL = "https://lumenagent.duckdns.org/market/"
TIMEOUT = 15
INDEX_BYTES = 2_000_000
PLUGIN_BYTES = 300_000
PICTURE_BYTES = 800_000
PERMISSIONS = ("read-files", "change-files", "network", "programs")
ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,39}")
VERSION_RE = re.compile(r"\d+\.\d+\.\d+")
SHA_RE = re.compile(r"[0-9a-f]{64}")


class MarketError(Exception):
    """Something the user is told in words (the page translates it)."""


def _settings_file() -> Path:
    return user_plugins.home() / "market.json"


def url() -> str:
    """The market's address: LUMEN_MARKET_URL, else the one the user set on the page, else the user's own server."""
    given = os.environ.get("LUMEN_MARKET_URL")
    if given:
        return given if given.endswith("/") else given + "/"
    try:
        saved = json.loads(_settings_file().read_text(encoding="utf-8")).get("url")
    except (OSError, ValueError, AttributeError):
        saved = None
    return saved if isinstance(saved, str) and saved else DEFAULT_URL


def safe_url(address: str) -> bool:
    """HTTPS, or HTTP only on this computer (a copy served for testing)."""
    u = urlparse(address)
    return u.scheme == "https" and bool(u.netloc) or (u.scheme == "http" and u.hostname in ("localhost", "127.0.0.1", "::1"))


def set_url(address: str) -> str:
    address = address.strip()
    if address and not address.endswith("/"):
        address += "/"
    if address and not safe_url(address):
        raise MarketError("市场地址要以 https:// 开头。")
    path = _settings_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"url": address}, ensure_ascii=False), encoding="utf-8")
    return url()


def _get(address: str, limit: int) -> bytes:
    if not safe_url(address):
        raise MarketError("市场地址要以 https:// 开头。")
    req = urllib.request.Request(address, headers={"User-Agent": "Lumen-plugin-market"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 (https, or http on this computer only)
            data = r.read(limit + 1)
    except OSError as e:
        raise MarketError(f"连不上插件市场：{getattr(e, 'reason', None) or e}") from e
    if len(data) > limit:
        raise MarketError("插件市场给的文件太大，没有收。")
    return data


def _entry(p: dict) -> dict | None:
    """One plugin of the index, checked for shape; None when it is not usable (it is left out, never guessed at)."""
    try:
        f = p["files"]["plugin.py"]
        ok = (ID_RE.fullmatch(p["id"]) and VERSION_RE.fullmatch(p["version"]) and SHA_RE.fullmatch(f["sha256"])
              and isinstance(f["path"], str) and ".." not in f["path"] and not f["path"].startswith(("/", "\\")) and "://" not in f["path"]
              and all(x in PERMISSIONS for x in p.get("permissions") or []))
    except (KeyError, TypeError):
        return None
    if not ok:
        return None
    return {"id": p["id"], "name": str(p.get("name") or p["id"])[:80], "description": str(p.get("description") or "")[:400],
            "names": p.get("names") if isinstance(p.get("names"), dict) else {},
            "descriptions": p.get("descriptions") if isinstance(p.get("descriptions"), dict) else {},
            "author": str(p.get("author") or "")[:80], "version": p["version"], "license": str(p.get("license") or "")[:40],
            "permissions": list(p.get("permissions") or []), "passed": bool((p.get("checks") or {}).get("passed")),
            "checked": str((p.get("checks") or {}).get("date") or "")[:10], "actions": [str(a)[:40] for a in (p.get("actions") or [])][:8],
            "sample": p.get("sample") if isinstance(p.get("sample"), list) else [], "path": f["path"], "sha256": f["sha256"],
            "size": int(f.get("size") or 0), "screenshot": (p.get("screenshot") or {}).get("path", "") if isinstance(p.get("screenshot"), dict) else "",
            "screenshot_sha256": (p.get("screenshot") or {}).get("sha256", "") if isinstance(p.get("screenshot"), dict) else ""}


def _picture(base: str, e: dict) -> str:
    """A plugin's screenshot as a data: address (the page is local and loads nothing from the network itself); its sha256 must
    match the index, else it is left out."""
    path, sha = e.pop("screenshot"), e.pop("screenshot_sha256")
    if not path or ".." in path or "://" not in urljoin(base, path) or not SHA_RE.fullmatch(sha or ""):
        return ""
    try:
        data = _get(urljoin(base, path), PICTURE_BYTES)
    except MarketError:
        return ""
    if hashlib.sha256(data).hexdigest() != sha or not data.startswith(b"\x89PNG"):
        return ""
    import base64

    return "data:image/png;base64," + base64.b64encode(data).decode("ascii")


def fetch(address: str | None = None, pictures: bool = True) -> dict:
    """The market's list: {"url", "plugins": [entry + "installed", "update"]}. Raises MarketError in words."""
    base = address or url()
    try:
        index = json.loads(_get(urljoin(base, "index.json"), INDEX_BYTES).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as e:
        raise MarketError("插件市场的列表读不懂（不是 index.json）。") from e
    if not isinstance(index, dict) or index.get("format") != 1 or not isinstance(index.get("plugins"), list):
        raise MarketError("插件市场的列表读不懂（不是 index.json）。")
    mine = installed()
    plugins = []
    for raw in index["plugins"]:
        e = _entry(raw) if isinstance(raw, dict) else None
        if e is None:
            continue
        have = mine.get(e["id"])
        e["installed"] = have["version"] if have else ""
        e["update"] = bool(have) and newer(e["version"], have["version"])
        picture = _picture(base, e) if pictures else ""
        e.pop("screenshot", None), e.pop("screenshot_sha256", None)
        e["screenshot"] = picture
        plugins.append(e)
    return {"url": base, "plugins": plugins}


def newer(a: str, b: str) -> bool:
    def parts(v):
        return tuple(int(x) for x in v.split(".")) if VERSION_RE.fullmatch(v or "") else (0, 0, 0)
    return parts(a) > parts(b)


def _records() -> Path:
    return user_plugins.folder() / ".market"


def _staged() -> Path:
    return user_plugins.folder() / ".market-staged"


def installed() -> dict:
    """id -> the record of a plugin installed from the market whose file is still there."""
    out = {}
    folder = _records()
    if not folder.is_dir():
        return out
    for f in folder.glob("*.json"):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(rec, dict) and (user_plugins.folder() / str(rec.get("file", ""))).is_file():
            out[rec["id"]] = rec
    return out


def record_of(file: str | Path) -> dict | None:
    name = Path(file).name
    return next((r for r in installed().values() if r.get("file") == name), None)


def stage(pid: str, address: str | None = None) -> dict:
    """Download one plugin and check it against the index, before the user decides: {"entry", "code", "replaces"}."""
    listing = fetch(address, pictures=False)
    e = next((p for p in listing["plugins"] if p["id"] == pid), None)
    if e is None:
        raise MarketError("插件市场里没有这个插件了。")
    data = _get(urljoin(listing["url"], e["path"]), PLUGIN_BYTES)
    if hashlib.sha256(data).hexdigest() != e["sha256"]:
        raise MarketError("下载的文件和插件市场记录的 sha256 不一致，没有安装。")
    own = user_plugins.installed_file(pid)
    if own is not None and record_of(own) is None:
        raise MarketError("你自己已经有一个同名（同 id）的插件，没有安装。")
    folder = _staged()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{pid}.py").write_bytes(data)
    (folder / f"{pid}.json").write_text(json.dumps({**e, "source": listing["url"]}, ensure_ascii=False), encoding="utf-8")
    return {"entry": e, "code": data.decode("utf-8", "replace"), "replaces": own is not None}


def install(pid: str) -> Path:
    """The user said yes to what they were shown: the staged file (checked by stage) joins their plugins, with its record."""
    if not ID_RE.fullmatch(pid or ""):
        raise MarketError("没有找到要安装的插件。")
    src, meta = _staged() / f"{pid}.py", _staged() / f"{pid}.json"
    if not src.is_file() or not meta.is_file():
        raise MarketError("没有找到要安装的插件。")
    e = json.loads(meta.read_text(encoding="utf-8"))
    if hashlib.sha256(src.read_bytes()).hexdigest() != e["sha256"]:
        raise MarketError("下载的文件和插件市场记录的 sha256 不一致，没有安装。")
    old = user_plugins.installed_file(pid)
    if old is not None and record_of(old) is None:
        raise MarketError("你自己已经有一个同名（同 id）的插件，没有安装。")
    if old is not None:
        user_plugins.remove(str(old))  # the older version goes into .removed, with its record
    target = user_plugins.ensure() / f"{pid}.py"
    if target.exists():
        user_plugins.remove(str(target))
    shutil.copyfile(src, target)
    _records().mkdir(parents=True, exist_ok=True)
    (_records() / f"{pid}.json").write_text(json.dumps({
        "id": pid, "file": target.name, "version": e["version"], "sha256": e["sha256"], "author": e["author"], "name": e["name"],
        "permissions": e["permissions"], "passed": e["passed"], "source": e["source"],
        "installed": datetime.now().isoformat(timespec="seconds")}, ensure_ascii=False, indent=1), encoding="utf-8")
    src.unlink()
    meta.unlink()
    return target


def forget(pid: str) -> None:
    """取消: what was staged for the user to look at goes."""
    for name in (f"{pid}.py", f"{pid}.json"):
        p = _staged() / name
        if ID_RE.fullmatch(pid or "") and p.is_file():
            p.unlink()
