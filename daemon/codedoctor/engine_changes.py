"""What an engine changed in the project (2026-12-05): Claude Code, Codex and Antigravity write with their own tools, so
Lumen's journal had only their steps, never a "changed path: +a -r lines" result like edit_file's. A real run: Claude
Code fixed cart.py and added a test, and `show` said "changes": [], tests "还没有修改", runs 0, while `undo` put back 2
files after saying it would undo 0.

So every engine run of an agent that may change files is framed by two scans of the project (agents/runtime.py
_engine_run): what differs at the end is journaled as "file_changed" ({path, kind, added, removed, engine}), the same
facts edit_file's result gives - changes.py (the change list of `show`, the window's 详细 and the HTTP API), workspace.py
(undo) and team.py (the re-check) read it. Then the system runs the project's tests itself, as after a change by the
team's own tools (tools_edit._tests_after): a "test_run" in the journal, compared with the baseline taken before the
engine started, and each change is remembered for the safety net (testrun.note_edit).

A scan cannot tell who changed a file. Files the team's own tools wrote while the engine ran are theirs (they journal
themselves); and when two engines that may write work in the project at the same time, each keeps only the files its
own steps name (Edit/Write/Delete ...), so a change is never counted twice.
"""

from __future__ import annotations

import difflib
import itertools
import threading
import time
from pathlib import Path

WRITES = ("Edit", "MultiEdit", "Write", "NotebookEdit", "Create", "Delete", "Rename")
ENGINES = ("claude_code", "codex", "antigravity")

_lock = threading.Lock()
_ids = itertools.count(1)
_active: dict[str, dict[int, dict]] = {}  # project root -> {run id: run} for engine runs that may write, running now
_tool_writes: dict[str, float] = {}  # resolved path (lower case) -> when the team's own edit_file / create_file wrote it


def tool_wrote(path) -> None:
    """The team's own tools wrote this file (tools_edit._write): it is journaled there, not here."""
    try:
        key = str(Path(path).resolve()).lower()
    except OSError:
        key = str(path).lower()
    with _lock:
        _tool_writes[key] = time.monotonic()


def may_write(rt) -> bool:
    """Whether this agent's engine run can change the project's files: a team member with edit_file or run_command (its
    shell can write too); anyone else always has a shell (the user's rule: any command). Lumen, who only reads and
    hands out work, does not - its run lasts while its members work and would otherwise take their changes for its own."""
    if not rt.cfg.team:
        return True
    tools = set(rt.cfg.tools or ())
    return "run_command" in tools or (bool(rt.s.config.permissions.write_files) and bool(tools & {"edit_file", "create_file"}))


def begin(rt, body: dict) -> dict | None:
    """Before the engine starts: the project as it is (contents kept in the blob store, for the line counts and the
    safety net) and the tests' baseline. None for an agent that cannot change files."""
    from codedoctor import workspace
    from codedoctor.agents import orchestration as orch, testrun

    if not may_write(rt):
        return None
    s = rt.s
    task_id = body["task_id"]
    root = Path(body.get("workdir") or orch.workdir(s, task_id)).resolve()
    test_root = str(root) if root != s.config.root.resolve() else None
    try:
        root_task = orch.root_of(s, task_id)
    except Exception:
        root_task = task_id
    testrun.start(s, root_task, root=test_root)
    files, _ = workspace._scan(root, s.blobs)
    seq = s.db.one("SELECT MAX(seq) AS n FROM journal")["n"] or 0
    run = {"id": next(_ids), "root": str(root).lower(), "folder": root, "test_root": test_root,
           "files": files, "t0": time.monotonic(), "seq": seq, "overlap": False, "task_id": task_id, "root_task": root_task}
    with _lock:
        others = _active.setdefault(run["root"], {})
        if others:
            run["overlap"] = True
            for o in others.values():
                o["overlap"] = True
        others[run["id"]] = run
    return run


def _named(s, task_id: str, after_seq: int, root: Path) -> tuple[set[str], bool]:
    """Project paths this run's own steps say it wrote."""
    out = set()
    shell = False
    for e in s.journal.read(task_id=task_id, after_seq=after_seq, limit=-1):
        data = e["data"]
        if e["type"] != "tool_call" or data.get("tool") not in ENGINES:
            continue
        a = data.get("arguments") or {}
        if a.get("tool") in ("Bash", "Shell", "Terminal"):
            shell = True
        if a.get("tool") in WRITES and a.get("path"):
            try:
                path = (root / a["path"]).resolve().relative_to(root)
            except (OSError, ValueError):
                continue
            out.add(path.as_posix())
    return out, shell


def _text(data: bytes | None) -> str | None:
    if data is None or b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def _count(old: str | None, new: str | None) -> tuple[int, int]:
    added = removed = 0
    for line in difflib.unified_diff((old or "").splitlines(), (new or "").splitlines(), lineterm="", n=0):
        if line.startswith("+") and not line.startswith("+++"):
            added += 1
        elif line.startswith("-") and not line.startswith("---"):
            removed += 1
    return added, removed


def end(rt, body: dict, run: dict | None) -> list[dict]:
    """After the engine: the files it changed, journaled as "file_changed" under its task. Each is
    {path, kind (created / modified / deleted), added, removed, old, new} (old / new: the text, None when not text)."""
    from codedoctor import workspace

    if run is None:
        return []
    with _lock:
        (_active.get(run["root"]) or {}).pop(run["id"], None)
        written = {k for k, t in _tool_writes.items() if t >= run["t0"]}
    s = rt.s
    root = run["folder"]
    now, _ = workspace._scan(root, s.blobs)
    before = run["files"]
    # Alone, the engine owns whatever changed while it ran (its shell's writes too). With another engine writing at the same
    # time it owns only the files its own steps name (ChatGPT's 2026-12-07 rule asked for named steps even when alone, so
    # 撤回 skipped every file an engine modified).
    named, _shell = _named(s, run["task_id"], run["seq"], root)
    out = []
    for path in sorted(set(before) | set(now)):
        a, b = before.get(path), now.get(path)
        if workspace.same_entry(a, b):
            continue
        try:
            key = str((root / path).resolve()).lower()
        except OSError:
            key = str(root / path).lower()
        if key in written:
            continue  # the team's own edit_file / create_file: journaled by the tool itself
        if run["overlap"] and path not in named:
            continue  # another engine was writing at the same time and this one's steps do not name the file
        owned = True
        old = _text(s.blobs.get(a["sha256"])) if a and a.get("sha256") and s.blobs.exists(a["sha256"]) else None
        new = None
        if b is not None and "sha256" in b:
            try:
                new = _text((root / path).read_bytes())
            except OSError:
                new = None
        kind = "created" if a is None else "deleted" if b is None else "modified"
        added, removed = _count(old, new)
        versions = {"before": (a or {}).get("sha256"), "after": (b or {}).get("sha256")}
        if (a and not versions["before"]) or (b and not versions["after"]):
            versions = {}
        out.append({"path": path, "kind": kind, "added": added, "removed": removed, "old": old, "new": new,
                    "reversible": new is not None and (kind == "created" or old is not None)})
        s.journal.append(rt.id, "file_changed", {"path": path, "kind": kind, "added": added, "removed": removed,
                                                 "engine": body.get("engine", ""), "text": new is not None or old is not None,
                                                 "owned": owned, **versions},
                         task_id=run["task_id"])
    return out


def tests_after(rt, body: dict, run: dict, changed: list[dict]) -> tuple[str, str | None]:
    """The project's tests, run by the system after the engine's changes (as after edit_file): a "test_run" in the journal
    and each change remembered for the safety net. (text for the engine's report, evidence id); ("", None) when no test ran."""
    from codedoctor.agents import testrun

    s = rt.s
    if not changed or not testrun.command(s):
        return "", None
    workdir = run["test_root"]
    change = testrun.check(s, run["root_task"], rt.id, root=workdir)
    res = change.result
    if not res.ran:
        return "", None
    base = testrun.baseline(s, run["root_task"], root=workdir)
    testrun.journal_check(s, run["task_id"], rt.id, change, base)
    for c in changed:
        if c["reversible"] and c["new"] is not None and (c["kind"] == "created" or c["old"] is not None):
            testrun.note_edit(s, run["root_task"], run["task_id"], rt.id, c["path"], c["old"] if c["kind"] != "created" else None,
                              c["new"], change.regressions)
    text = f"\n\n系统跑了测试（这一步结束后 Lumen 自动运行，不是模型自己说的）：{res.summary}"
    more = testrun.describe(change)
    if change.regressions or change.open:
        text += "\n" + more
    return text, res.evidence
