"""在独立分支干活: a task in a git project may work in a folder and branch of its own (git worktree), so the project the
user has open is untouched until they press 合并, and several tasks can each work on a branch of their own at once.

Where: inside the repository's own .git folder (<git dir>/lumen-worktrees/<id>), on the project's drive, out of sight
of the project's file lists. The branch is lumen/<id>. It starts from the current commit: changes not yet committed in
the user's folder are not in it (the page says so).

合并: what the team changed is committed on its branch, then merged into the branch the user is on with --no-ff. A
conflict is never forced: the merge is undone and the files are listed for the user. Nothing is ever pushed.
丢弃: the folder and the branch are removed.

Not a git project: nothing here is used; the snapshot and 撤回 work as before (workspace.py).
"""

from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
from pathlib import Path

from codedoctor import ids, programs


class BranchError(Exception):
    pass


def _git(cwd, *args: str, check: bool = True, timeout: float = 120) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_EDITOR": "true", "LC_ALL": "C"}
    try:
        r = subprocess.run([programs.git(), *args], cwd=str(cwd), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=timeout, env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except FileNotFoundError:
        raise BranchError("没有找到 git") from None
    except subprocess.TimeoutExpired:
        raise BranchError("git 太久没有回应") from None
    if check and r.returncode != 0:
        raise BranchError((r.stderr or r.stdout).strip()[:600] or f"git {args[0]} failed")
    return r


def repo_of(root) -> Path | None:
    """The repository's top folder when `root` is inside a git work tree with at least one commit, else None."""
    try:
        if not Path(root).is_dir():
            return None
        top = _git(root, "rev-parse", "--show-toplevel", check=False)
        if top.returncode != 0 or not top.stdout.strip():
            return None
        if _git(root, "rev-parse", "--verify", "-q", "HEAD", check=False).returncode != 0:
            return None  # no commit yet: nothing to branch from
        return Path(top.stdout.strip()).resolve()
    except BranchError:
        return None


def _slug(text: str) -> str:
    words = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return words[:24].strip("-")


def create(root, title: str = "") -> dict:
    """A new worktree and branch for one task: {"repo", "path", "workdir", "branch", "base", "base_branch", "dirty"}."""
    repo = repo_of(root)
    if repo is None:
        raise BranchError("这个项目不是 git 仓库（或还没有任何提交），不能在独立分支里改")
    short = secrets.token_hex(3)
    branch = "lumen/" + "-".join(x for x in (_slug(title), short) if x)
    common = Path(_git(repo, "rev-parse", "--git-common-dir").stdout.strip())
    if not common.is_absolute():
        common = (repo / common).resolve()
    path = common / "lumen-worktrees" / short
    base = _git(repo, "rev-parse", "HEAD").stdout.strip()
    head = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    dirty = bool(_git(repo, "status", "--porcelain", "--untracked-files=no").stdout.strip())
    _git(repo, "worktree", "add", "-b", branch, str(path), base)
    rel = Path(root).resolve().relative_to(repo) if Path(root).resolve() != repo else Path(".")
    return {"repo": str(repo), "path": str(path), "workdir": str((path / rel).resolve()), "branch": branch, "base": base,
            "base_branch": head, "dirty": dirty}


def _commit_all(info: dict, message: str) -> bool:
    """What the team left in the branch's folder, committed on the branch. True when there was something."""
    wt = info["path"]
    if not Path(wt).is_dir():
        raise BranchError("分支的文件夹不见了")
    _git(wt, "add", "-A")
    if not _git(wt, "status", "--porcelain").stdout.strip():
        return False
    _git(wt, "-c", "user.name=Lumen", "-c", "user.email=lumen@localhost", "commit", "-q", "--no-verify", "-m", message)
    return True


def files(info: dict) -> list[dict]:
    """The files the branch changed from its base, the folder's uncommitted work included: [{path, added, removed}]."""
    wt = info["path"]
    if not Path(wt).is_dir():
        return []
    _git(wt, "add", "-A", "-N")  # new files show in the diff (intent to add; nothing is committed)
    out = []
    for line in _git(wt, "diff", "--numstat", info["base"]).stdout.splitlines():
        parts = line.split("\t", 2)
        if len(parts) == 3:
            add, rem, p = parts
            out.append({"path": p, "added": int(add) if add.isdigit() else 0, "removed": int(rem) if rem.isdigit() else 0})
    return out


def _merging(repo) -> bool:
    return _git(repo, "rev-parse", "-q", "--verify", "MERGE_HEAD", check=False).returncode == 0


def merge(info: dict, message: str) -> dict:
    """Merge the branch into the user's branch: {"ok": True, "files": n} or {"ok": False, "conflicts": [...], "why"}.
    A conflict, or work of the user's in the way, undoes the merge: nothing is forced, nothing pushed."""
    repo = info["repo"]
    _commit_all(info, message)
    ahead = _git(repo, "rev-list", "--count", f"{info['base']}..{info['branch']}").stdout.strip()
    if ahead == "0":
        return {"ok": True, "files": 0, "nothing": True}
    current = _git(repo, "symbolic-ref", "--quiet", "--short", "HEAD", check=False).stdout.strip()
    if info.get("base_branch") and current != info["base_branch"]:
        return {"ok": False, "conflicts": [], "why": f"你的项目现在在分支 {current or '（分离的 HEAD）'}，不是开始时的 {info['base_branch']}。"
                                                    "切回去再合并，或者自己用 git 合并 " + info["branch"]}
    if _merging(repo):
        return {"ok": False, "conflicts": [], "why": "你的项目里有一个没做完的合并，先处理它"}
    n = _git(repo, "diff", "--name-only", "-z", info["base"], info["branch"]).stdout.count("\0")
    r = _git(repo, "merge", "--no-ff", "--no-edit", "-m", message, info["branch"], check=False)
    if r.returncode == 0:
        return {"ok": True, "files": n}
    conflicts = [p for p in _git(repo, "diff", "--name-only", "-z", "--diff-filter=U", check=False).stdout.split("\0") if p]
    if _merging(repo) or conflicts:
        _git(repo, "merge", "--abort", check=False)
    text = (r.stderr + r.stdout)
    if not conflicts:
        blocked = re.findall(r"^	(\S.*)$", text, re.M) if "would be overwritten" in text else []
        why = ("你的项目里有没提交的改动，和这个分支改的是同一些文件：先提交或收起它们再合并"
               if blocked else "git 没有合并：" + text.strip()[:400])
        return {"ok": False, "conflicts": blocked, "why": why}
    return {"ok": False, "conflicts": conflicts, "why": "有冲突：你的项目和这个分支改了同一些地方。没有合并，什么都没动；分支还在，可以自己用 git 合并。"}


def remove(info: dict, delete_branch: bool = True) -> None:
    """The branch's folder goes; its branch too (丢弃, or after a merge)."""
    repo = info["repo"]
    if Path(info["path"]).exists():
        _git(repo, "worktree", "remove", "--force", info["path"])
    if delete_branch and _git(repo, "show-ref", "--verify", "--quiet", f"refs/heads/{info['branch']}", check=False).returncode == 0:
        _git(repo, "branch", "-D", info["branch"])


# --- the record of each task's branch (the project's own database) ----------------------------------------------------

def _ensure(services) -> None:
    if services.__dict__.get("_branches_table"):
        return
    services.__dict__["_branches_table"] = True
    with services.db.tx() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS task_branches (task_id TEXT PRIMARY KEY, info TEXT NOT NULL,
                     state TEXT NOT NULL, at TEXT NOT NULL, note TEXT NOT NULL DEFAULT '')""")


def keep(services, task_id: str, info: dict) -> None:
    _ensure(services)
    with services.db.tx() as c:
        c.execute("INSERT OR REPLACE INTO task_branches VALUES (?,?,?,?,?)", (task_id, json.dumps(info, ensure_ascii=False), "open", ids.now(), ""))


def of(services, task_id: str) -> dict | None:
    """{"info", "state": open | merged | discarded, "note"} for the root task, else None."""
    _ensure(services)
    row = services.db.one("SELECT * FROM task_branches WHERE task_id = ?", (task_id,))
    if row is None:
        return None
    return {"info": json.loads(row["info"]), "state": row["state"], "note": row["note"], "at": row["at"]}


def _mark(services, task_id: str, state: str, note: str = "") -> None:
    with services.db.tx() as c:
        c.execute("UPDATE task_branches SET state = ?, at = ?, note = ? WHERE task_id = ?", (state, ids.now(), note, task_id))


def merge_task(services, task_id: str, title: str) -> dict:
    rec = of(services, task_id)
    if rec is None or rec["state"] != "open":
        raise BranchError("这个任务没有待合并的分支")
    out = merge(rec["info"], f"Lumen: {title}"[:200])
    if out["ok"]:
        _mark(services, task_id, "merged", str(out.get("files", 0)))
        try:
            remove(rec["info"])
        except BranchError as error:
            out["cleanup_error"] = str(error)
    return out


def discard_task(services, task_id: str) -> None:
    rec = of(services, task_id)
    if rec is None or rec["state"] != "open":
        raise BranchError("这个任务没有待处理的分支")
    remove(rec["info"])
    _mark(services, task_id, "discarded")
