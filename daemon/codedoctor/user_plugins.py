"""自制插件 (2026-12-10): the user's own CodeTools plugins, made by Lumen's team or written by hand.

They are CodeTools plugins in the same format as its own (tools/codetools/kit.py, USER_PLUGINS.md), kept in the user's Lumen data
so that an update of CodeTools never touches them:

    <data>/plugins/*.py                 installed: CodeTools lists them under 我的插件 (codetools.user_folder, the same rule)
    <data>/plugins/.waiting/<id>/       tried on its sample by the team (maker_run action=plugin_try), waiting for the user's 装上
    <data>/plugins/.removed/            removed or replaced ones: moved here, never deleted
    <data>/plugin-drafts/<when>/        where the team writes a plugin (the chat's own folder, not the user's project)

Nothing joins the list without the user's own click on 装上 on the 插件 page: an agent can try a plugin, never install one.
"""

from __future__ import annotations

import base64
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil

PICTURES = 4          # pictures of a try kept to show beside 装上
PICTURE_BYTES = 900_000


def home() -> Path:
    return Path(os.environ.get("CODEDOCTOR_HOME") or Path.home() / ".codedoctor")


def folder() -> Path:
    """The installed plugins: CODETOOLS_USER_PLUGINS, else <data>/plugins (codetools.user_folder says the same)."""
    given = os.environ.get("CODETOOLS_USER_PLUGINS")
    return Path(given) if given else home() / "plugins"


def waiting_folder() -> Path:
    return folder() / ".waiting"


def removed_folder() -> Path:
    return folder() / ".removed"


def drafts() -> Path:
    return home() / "plugin-drafts"


def ensure() -> Path:
    """The folder, with the template and its guide beside it (files starting with _ are not plugins)."""
    from codedoctor import makers

    where = folder()
    where.mkdir(parents=True, exist_ok=True)
    tool = makers.home("codetools")
    if tool is not None:
        for src, name in (("plugin_template.py", "_template.py"), ("USER_PLUGINS.md", "_README.md")):
            if (tool / src).is_file() and not (where / name).is_file():
                shutil.copyfile(tool / src, where / name)
    return where


def new_draft() -> Path:
    """A folder of its own for the team to write one plugin in."""
    base = drafts()
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    path, n = base / stamp, 1
    while path.exists():
        n += 1
        path = base / f"{stamp}-{n}"
    path.mkdir(parents=True)
    return path


def is_draft(path) -> bool:
    try:
        Path(path).resolve().relative_to(drafts().resolve())
        return True
    except (ValueError, OSError):
        return False


def _id_ok(pid: str) -> bool:
    return bool(re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,39}", pid or ""))


def installed_file(pid: str) -> Path | None:
    """The installed file that holds plugin `pid`, if one does."""
    marker = re.compile(r"Plugin\(\s*['\"]" + re.escape(pid) + r"['\"]")
    where = folder()
    if not where.is_dir():
        return None
    for path in sorted(where.glob("*.py")):
        if not path.name.startswith(("_", ".")) and marker.search(path.read_text(encoding="utf-8", errors="replace")):
            return path
    return None


def hold(file: Path, res: dict) -> dict:
    """A plugin file that ran on its sample (codetools try said ok) waits for the user's 装上: the file as it was tried, what came
    out, and up to four pictures. Returns what waits."""
    plugins = res.get("plugins") or []
    if not plugins or not _id_ok(plugins[0].get("id", "")):
        raise ValueError("codetools try named no plugin")
    first = plugins[0]
    box = waiting_folder() / first["id"]
    if box.exists():
        shutil.rmtree(box)
    box.mkdir(parents=True)
    shutil.copyfile(file, box / "plugin.py")
    results, kept = [], 0
    for r in res.get("results") or []:
        pictures = []
        for i, pic in enumerate(r.get("pictures") or []):
            p = Path(pic)
            if kept < PICTURES and p.suffix.lower() == ".png" and p.is_file() and p.stat().st_size <= PICTURE_BYTES:
                name = f"{r.get('action', 'a')}-{i}.png"
                shutil.copyfile(p, box / name)
                pictures.append(name)
                kept += 1
        results.append({"action": r.get("label") or r.get("action"), "lines": list(r.get("lines") or [])[:6], "warnings": list(r.get("warnings") or [])[:4],
                        "table": [row[:6] for row in (r.get("table") or [])[:8]], "files": [Path(f).name for f in r.get("files") or []][:6],
                        "pictures": pictures})
    info = {"id": first["id"], "name": first.get("name", first["id"]), "about": first.get("blurb", ""),
            "actions": [a.get("label") for p in plugins for a in p.get("actions") or []],
            "changes": any(a.get("changes") for p in plugins for a in p.get("actions") or []),
            "replaces": installed_file(first["id"]) is not None, "draft": str(file), "results": results,
            "at": datetime.now().isoformat(timespec="seconds")}
    (box / "result.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    return info


def waiting(pictures: bool = True) -> list[dict]:
    """What waits for 装上, newest first; pictures as data: addresses the page can show."""
    out = []
    base = waiting_folder()
    if not base.is_dir():
        return out
    for box in base.iterdir():
        try:
            info = json.loads((box / "result.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not (box / "plugin.py").is_file():
            continue
        if pictures:
            for r in info.get("results") or []:
                r["pictures"] = ["data:image/png;base64," + base64.b64encode((box / name).read_bytes()).decode()
                                 for name in r.get("pictures") or [] if (box / name).is_file()]
        out.append(info)
    return sorted(out, key=lambda i: i.get("at", ""), reverse=True)


def _put_away(path: Path) -> Path:
    """Moved into .removed with the time in front: never deleted, so it can be taken back."""
    removed_folder().mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime('%Y%m%d-%H%M%S')
    target, n = removed_folder() / f"{stamp}-{path.name}", 1
    while target.exists():  # two in the same second: neither replaces the other
        n += 1
        target = removed_folder() / f"{stamp}-{n}-{path.name}"
    shutil.move(str(path), str(target))
    return target


def install(pid: str) -> Path:
    """The user pressed 装上: the tried file goes into the list (an older one with the same id is put away first)."""
    if not _id_ok(pid):
        raise ValueError(pid)
    box = waiting_folder() / pid
    src = box / "plugin.py"
    if not src.is_file():
        raise FileNotFoundError(src)
    old = installed_file(pid)
    if old is not None:
        _put_away(old)
    target = ensure() / f"{pid}.py"
    if target.exists():  # another file of the same name that holds no plugin of this id
        _put_away(target)
    shutil.copyfile(src, target)
    shutil.rmtree(box)
    return target


def discard(pid: str) -> bool:
    """不要: what waited goes (the team's draft stays in its own folder)."""
    box = waiting_folder() / pid
    if not _id_ok(pid) or not box.is_dir():
        return False
    shutil.rmtree(box)
    return True


def remove(file: str) -> Path:
    """删掉 an installed plugin: its file is moved into .removed, only when it is one of the user's own."""
    path = Path(file).resolve()
    if path.parent != folder().resolve() or path.suffix.lower() != ".py" or not path.is_file():
        raise ValueError(f"not a plugin of the user's: {file}")
    record = folder() / ".market" / f"{path.stem}.json"
    if record.is_file():  # one from the 插件市场 (market.py): its record goes with it, so it can come back whole
        _put_away(record)
    return _put_away(path)


def listing() -> list[dict]:
    """The user's installed plugins as their files declare them, read without running any of them (ast): [{"id", "name",
    "about", "file"}]. For telling the team what is there; CodeTools itself loads and checks them when one is used."""
    import ast

    out = []
    where = folder()
    if not where.is_dir():
        return out
    for path in sorted(where.glob("*.py")):
        if path.name.startswith(("_", ".")):
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "Plugin" and len(node.args) >= 4:
                vals = [a.value if isinstance(a, ast.Constant) and isinstance(a.value, str) else "" for a in node.args[:4]]
                if vals[0]:
                    out.append({"id": vals[0], "name": vals[1], "about": vals[3], "file": path.name})
    return out
